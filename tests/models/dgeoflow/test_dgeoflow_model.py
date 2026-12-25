import os
import pathlib
import shutil
from io import BytesIO
from pathlib import Path
from tkinter import Label

import pytest
from teamcity import is_running_under_teamcity

from geolib.geometry.one import Point
from geolib.models import BaseModel
from geolib.models.dgeoflow import DGeoFlowModel
from geolib.models.dgeoflow.internal import (
    CalculationTypeEnum,
    DGeoFlowStructure,
    ErosionDirectionEnum,
    InternalPipeTrajectory,
    PersistablePoint,
)
from tests.utils import TestUtils, only_teamcity


class TestDGeoFlowModel:
    @pytest.mark.unittest
    def test_instantiate_dgeoflow_model(self):
        assert isinstance(DGeoFlowModel(filename=None), BaseModel), (
            "" + "DGeoFlowModel does not instantiate BaseModel"
        )

    @pytest.mark.unittest
    def test_intialized_model_can_be_serialized(self):
        """Internal datastructure should be serializable from a intialized model"""
        # 1. setup test
        output_test_folder = Path(TestUtils.get_output_test_data_dir("dgeoflow"))
        filename = "serialized_from_intialized_model.flox"
        output_test_file = output_test_folder / filename

        # 2. Verify initial expectations
        model = DGeoFlowModel()
        assert isinstance(model, DGeoFlowModel)

        # 3. Run test.
        model.serialize(output_test_file)

        assert output_test_file.is_file()

    @pytest.mark.unittest
    def test_intialized_model_can_be_serialized_bytesio(self):
        """Internal datastructure should be serializable from a intialized model"""
        # 1. setup test
        output_test_file = BytesIO()

        # 2. Verify initial expectations
        model = DGeoFlowModel()
        assert isinstance(model, DGeoFlowModel)

        # 3. Run test.
        model.serialize(output_test_file)

        assert isinstance(output_test_file, BytesIO)

    @pytest.mark.systemtest
    @pytest.mark.parametrize(
        "filepath",
        [
            pytest.param("dgeoflow/Berekening3.flox", id="Input Structure for zip"),
        ],
    )
    def test_given_data_dir_when_parse_then_datastructure_of_expected_type(
        self, filepath: str
    ):
        # 1. Set up test data.
        test_input_filepath = Path(TestUtils.get_local_test_data_dir(filepath))
        dgeoflow_model = DGeoFlowModel(filename=None)

        # 2. Verify initial expectations.
        assert os.path.exists(test_input_filepath)
        assert dgeoflow_model is not None

        # 3. Run test.
        dgeoflow_model.parse(test_input_filepath)

        # 4. Verify final expectations.
        assert dgeoflow_model.is_valid
        assert isinstance(dgeoflow_model.datastructure, DGeoFlowStructure)

    @pytest.mark.systemtest
    @pytest.mark.parametrize(
        "dir_path",
        [
            pytest.param("dgeoflow/Berekening3.flox", id="Input Structure"),
        ],
    )
    def test_given_data_when_parse_and_serialize_then_does_not_raise(
        self, dir_path: str
    ):
        # 1. Set up test data.
        test_input_filepath = Path(TestUtils.get_local_test_data_dir(dir_path))
        dgeoflow_model = DGeoFlowModel(filename=None)
        test_output_filepath = Path(
            TestUtils.get_output_test_data_dir("dgeoflow/parseandserialize")
        )

        # 2. Verify initial expectations.
        assert os.path.exists(test_input_filepath)
        if len(os.listdir(test_output_filepath)) > 0:
            shutil.rmtree(test_output_filepath)
            os.mkdir(test_output_filepath)
        assert dgeoflow_model is not None

        # 3. Run test.
        dgeoflow_model.parse(test_input_filepath)
        dgeoflow_model.serialize(test_output_filepath)

        # 4. Verify final expectations.
        assert dgeoflow_model.is_valid
        assert len(os.listdir(test_output_filepath)) > 0, (
            "" + "No data was generated while serializing."
        )

    @pytest.mark.systemtest
    @pytest.mark.parametrize(
        "dir_path",
        [
            pytest.param("dgeoflow/Berekening3.flox", id="Basic flow"),
            pytest.param("dgeoflow/Tutorial_v2022_1.flox", id="Tutorial"),
            pytest.param("dgeoflow/Tutorial_v2026_1.flox", id="Tutorial v2026_1"),
        ],
    )
    def test_execute_model_successfully(self, dir_path: str):
        # 1. Set up test data.
        dm = DGeoFlowModel()
        test_filepath = Path(TestUtils.get_local_test_data_dir(dir_path))
        dm.parse(test_filepath)

        test_output_filepath = (
            Path(TestUtils.get_output_test_data_dir("dgeoflow"))
            / "Berekening3_serialized.flox"
        )
        dm.serialize(test_output_filepath)

        # 2. Verify initial expectations.
        assert os.path.exists(test_output_filepath)

        # 3. Run test.
        dm.filename = test_output_filepath
        model = dm.execute()

        # 3. Verify model output has been parsed
        assert model

    @pytest.mark.unittest
    def test_execute_console_without_filename_raises_exception(self):
        # 1. Set up test data.
        dm = DGeoFlowModel()

        # 2. Run test
        with pytest.raises(Exception):
            dm.execute()

    @pytest.mark.unittest
    def test_execute_console_with_bytesio_raises_exception(self):
        # 1. Set up test data.
        dm = DGeoFlowModel()

        output_file = BytesIO()
        dm.serialize(output_file)

        # 2. Run test
        with pytest.raises(Exception):
            dm.execute()

    @pytest.mark.acceptance
    def test_generate_groundwater_flow_model(self):
        dm = DGeoFlowModel()

        layers_and_soils = TestUtils._get_standard_layers()

        for points, soil in layers_and_soils:
            dm.add_layer(points, soil)

        dm.add_boundary_condition([Point(x=-50, z=0), Point(x=-10, z=0)], 3, "River")
        dm.add_boundary_condition([Point(x=30, z=0), Point(x=50, z=0)], 0, "Polder")

        assert dm.is_valid

        # Serialize model to input file.
        path = Path(TestUtils.get_output_test_data_dir("dgeoflow"), "simple_model.flox")
        dm.serialize(path)

        # Check for successful execution
        dm.execute()
        assert dm.datastructure

        assert len(dm.datastructure.groundwater_flow_results) == 1
        assert len(dm.datastructure.groundwater_flow_results[0].Elements) == 386
        assert dm.datastructure.groundwater_flow_results[0].Elements[10].NodeResults[
            0
        ].TotalPorePressure == pytest.approx(181.386)

    @pytest.mark.acceptance
    def test_generate_pipe_length_model(self):
        dm = DGeoFlowModel()

        layers_and_soils = TestUtils._get_standard_layers()

        for points, soil in layers_and_soils:
            dm.add_layer(points, soil)

        dm.add_boundary_condition([Point(x=-50, z=0), Point(x=-10, z=0)], 17, "River")
        dm.add_boundary_condition([Point(x=30, z=0), Point(x=50, z=0)], 0, "Polder")

        dm.set_calculation_type(calculation_type=CalculationTypeEnum.PIPE_LENGTH)
        dm.set_pipe_trajectory(
            pipe_trajectory=InternalPipeTrajectory(
                Label="Pipe",
                D70=0.1,
                ErosionDirection=ErosionDirectionEnum.RIGHT_TO_LEFT,
                ElementSize=1,
                Points=[PersistablePoint(X=30, Z=0), PersistablePoint(X=-10, Z=0)],
            )
        )

        assert dm.is_valid

        # Serialize model to input file.
        path = Path(
            TestUtils.get_output_test_data_dir("dgeoflow"),
            "simple_pipe_length_model.flox",
        )
        dm.serialize(path)

        # Check for successful execution
        dm.execute()
        assert dm.datastructure

        assert len(dm.datastructure.pipe_length_results) == 1
        assert len(dm.datastructure.pipe_length_results[0].Elements) == 636
        assert dm.datastructure.pipe_length_results[0].Elements[10].NodeResults[
            0
        ].TotalPorePressure == pytest.approx(246.15)
        assert dm.datastructure.pipe_length_results[0].PipeLength == pytest.approx(26.0)

    @pytest.mark.acceptance
    def test_generate_critical_head_model(self):
        dm = DGeoFlowModel()

        layers_and_soils = TestUtils._get_standard_layers()

        for points, soil in layers_and_soils:
            dm.add_layer(points, soil)

        river_boundary_id = dm.add_boundary_condition(
            [Point(x=-50, z=0), Point(x=-10, z=0)], 17, "River"
        )
        dm.add_boundary_condition([Point(x=30, z=0), Point(x=50, z=0)], 0, "Polder")
        dm.set_calculation_type(calculation_type=CalculationTypeEnum.CRITICAL_HEAD)
        dm.set_pipe_trajectory(
            pipe_trajectory=InternalPipeTrajectory(
                Label="Pipe",
                D70=0.1,
                ErosionDirection=ErosionDirectionEnum.RIGHT_TO_LEFT,
                ElementSize=1,
                Points=[PersistablePoint(X=30, Z=0), PersistablePoint(X=-10, Z=0)],
            )
        )
        dm.set_critical_head_boundary_condition(boundary_condition_id=river_boundary_id)
        dm.set_critical_head_search_parameters(
            minimum_head_level=17, maximum_head_level=18
        )

        assert dm.is_valid

        # Serialize model to input file.
        path = Path(
            TestUtils.get_output_test_data_dir("dgeoflow"),
            "simple_critical_head_model.flox",
        )
        dm.serialize(path)

        # Check for successful execution
        dm.execute()
        assert dm.datastructure

        assert len(dm.datastructure.critical_head_results) == 1
        assert len(dm.datastructure.critical_head_results[0].Elements) == 636
        assert dm.datastructure.critical_head_results[0].Elements[10].NodeResults[
            0
        ].TotalPorePressure == pytest.approx(246.874)
        assert dm.datastructure.critical_head_results[0].PipeLength == pytest.approx(
            29.0
        )
        assert dm.datastructure.critical_head_results[0].CriticalHead == pytest.approx(
            17.5
        )
        assert dm.datastructure.critical_head_results[
            0
        ].CriticalHeadDrop == pytest.approx(17.5)

    @pytest.mark.integrationtest
    def test_add_multiple_stages_and_calculations(self):
        # Setup
        dm = DGeoFlowModel()
        dm.add_layer(
            [
                Point(x=-50, z=-10),
                Point(x=50, z=-10),
                Point(x=50, z=-20),
                Point(x=-50, z=-20),
            ],
            "Sand",
        )

        dm.add_scenario("New Scenario", "From GEOLib", set_current=True)

        dm.add_stage(label="New Stage 1", set_current=True)
        dm.add_calculation(label="New Calculation 1", set_current=True)

        dm.add_stage(scenario_index=0, label="New Stage 2", set_current=True)
        dm.add_calculation(
            scenario_index=0, label="New Calculation 2", set_current=True
        )

        dm.add_stage(scenario_index=1, label="New Stage 3", set_current=True)
        dm.add_calculation(
            scenario_index=1, label="New Calculation 3", set_current=True
        )

        assert len(dm.scenarios) == 2
        assert len(dm.scenarios[0].Stages) == 2
        assert len(dm.scenarios[0].Calculations) == 2
        assert len(dm.scenarios[1].Stages) == 3
        assert len(dm.scenarios[1].Calculations) == 3

    @pytest.mark.integrationtest
    def test_add_stage(self):
        # Setup
        dm = DGeoFlowModel()
        dm.add_layer(
            [
                Point(x=-50, z=-10),
                Point(x=50, z=-10),
                Point(x=50, z=-20),
                Point(x=-50, z=-20),
            ],
            "Sand",
        )

        # Test
        new_stage_id = dm.add_stage(0, "new stage")

        # Assert new stage has default values (empty geometry)
        assert new_stage_id == 1

        assert dm.scenarios[0].Stages != None
        assert len(dm.scenarios[0].Stages) == 2

    @pytest.mark.integrationtest
    def test_add_calculation(self):
        # Setup
        dm = DGeoFlowModel()

        # Test
        new_stage_id = dm.add_calculation(0, "new stage")

        # Assert new stage has default values (empty geometry)
        assert new_stage_id == 1

        assert dm.scenarios[0].Calculations != None
        assert len(dm.scenarios[0].Calculations) == 2

    @pytest.mark.integrationtest
    def test_add_scenario(self):
        # Setup
        dm = DGeoFlowModel()
        dm.add_layer(
            [
                Point(x=-50, z=-10),
                Point(x=50, z=-10),
                Point(x=50, z=-20),
                Point(x=-50, z=-20),
            ],
            "Sand",
        )

        # Test
        new_scenario_id = dm.add_scenario("new scenario")

        # Assert new scenario has default values (empty geometry)
        assert new_scenario_id == 1

        assert len(dm.scenarios) == 2
        assert len(dm.datastructure.geometries[-1].Layers) == 0

    @pytest.mark.unittest
    def test_remove_layer(self, tmp_path):
        # Setup
        dm = DGeoFlowModel()
        layer_ids = [
            dm.add_layer(points, soil)
            for points, soil in TestUtils._get_standard_layers()
        ]
        for layer_id in layer_ids:
            dm.add_meshproperties(element_size=1, layer_id=layer_id)
        removed_id = layer_ids.pop(1)

        # Test
        dm.remove_layer(removed_id)

        # Assert the layer is also gone after writing and reading the model
        output_file = tmp_path / "removed_layer.flox"
        dm.serialize(output_file)
        parsed_model = DGeoFlowModel()
        parsed_model.parse(output_file)

        expected_ids = [str(layer_id) for layer_id in layer_ids]
        for model in (dm, parsed_model):
            ds = model.datastructure
            assert [layer.Id for layer in ds.geometries[0].Layers] == expected_ids
            assert [
                layer.LayerId for layer in ds.soillayers[0].SoilLayers
            ] == expected_ids
            assert [
                mesh.LayerId for mesh in ds.mesh_properties[0].MeshProperties
            ] == expected_ids

    @pytest.mark.unittest
    def test_remove_layer_from_all_mesh_properties(self):
        # Setup: the first scenario has three calculations with their own mesh properties
        dm = DGeoFlowModel()
        dm.parse(
            Path(TestUtils.get_local_test_data_dir("dgeoflow/Tutorial_v2026_1.flox"))
        )

        def count_mesh_properties(layer_id: str) -> int:
            return sum(
                mesh.LayerId == layer_id
                for mesh_property in dm.datastructure.mesh_properties
                for mesh in mesh_property.MeshProperties
            )

        removed_id, kept_id = [
            layer.Id for layer in dm.datastructure.geometries[0].Layers[:2]
        ]
        other_scenario = dm.datastructure.geometries[1].model_dump()
        assert count_mesh_properties(removed_id) == 3

        # Test
        dm.remove_layer(int(removed_id), scenario_id=0)

        # Assert
        assert count_mesh_properties(removed_id) == 0
        assert count_mesh_properties(kept_id) == 3
        assert dm.datastructure.geometries[1].model_dump() == other_scenario

    @pytest.mark.unittest
    def test_remove_unknown_layer_raises(self):
        dm = DGeoFlowModel()
        for points, soil in TestUtils._get_standard_layers():
            dm.add_layer(points, soil)
        before = dm.datastructure.model_dump_json()

        with pytest.raises(ValueError):
            dm.remove_layer(9999)
        with pytest.raises(IndexError):
            dm.remove_layer(1, scenario_id=5)

        assert dm.datastructure.model_dump_json() == before
