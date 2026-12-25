from pathlib import Path

import pytest

from geolib.geometry import Point
from geolib.models.dstability import DStabilityModel
from geolib.models.dstability.internal import ForeignKeys, PersistableElevation
from geolib.models.dstability.loads import Earthquake, LineLoad, UniformLoad
from geolib.models.dstability.states import DStabilityStatePoint, DStabilityStress
from geolib.models.dstability.utils import children
from tests.utils import TestUtils


def get_layer_references(model: DStabilityModel) -> set[str]:
    """Return all layer ids that are used in the model, except in the results."""
    references = set()
    layer_fields = ForeignKeys().mapping["PersistableLayer.Id"]
    for instance in children(model.datastructure):
        for layer_field in layer_fields:
            class_name, field_name = layer_field.split(".")
            if instance.__class__.__name__ == class_name:
                references.add(getattr(instance, field_name))
    return references - {None}


def get_layer_ids(model: DStabilityModel, stage_index: int = 0) -> list[int]:
    return [int(layer.Id) for layer in model._get_geometry(0, stage_index).Layers]


class TestDStabilityRemoveLayer:
    @pytest.fixture
    def model(self) -> DStabilityModel:
        """Model with three layers and every type of reference to a layer."""
        dm = DStabilityModel()
        top, middle, bottom = (
            dm.add_layer(
                [
                    Point(x=0, z=z),
                    Point(x=50, z=z),
                    Point(x=50, z=z - 5),
                    Point(x=0, z=z - 5),
                ],
                soil_code,
            )
            for z, soil_code in (
                (10, "H_Aa_ht_new"),
                (5, "H_Rk_k_shallow"),
                (0, "Sand"),
            )
        )

        dm.add_load(UniformLoad(start=5, end=10, magnitude=5, angle_of_distribution=45))
        dm.add_load(
            LineLoad(
                location=Point(x=5, z=10),
                angle=0,
                magnitude=5,
                angle_of_distribution=45,
            )
        )
        dm.add_load(
            Earthquake(
                horizontal_factor=0.1,
                vertical_factor=0.1,
                free_water_factor=0.1,
                is_enabled=True,
            )
        )
        for layer_id in (top, middle, bottom):
            dm.add_soil_layer_consolidations(soil_layer_id=layer_id)

        state_ids = [
            dm.add_state_point(
                DStabilityStatePoint(
                    layer_id=layer_id, point=Point(x=25, z=z), stress=DStabilityStress()
                )
            )
            for layer_id, z in ((top, 7.5), (middle, 2.5), (bottom, -2.5))
        ]
        dm.add_state_correlation(state_ids)
        dm.add_state_correlation(state_ids[:2])
        dm.add_state_correlation(state_ids[1:])

        dm.datastructure.decorations[0].Elevations.append(
            PersistableElevation(AddedLayerId=str(top))
        )
        settings = dm.datastructure.waternetcreatorsettings[0]
        settings.AquiferLayerId = str(bottom)
        settings.AquiferInsideAquitardLayerId = str(middle)

        return dm

    @pytest.mark.unittest
    @pytest.mark.parametrize("layer_index", [0, 1, 2])
    def test_no_references_to_removed_layer(self, model, layer_index, tmp_path):
        layer_ids = get_layer_ids(model)
        layer_id = layer_ids.pop(layer_index)
        assert str(layer_id) in get_layer_references(model)
        assert model.is_valid

        model.remove_layer(layer_id)

        assert get_layer_ids(model) == layer_ids
        assert get_layer_references(model) == {str(id) for id in layer_ids}
        assert model.is_valid

        output_file = tmp_path / "removed_layer.stix"
        model.serialize(output_file)
        parsed_model = DStabilityModel()
        parsed_model.parse(output_file)
        assert get_layer_ids(parsed_model) == layer_ids

    @pytest.mark.unittest
    def test_references_are_cleaned_per_type(self, model):
        top, middle, bottom = get_layer_ids(model)
        loads = model._get_loads(0, 0)
        state_ids = [point.Id for point in model._get_state(0, 0).StatePoints]
        settings = model.datastructure.waternetcreatorsettings[0]

        model.remove_layer(top)

        assert [load.LayerId for load in loads.LayerLoads] == [str(middle), str(bottom)]
        assert len(loads.UniformLoads[0].Consolidations) == 2
        assert len(loads.LineLoads[0].Consolidations) == 2
        assert len(loads.Earthquake.Consolidations) == 2
        assert [point.Id for point in model._get_state(0, 0).StatePoints] == state_ids[
            1:
        ]
        # The correlation between top and middle has one state left, so it is removed
        assert [
            correlation.CorrelatedStateIds
            for correlation in model._get_state_correlations(0, 0).StateCorrelations
        ] == [state_ids[1:], state_ids[1:]]
        assert model.datastructure.decorations[0].Elevations == []
        assert settings.AquiferLayerId == str(bottom)
        assert settings.AquiferInsideAquitardLayerId == str(middle)

        model.remove_layer(middle)
        assert settings.AquiferLayerId == str(bottom)
        assert settings.AquiferInsideAquitardLayerId is None

        model.remove_layer(bottom)
        assert settings.AquiferLayerId is None

    @pytest.mark.unittest
    def test_optional_fields_can_be_none(self, model):
        layer_ids = get_layer_ids(model)
        loads = model._get_loads(0, 0)
        loads.LayerLoads[1].Consolidations = None
        loads.LineLoads = None
        loads.UniformLoads = None
        loads.Earthquake = None
        model.datastructure.decorations[0].Elevations = None
        model._get_state_correlations(0, 0).StateCorrelations = None

        model.remove_layer(layer_ids[0])
        assert str(layer_ids[0]) not in get_layer_references(model)

        loads.LayerLoads = None
        model.remove_layer(layer_ids[1])
        assert get_layer_references(model) == {str(layer_ids[2])}

    @pytest.mark.unittest
    def test_unknown_layer_raises_and_keeps_model(self, model):
        before = model.datastructure.model_dump_json()

        with pytest.raises(ValueError):
            model.remove_layer(9999)

        assert model.datastructure.model_dump_json() == before

    @pytest.mark.unittest
    def test_layer_of_other_stage_raises(self, model):
        layer_id = get_layer_ids(model)[0]
        model.add_stage(label="Second stage", set_current=False)

        with pytest.raises(ValueError):
            model.remove_layer(layer_id, stage_index=1)

    @pytest.mark.unittest
    def test_remove_each_layer_from_tutorial(self):
        model = DStabilityModel()
        model.parse(
            Path(TestUtils.get_local_test_data_dir("dstability/Tutorial_v2023_1.stix"))
        )

        for scenario_index, scenario in enumerate(model.scenarios):
            for stage_index, _ in enumerate(scenario.Stages):
                geometry = model._get_geometry(scenario_index, stage_index)
                for layer_id in [layer.Id for layer in geometry.Layers]:
                    references = get_layer_references(model)
                    model.remove_layer(int(layer_id), scenario_index, stage_index)
                    assert get_layer_references(model) == references - {layer_id}

        assert get_layer_references(model) == set()
