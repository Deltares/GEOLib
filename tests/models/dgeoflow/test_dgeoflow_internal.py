from datetime import datetime
from pathlib import Path

import pytest
from pydantic_core._pydantic_core import ValidationError

from geolib.models.dgeoflow import DGeoFlowModel
from geolib.models.dgeoflow.internal import (
    BoundaryConditionCollection,
    DGeoFlowStructure,
    ErosionDirectionEnum,
    ForeignKeys,
    InternalPipeTrajectory,
    PersistablePoint,
    ProjectInfo,
)
from geolib.models.dstability.utils import children
from tests.utils import TestUtils


class TestDGeoFlowInternal:
    @pytest.mark.integrationtest
    def test_dstability_fk_validation(self):
        # 1. Set up test model
        test_input_filepath = Path(
            TestUtils.get_local_test_data_dir("dgeoflow/Berekening3.flox")
        )
        dm = DGeoFlowModel(filename=None)
        dm.parse(test_input_filepath)

        # 2. Verify initial expectations.
        assert test_input_filepath.exists()
        assert dm is not None

        # 3. Unlink a foreign key
        dm.datastructure.scenarios[0].GeometryId = -1
        datastructure_dict = dict(dm.datastructure)

        # 4. Verify structure is invalid, recreating triggers validation
        with pytest.raises(ValidationError):
            DGeoFlowStructure(**datastructure_dict)

    @pytest.mark.unittest
    def test_foreign_keys(self):
        fk = ForeignKeys()
        mapping = fk.class_fields

        # Validate "Scenario" has 2 Id like fields defined
        assert "Scenario" in mapping
        assert len(mapping["Scenario"]) == 2

    @pytest.mark.unittest
    def test_find_subclass_from_children(self):
        # Setup
        dm = DGeoFlowModel()
        test_filepath = Path(
            TestUtils.get_local_test_data_dir("dgeoflow/Berekening3.flox")
        )
        dm.parse(test_filepath)

        # Verify expecations
        assert isinstance(
            dm.datastructure.boundary_conditions[0], BoundaryConditionCollection
        )

        # Test
        child_classes = [type(x).__name__ for x in children(dm.datastructure)]

        # Verify result
        assert "PersistableBoundaryCondition" in child_classes

    @pytest.mark.unittest
    def test_projectinfo_validation(self):
        projectinfo = ProjectInfo()

        assert projectinfo.Created == datetime.now().date()

        projectinfo = ProjectInfo(Created=datetime(2022, 11, 23))
        assert projectinfo.Created == datetime(2022, 11, 23).date()

        projectinfo = ProjectInfo(Created="23-11-2022")
        assert projectinfo.Created == datetime(2022, 11, 23).date()

        projectinfo = ProjectInfo(Created="2022-11-23")
        assert projectinfo.Created == datetime(2022, 11, 23).date()

    @pytest.mark.unittest
    def test_projectinfo_iso_datetime_format(self):
        """Test that ProjectInfo can parse ISO format dates with time (YYYY-MM-DDTHH:MM:SS).
        
        This test covers the fix for parsing dates from D-Stability Console output,
        which serializes dates with time component in ISO format.
        """
        # Parse ISO format with time (from console output)
        projectinfo = ProjectInfo(Created="2019-10-17T00:00:00")
        assert projectinfo.Created == datetime(2019, 10, 17).date()

        projectinfo = ProjectInfo(Date="2019-11-28T12:30:45")
        assert projectinfo.Date == datetime(2019, 11, 28).date()

        projectinfo = ProjectInfo(LastModified="2026-03-16T00:00:00")
        assert projectinfo.LastModified == datetime(2026, 3, 16).date()

    @pytest.mark.unittest
    def test_projectinfo_date_serialization_format(self):
        """Test that ProjectInfo serializes dates to DD-MM-YYYY format.
        
        This test ensures dates are serialized in the format expected by D-Stability Console.
        """
        projectinfo = ProjectInfo(
            Created="2019-10-17T00:00:00",
            Date="2019-11-28T00:00:00",
            LastModified="2026-03-16T00:00:00"
        )

        # Serialize to JSON
        json_str = projectinfo.model_dump_json()

        # Verify DD-MM-YYYY format in JSON output
        assert '"Created":"17-10-2019"' in json_str
        assert '"Date":"28-11-2019"' in json_str
        assert '"LastModified":"16-03-2026"' in json_str

    @pytest.mark.unittest
    @pytest.mark.parametrize(
        "erosion_direction, expected_value",
        [
            pytest.param(
                ErosionDirectionEnum.LEFT_TO_RIGHT, "LeftToRight", id="left to right"
            ),
            pytest.param(
                ErosionDirectionEnum.RIGHT_TO_LEFT, "RightToLeft", id="right to left"
            ),
        ],
    )
    def test_erosion_direction_survives_serialize_and_parse(
        self, erosion_direction, expected_value, tmp_path
    ):
        # 1. Set up a model with a pipe trajectory
        dm = DGeoFlowModel()
        dm.set_pipe_trajectory(
            pipe_trajectory=InternalPipeTrajectory(
                Label="Pipe",
                D70=0.1,
                ErosionDirection=erosion_direction,
                ElementSize=1,
                Points=[PersistablePoint(X=-10, Z=0), PersistablePoint(X=30, Z=0)],
            )
        )

        # 2. The direction is stored as a plain string
        assert erosion_direction.value == expected_value

        # 3. Write the model to file and read it back
        output_file = tmp_path / "erosion_direction.flox"
        dm.serialize(output_file)
        parsed_model = DGeoFlowModel()
        parsed_model.parse(output_file)

        # 4. Verify the direction is unchanged
        pipe_trajectory = (
            parsed_model.datastructure.scenarios[0].Calculations[0].PipeTrajectory
        )
        assert pipe_trajectory.ErosionDirection == erosion_direction
