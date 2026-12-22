import abc
from enum import Enum
from pathlib import Path
from typing import BinaryIO
import logging
import copy

import matplotlib.pyplot as plt
from pydantic import DirectoryPath, FilePath
from shapely.geometry import LineString, Polygon, LineString
from shapely.ops import polygonize
from shapely import make_valid, set_precision # not: from shapely.validation import make_valid
from shapely import dwithin

from geolib.geometry import Point
from geolib.models import BaseModel
from geolib.soils import Soil

from .analysis import DStabilityAnalysisMethod
from .dstability_parserprovider import DStabilityParserProvider
from .internal import (
    AnalysisType,
    BishopSlipCircleResult,
    CalculationSettings,
    DStabilityResult,
    DStabilityStructure,
    PersistableExcavation,
    PersistableLayer,
    PersistablePoint,
    PersistableSoil,
    PersistableSoilLayer,
    PersistableStateCorrelation,
    Scenario,
    SoilCollection,
    SoilCorrelation,
    SoilLayerCollection,
    SoilVisualisation,
    SpencerSlipPlaneResult,
    UpliftVanSlipCircleResult,
    WaterMesh,
    Waternet,
)
from .loads import Consolidation, DStabilityLoad
from .reinforcements import DStabilityReinforcement
from .serializer import DStabilityInputSerializer, DStabilityInputZipSerializer
from .states import DStabilityStateLinePoint, DStabilityStatePoint


PRECISION = 1e-2 # Seems to be set to 1cm in D-Stability 2026.01.


logger = logging.getLogger(__name__)


class DStabilityCalculationType(Enum):
    """Set Type of Calculation."""

    BoundarySearch = 1
    SingleCalc = 2


class DStabilityCalculationModel(Enum):
    """Set Type of Calculation."""

    Bishop = 1
    UpliftVan = 2
    Spencer = 3


class DStabilityObject(BaseModel, metaclass=abc.ABCMeta):
    @abc.abstractmethod
    def _to_dstability_sub_structure(self):
        raise NotImplementedError


class DStabilityModel(BaseModel):
    """D-Stability is software for soft soil slope stability.

    This model can read, modify and create
    .stix files
    """

    current_scenario: int = -1
    current_stage: int = -1
    current_calculation: int = -1
    datastructure: DStabilityStructure = DStabilityStructure()
    current_id: int = -1

    def __init__(self, *args, **data) -> None:
        super().__init__(*args, **data)
        self.current_id = self.datastructure.get_unique_id()

    @property
    def parser_provider_type(self) -> type[DStabilityParserProvider]:
        return DStabilityParserProvider

    @property
    def default_console_path(self) -> Path:
        return Path("DStabilityConsole/D-Stability Console.exe")

    @property
    def custom_console_path(self) -> Path:
        return self.get_meta_property("dstability_console_path")

    @property
    def soils(self) -> SoilCollection:
        """Enables easy access to the soil in the internal dict-like datastructure. Also enables edit/delete for individual soils."""
        return self.datastructure.soils

    @property
    def soil_correlations(self) -> SoilCorrelation:
        return self.datastructure.soilcorrelation

    def _get_next_id(self) -> int:
        self.current_id += 1
        return self.current_id

    def parse(self, *args, **kwargs):
        super().parse(*args, **kwargs)
        self.current_id = self.datastructure.get_unique_id()

    @property
    def watermeshes(self) -> list[WaterMesh]:
        return self.datastructure.watermeshes

    @property
    def waternets(self) -> list[Waternet]:
        return self.datastructure.waternets

    @property
    def output(self) -> list[DStabilityResult]:
        def _get_result_or_none(scenario_index, calculation_index) -> DStabilityResult:
            if self.has_result(
                scenario_index=int(scenario_index),
                calculation_index=int(calculation_index),
            ):
                return self.get_result(
                    scenario_index=int(scenario_index),
                    calculation_index=int(calculation_index),
                )
            else:
                return None

        all_results = []

        for scenario_index, scenario in enumerate(self.datastructure.scenarios):
            for calculation_index, _ in enumerate(scenario.Calculations):
                all_results.append(
                    _get_result_or_none(
                        scenario_index=scenario_index,
                        calculation_index=calculation_index,
                    )
                )

        return all_results

    def has_result(
        self,
        scenario_index: int | None = None,
        calculation_index: int | None = None,
    ) -> bool:
        """
        Returns whether a calculation has a result.

        Args:
            scenario_index (int | None): Index of a scenario, if None the current scenario is used.
            calculation_index (int | None): Index of a calculation, if None the current calculation is used.

        Returns:
            bool: Value indicating whether the calculation has a result.
        """
        if calculation_index is None:
            calculation_index = self.current_calculation
        if scenario_index is None:
            scenario_index = self.current_scenario

        return self.datastructure.has_result(scenario_index, calculation_index)

    def get_result(
        self,
        scenario_index: int | None = None,
        calculation_index: int | None = None,
    ) -> DStabilityResult:
        """
        Returns the results of a calculation. Calculation results are based on analysis type and calculation type.

        Args:
            scenario_index (int | None): Index of a scenario, if None is supplied the result of the current scenario is returned.
            calculation_index (int | None): Index of a calculation, if None is supplied the result of the current calculation is returned.

        Returns:
            DStabilityResult: The analysis results of the stage.

        Raises:
            ValueError: No results or calculationsettings available
        """
        if calculation_index is None:
            calculation_index = self.current_calculation
        if scenario_index is None:
            scenario_index = self.current_scenario

        result = self._get_result_substructure(scenario_index, calculation_index)
        return result

    def _get_result_substructure(
        self, scenario_index: int | None, calculation_index: int | None
    ) -> DStabilityResult:
        scenario_index = self.get_scenario_index(scenario_index)
        calculation_index = self.get_calculation_index(calculation_index)

        if self.datastructure.has_result(scenario_index, calculation_index):
            result_id = (
                self.datastructure.scenarios[scenario_index]
                .Calculations[calculation_index]
                .ResultId
            )
            calculation_settings = self._get_calculation_settings(
                scenario_index, calculation_index
            )
            analysis_type = calculation_settings.AnalysisType
            calculation_type = calculation_settings.CalculationType

            results = self.datastructure.get_result_substructure(
                analysis_type, calculation_type
            )

            for result in results:
                if result.Id == result_id:
                    return result

        raise ValueError(f"No result found for result id {calculation_index}")

    def _get_calculation_settings(
        self, scenario_index: int, calculation_index: int
    ) -> CalculationSettings:
        calculation_settings_id = (
            self.datastructure.scenarios[scenario_index]
            .Calculations[calculation_index]
            .CalculationSettingsId
        )

        for calculation_settings in self.datastructure.calculationsettings:
            if calculation_settings.Id == calculation_settings_id:
                return calculation_settings

        raise ValueError(
            f"No calculation settings found for calculation {calculation_index} in scenario {scenario_index}."
        )

    def get_slipcircle_result(
        self,
        scenario_index: int | None = None,
        calculation_index: int | None = None,
    ) -> BishopSlipCircleResult | UpliftVanSlipCircleResult:
        """
        Get the slipcircle(s) of the calculation result of a given stage.

        Args:
            scenario_index (int | None): scenario for which to get the available results
            calculation_index (int | None): calculation for which to get the available results

        Returns:
            BishopSlipCircleResult | UpliftVanSlipCircleResult: the slipcircle for the given calculation

        Raises:
            ValueError: Result is not available for provided scenario and calculation index
            AttributeError: When the result has no slipcircle. Try get the slipplane
        """
        result = self._get_result_substructure(scenario_index, calculation_index)
        return result.get_slipcircle_output()

    def get_slipplane_result(
        self,
        scenario_index: int | None = None,
        calculation_index: int | None = None,
    ) -> SpencerSlipPlaneResult:
        """
        Get the slipplanes of the calculations result of a calculation.

        Args:
            scenario_index (int | None): scenario for which to get the available results
            calculation_index (int | None): calculation for which to get the available results

        Returns:
            SpencerSlipPlaneResult: the slip plane for the given calculation

        Raises:
            ValueError: Result is not available for provided scenario and calculation index
            AttributeError: When the result has no slipplane. Try get the slipcircle
        """
        result = self._get_result_substructure(scenario_index, calculation_index)
        return result.get_slipplane_output()

    def _get_geometry(self, scenario_index: int, stage_index: int):
        geometry_id = (
            self.datastructure.scenarios[scenario_index].Stages[stage_index].GeometryId
        )

        for geometry in self.datastructure.geometries:
            if geometry.Id == geometry_id:
                return geometry

        raise ValueError(
            f"No geometry found for stage {stage_index} in scenario {scenario_index}."
        )

    def _get_soil_layers(self, scenario_index: int, stage_index: int):
        return self.datastructure._get_soil_layers(scenario_index, stage_index)

    def _get_watermesh(self, scenario_index: int, stage_index: int):
        watermesh_id = (
            self.datastructure.scenarios[scenario_index].Stages[stage_index].WaterMeshId
        )

        for watermesh in self.datastructure.watermeshes:
            if watermesh.Id == watermesh_id:
                return watermesh

        raise ValueError(
            f"No waterMesh found for stage {stage_index} in scenario {scenario_index}."
        )

    def _get_waternet(self, scenario_index: int, stage_index: int):
        waternet_id = (
            self.datastructure.scenarios[scenario_index].Stages[stage_index].WaternetId
        )

        for waternet in self.datastructure.waternets:
            if waternet.Id == waternet_id:
                return waternet

        raise ValueError(
            f"No waternet found for stage {stage_index} in scenario {scenario_index}."
        )

    def _get_state(self, scenario_index: int, stage_index: int):
        state_id = (
            self.datastructure.scenarios[scenario_index].Stages[stage_index].StateId
        )

        for state in self.datastructure.states:
            if state.Id == state_id:
                return state

        raise ValueError(
            f"No state found for stage {stage_index} in scenario {scenario_index}."
        )

    def _get_state_correlations(self, scenario_index: int, stage_index: int):
        state_correlations_id = (
            self.datastructure.scenarios[scenario_index]
            .Stages[stage_index]
            .StateCorrelationsId
        )

        for state_correlations in self.datastructure.statecorrelations:
            if state_correlations.Id == state_correlations_id:
                return state_correlations

        raise ValueError(
            f"No state correlations found for stage {stage_index} in scenario {scenario_index}."
        )

    def _get_excavations(self, scenario_index: int, stage_index: int):
        return self.datastructure._get_excavations(scenario_index, stage_index)

    def _get_loads(self, scenario_index: int, stage_index: int):
        return self.datastructure._get_loads(scenario_index, stage_index)

    def _get_reinforcements(self, scenario_index: int, stage_index: int):
        reinforcements_id = (
            self.datastructure.scenarios[scenario_index]
            .Stages[stage_index]
            .ReinforcementsId
        )

        for reinforcements in self.datastructure.reinforcements:
            if reinforcements.Id == reinforcements_id:
                return reinforcements

        raise ValueError(
            f"No reinforcements found for stage {stage_index} in scenario {scenario_index}."
        )

    def serialize(self, location: FilePath | DirectoryPath | BinaryIO):
        """Support serializing to directory while developing for debugging purposes."""
        if isinstance(location, Path) and location.is_dir():
            serializer = DStabilityInputSerializer(ds=self.datastructure)
        else:
            serializer = DStabilityInputZipSerializer(ds=self.datastructure)
        serializer.write(location)
        if isinstance(location, Path):
            self.filename = location

    def add_scenario(
        self, label: str = "Scenario", notes: str = "", set_current: bool = True
    ) -> int:
        """Add a new scenario to the model.

        Args:
            label (str): Label for the scenario.
            notes (str): Notes for the scenario.
            set_current (bool): Whether to make the new scenario the current scenario.

        Returns:
            the id of the new stage
        """
        new_id = self._get_next_id()
        new_scenario_id, new_unique_id = self.datastructure.add_default_scenario(
            label, notes, new_id
        )

        if set_current:
            self.current_scenario = new_scenario_id
            self.current_stage = 0
            self.current_calculation = 0

        self.current_id = new_unique_id
        return new_scenario_id

    def add_stage(
        self,
        scenario_index: int | None = None,
        label: str = "Stage",
        notes: str = "",
        set_current=True,
    ) -> int:
        """Add a new stage to the model at the given scenario index.

        Args:
            scenario_index (int | None): The scenario index to add the stage to, defaults to the current scenario.
            label (str): Label for the stage.
            notes (str): Notes for the stage.
            set_current (bool): Whether to make the new stage the current stage.

        Returns:
            the id of the new stage
        """
        scenario_index = self.get_scenario_index(scenario_index)

        new_id = self._get_next_id()
        new_stage_index, new_unique_id = self.datastructure.add_default_stage(
            scenario_index, label, notes, new_id
        )

        if set_current:
            self.current_stage = new_stage_index
        self.current_id = new_unique_id
        return new_stage_index

    def add_calculation(
        self,
        scenario_index: int | None = None,
        label: str = "Calculation",
        notes: str = "",
        set_current: bool = True,
    ) -> int:
        """Add a new calculation to the model.

        Args:
            scenario_index (int | None): The scenario index to add the calculation to, defaults to the current scenario.
            label (str): Label for the calculation.
            notes (str): Notes for the calculation.
            set_current (bool): Whether to make the new calculation the current calculation.

        Returns:
            the id of the new stage
        """
        scenario_index = self.get_scenario_index(scenario_index)

        new_id = self._get_next_id()
        new_calculation_index, new_unique_id = (
            self.datastructure.add_default_calculation(
                scenario_index, label, notes, new_id
            )
        )

        if set_current:
            self.current_calculation = new_calculation_index
        self.current_id = new_unique_id
        return new_calculation_index

    @property
    def scenarios(self) -> list[Scenario]:
        return self.datastructure.scenarios

    def add_soil(self, soil: Soil) -> int:
        """
        Add a new soil to the model. The code must be unique, the id will be generated

        Args:
            soil (Soil): a new soil

        Returns:
            int: id of the added soil
        """
        if soil.code == None:
            raise ValueError("Soil.code may not be None")
        if self.soils.has_soil_code(soil.code):
            raise ValueError(f"The soil with code {soil.code} is already defined.")

        soil.id = str(self._get_next_id())
        dstability_soil = self.soils.add_soil(soil)
        return int(dstability_soil.Id)

    @property
    def points(self):
        """Enables easy access to the points in the internal dict-like datastructure. Also enables edit/delete for individual points."""

    def add_layer(
        self,
        points: list[Point],
        soil_code: str,
        label: str = "",
        notes: str = "",
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> int | list :
        """
        Adds a new layer to the list of layers. It connects the points
        of the new layer to the existing layers, connects the soil and
        handles intersections with pre-existing layers as per manual:
        "Be aware that drawing a shape through an existing layer 
        replaces the lines of that layer (and thus may split the layer)."
        [User manual 2025.01, June 2025, p27]

        The points represent a non-closed polygon, including both the upper interface
        and the lower interface. Use add_elevation(.., permanent=True) to add a top
        layer using the upper interface only. If an elevation floats above the surface,
        it will be connected (snapped) to the surface. In this case the layer wil
        receive two extra points at the exact crosssections with the maaiveld.

        Args:
            points (list[Point]): list of Point classes, in clockwise order (non closed simple polygon)
            soil_code (str): code of the soil for this layer
            label (str): label defaults to empty string
            notes (str): notes defaults to empty string
            scenario_index (int | None): scenario to add to, defaults to the current scenario
            stage_index (int | None): stage to add to, defaults to the current stage

        Returns:
            int: id of the added layer or list[int] in case the new layer affects other layers:
            splitting or overwriting of existing layer(s). Ids are negative for existing layers
            that have been removed due to 100%+ overlap.
        """

        if len(points) < 3:
            raise ValueError(f'Lenght of points = {len(points)} < 3')

        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        geometry = self._get_geometry(scenario_index, stage_index)
        soil_layers = self._get_soil_layers(scenario_index, stage_index)

        # Check if we have the soil code
        if not self.soils.has_soil_code(soil_code):
            raise ValueError(
                f"The soil with code {soil_code} is not defined in the soil collection."
            )

        # Make sure the points are valid
        persistable_points = self.make_points_valid(points)

        # Create the new layer
        new_layer = PersistableLayer(
            Id=str(self._get_next_id()),
            Label=label,
            Points=persistable_points,
            Notes=notes,
        )

        # Add the layer to the geometry
        new_layer_Ids = self.add_layer_and_connect_points(geometry.Layers, new_layer,
                                          scenario_index, stage_index)

        # Add the connection between the layer and the soil to soillayers
        soil = self.soils.get_soil(soil_code)
        soil_layers.add_soillayer(layer_id=new_layer.Id, soil_id=soil.Id)

        # in case the new layer splits/removes pre-existing layers
        if len(new_layer_Ids) > 0:
            for new_layer_Id in new_layer_Ids:
                if new_layer_Id  < 0:
                    layer = [layer for layer in geometry.Layers if layer.Id==str(abs(new_layer_Id))]
                    geometry.Layers.remove(layer[0])
                    soil_layers.remove_soillayer(str(abs(new_layer_Id)))
            return [int(new_layer.Id)] + new_layer_Ids
        else:
            # in simple case of 1 new layer            
            return int(new_layer.Id)

    def make_points_valid(self, points: list[Point]) -> list[PersistablePoint]:
        """
        Applies standard Shapely consistency checks.

        It removes dangling D-Settlement LineStrings that have zero thickness: "The specified line pieces must
        form a continuous line along the full horizontal width of the model. .. The most comfmon cause 
        of invalid (poly)lines is that they are not part of a continuous polyline running from limit to limit."
        NB Does not handle D-Settlement barbell-shaped polygons: these have to be splitted upfront.
        """

        valid_points = set_precision(
            make_valid(self.to_shapely_polygon(points), method='structure'), PRECISION)
        
        return self.to_dstability_points(valid_points)

    def connect_layers(self, layer1: PersistableLayer, layer2: PersistableLayer,
                       precision: float = PRECISION) -> tuple[LineString, LineString]:
        """Connects two polygons by adding the joint points on both polygon exteriors.
           Returns the two new polygons."""

        poly1 = self.to_shapely_polygon(layer1.Points)
        poly2 = self.to_shapely_polygon(layer2.Points)

        # Create a union of the two polygons and polygonize it creating two connected polygons
        union = poly1.boundary.union(poly2.boundary, grid_size = precision)
        result = list(polygonize(union))

        # polygonize doesn't keep the input order, so match each piece to its layer
        new1 = next(g for g in result if poly1.contains(g.representative_point()))
        new2 = next(g for g in result if poly2.contains(g.representative_point()))
        return new1, new2

    def get_layer_by_id(self, Id:str,
        scenario_index: int | None = None,
        stage_index: int | None = None) -> PersistableSoilLayer:
        """
        Returns a PersistableSoilLayer object based on id.
        """

        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        soil_layers = self._get_soil_layers(scenario_index, stage_index)
        for x in soil_layers.SoilLayers:
            if x.LayerId==str(Id): # resolve inconsistency of add_layer()
                return x

    def get_layer_values_by_id(self, Id:str,
        scenario_index: int | None = None,
        stage_index: int | None = None) -> tuple[PersistableSoil, PersistableLayer]:
        """
        Returns a [PersistableSoil, PersistableLayer] based on id.
        """

        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        soil_layers = self._get_soil_layers(scenario_index, stage_index)
        for x in soil_layers.SoilLayers:
            if x.LayerId==str(Id): # resolve inconsistency of add_layer()
                soil = self.get_soil_by_id(x.SoilId)
                layer = self._get_geometry(scenario_index, stage_index).get_layer(Id)
                return soil, layer            

    def get_soil_by_id(self, Id:str) -> PersistableSoil:
        """
        Returns a PersistableSoil object based on id.
        """
        
        for x in self.soils.Soils:
            if x.Id==Id:
                return x

    def add_layer_and_connect_points(
        self, current_layers: list[PersistableLayer], new_layer: PersistableLayer,
        scenario_index: int | None = None,
        stage_index: int | None = None,    
        ) -> list:
        """
        Adds a new layer or elevation to the list of layers, connects the
        intersection points of the new layer with previous layer to both 
        the new and the existing layers and handles intersections with pre-existing layers as per manual:
        "Be aware that drawing a shape through an existing layer 
        replaces the lines of that layer (and thus may split the layer)."
        [User manual 2025.01, June 2025, p27].

        Returns:
            list[str]: id of the added layer. In case the new layer affects other layers
            (splitting or overwriting) also the ids of added or removed layers. Ids have a 
            "-"prefix for layers that should be removed due to 100%+ overlap.   
        """

        current_layers.append(new_layer)
        p2 = self.to_shapely_polygon(new_layer.Points)

        new_layer_Ids = []

        # copy array before modyfing it inside loop
        layers2loop = copy.copy(current_layers)

        # Check if the new layer intersects with any of the existing layers
        for _, layer in enumerate(layers2loop):

            if layer != new_layer:

                p1 = self.to_shapely_polygon(layer.Points)

                # https://pythongis.org/part2/chapter-06/nb/05-spatial-queries.html
                covers = p2.covers(p1)
                intersects = p1.exterior.intersects(p2.exterior)
                crosses = p1.exterior.crosses(p2.exterior)
                overlaps = p1.overlaps(p2)
                contains = p1.contains(p2)

                if covers: # register id as negative to enlist for removal
                    new_layer_Ids.append(-1 * int(layer.Id))
                    logging.info(f'layers enlisted for removal: {new_layer_Ids}')

                elif intersects and (crosses or overlaps or contains):

                    # Keep full new_layer and remove any overlap from existing layer                 

                    newp2 = p1.difference(p2)

                    current_layers[current_layers.index(new_layer)].Points = (
                        self.to_dstability_points(set_precision(make_valid(p2, method='structure'), PRECISION))
                    )

                    if newp2.geom_type in ['Polygon','LinearRing']:

                        current_layers[current_layers.index(layer)].Points = (
                            self.to_dstability_points(set_precision(make_valid(newp2, method='structure'), PRECISION))
                        )
                        current_layers[current_layers.index(layer)].Notes += f" | split by layer '{new_layer.Label}'"

                    else:

                        # add splitted layers as new with same properties
                        Layer = self.get_layer_by_id(layer.Id, scenario_index, stage_index)
                        SoilCode = self.get_soil_by_id(Layer.SoilId).Code
                        Label = current_layers[current_layers.index(layer)].Label or ""
                        Notes = current_layers[current_layers.index(layer)].Notes or ""

                        Points = []
                        for geom in newp2.geoms:
                            pts = self.to_dstability_points(
                                set_precision(
                                    make_valid(geom, method='structure'), PRECISION))
                            if len(pts) > 2:
                                Points.append(pts)

                        current_layers[current_layers.index(layer)].Points = Points[0]
                        current_layers[current_layers.index(layer)].Notes = Notes + f" | partitioned by layer '{new_layer.Label}'"

                        for pts in Points[1:]:
                            points = [Point(x=P.X, z=P.Z) for P in pts]
                            new_layer_Ids.append(self.add_layer(points,
                                        SoilCode, 
                                        Label + f"'",
                                        Notes + f" | partitioned by layer '{new_layer.Label}'")
                                        )

        # add new joint boundary points generated by adding/splitting layers
        for _, layer in enumerate(current_layers):

            if layer != new_layer:

                p1 = self.to_shapely_polygon(layer.Points)

                if dwithin(p1, p2, PRECISION):
            
                    # If it does, connect the layers
                    linestring1, linestring2 = self.connect_layers(layer, new_layer)

                    # Update the points of the layers
                    current_layers[current_layers.index(layer)].Points = (
                        self.to_dstability_points(linestring1)
                    )
                    current_layers[current_layers.index(new_layer)].Points = (
                        self.to_dstability_points(linestring2)
                    )

        return new_layer_Ids

    def to_shapely_linestring(
            self, points: list[Point] |  list[PersistablePoint]
            ) -> LineString:
        "Turns list of D-Stability (Persistable)Points into closed shapely LineString"
        if isinstance(points[0],PersistablePoint):
            points = [(p.X, p.Z) for p in points]
        elif isinstance(points[0],Point):
            points = [(p.x, p.z) for p in points]
        return LineString(points)

    def to_shapely_polygon(
            self, points: list[Point] |  list[PersistablePoint]
            ) -> Polygon:
        "Turns list of D-Stability (Persistable)Points into closed shapely Polygon"
        if isinstance(points[0],PersistablePoint):
            points = [(p.X, p.Z) for p in points]
        elif isinstance(points[0],Point):
            points = [(p.x, p.z) for p in points]
        if points[0] != points[-1]:
            points.append(points[0]) # close polygon
        return Polygon(points)

    def to_dstability_points(
        self, shapely_object: LineString | Polygon
    ) -> list[PersistablePoint]:
        "Turns shapely Polygon or LineString into list of D-Stability points"

        # handle type and check validity: no multipolygons
        if isinstance(shapely_object, LineString):
            coords = shapely_object.coords
        elif isinstance(shapely_object, Polygon):
            coords = shapely_object.exterior.coords
        else:

            # If we throw an error and break a workflow anyway,
            # we might as well help the user by plotting the exact issue at hand.
            msg = f"shapely_object must be a LineString or Polygon, not {type(shapely_object)}"
            fig, ax = plt.subplots(1, 1, figsize=(12,12));
            i = -1
            for geom in shapely_object.geoms:
                i+=1
                ax.plot(geom.exterior.coords.xy[0],
                        geom.exterior.coords.xy[1], '.-',label=f'MultiPolygon #{i}')
            ax.set_title(msg)
            ax.grid()
            ax.legend()
            logging.error(msg)
            logging.error(shapely_object.geoms)
            raise ValueError(msg)

        persistable_points = [PersistablePoint(X=p[0], Z=p[1]) for p in list(coords)]

        # Remove duplicate points
        persistable_points = [
            i
            for n, i in enumerate(persistable_points)
            if i not in persistable_points[n + 1 :]
        ]

        # Remove last point if it is the same as the first
        if len(persistable_points) > 1:
            if persistable_points[0] == persistable_points[-1]:
                persistable_points.pop(-1)

        return persistable_points

    def get_soil(self, code: str) -> PersistableSoil:
        """
        Gets an existing soil with the given soil code.

        Args:
            code (str): the code of the soil

        Returns:
            PersistableSoil: the soil
        """
        return self.soils.get_soil(code=code)

    def get_soil_by_name(self, name: str) -> PersistableSoil:
        """
        Gets an existing soil with the given soil name.

        Args:
            name (str): the name of the soil

        Returns:
            PersistableSoil: the soil
        """
        return self.soils.get_soil_by_name(name=name)

    def add_head_line(
        self,
        points: list[Point],
        label: str = "",
        notes: str = "",
        is_phreatic_line: bool = False,
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> int:
        """
        Add head line to the model

        Args:
            points (list[Point]): list of Point classes
            label (str): label defaults to empty string
            notes (str): notes defaults to empty string
            is_phreatic_line (bool): set as phreatic line, defaults to False
            scenario_index (int | None): scenario to add to, defaults to the current scenario
            stage_index (int | None): stage to add to, defaults to the current stage

        Returns:
            bool: id of the added headline
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        waternet = self._get_waternet(scenario_index, stage_index)

        persistable_headline = waternet.add_head_line(
            str(self._get_next_id()), label, notes, points, is_phreatic_line
        )
        return persistable_headline.Id

    def add_reference_line(
        self,
        points: list[Point],
        bottom_headline_id: str | None = None,
        top_head_line_id: str | None = None,
        label: str = "",
        notes: str = "",
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> int:
        """
        Add reference line to the model

        Args:
            points (list[Point]): list of Point classes
            bottom_headline_id (int): id of the headline to use as the bottom headline
            top_head_line_id (int): id of the headline to use as the top headline
            label (str): label defaults to empty string
            notes (str): notes defaults to empty string
            scenario_index (int | None): scenario to add to, defaults to the current scenario
            stage_index (int | None): stage to add to, defaults to the current stage

        Returns:
            int: id of the added reference line
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        waternet = self._get_waternet(scenario_index, stage_index)

        persistable_reference_line = waternet.add_reference_line(
            str(self._get_next_id()),
            label,
            notes,
            points,
            bottom_headline_id,
            top_head_line_id,
        )
        return int(persistable_reference_line.Id)

    def add_state_point(
        self,
        state_point: DStabilityStatePoint,
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> int:
        """
        Add state point to the model

        Args:
            state_point (DStabilityStatePoint): DStabilityStatePoint class
            scenario_index (int | None): scenario to add to, defaults to the current scenario
            stage_index (int | None): stage to add to, defaults to the current stage

        Returns:
            int: id of the added add_state_point
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        states = self._get_state(scenario_index, stage_index)

        try:
            _ = self._get_geometry(scenario_index, stage_index).get_layer(
                state_point.layer_id
            )
        except ValueError:
            raise ValueError(
                f"No layer with id '{state_point.layer_id} in this geometry"
            )

        state_point.id = (
            self._get_next_id()
        )  # the user does not know the id so we have to add it
        persistable_state_point = state_point._to_internal_datastructure()
        states.add_state_point(persistable_state_point)
        return int(persistable_state_point.Id)

    def add_state_line(
        self,
        points: list[Point],
        state_points: list[DStabilityStateLinePoint],
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> int:
        """
        Add state line. From the Soils, only the state parameters are used.

        points are a list of points with x,z coordinates
        state_point are a list of DStabilityStateLinePoint where ONLY the x is used, the Z will be calculated

        Args:
            points (list[Point]): The geometry points of the state line.
            state_point (list[DStabilityStatePoint]): The list of state point values.
            scenario_index (int | None): scenario to add to, defaults to the current scenario.
            stage_index (int | None): stage to add to, defaults to the current stage.

        Returns:
            PersistableStateLine: The created state line
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        states = self._get_state(scenario_index, stage_index)

        # each point should belong to a layer
        persistable_points = []

        for point in points:
            point.id = self._get_next_id()  # assign a new id
            persistable_points.append(PersistablePoint(X=point.x, Z=point.z))

        persistable_state_line_points = []
        for state_point in state_points:
            state_point.id = self._get_next_id()  # assign a new id
            persistable_state_line_points.append(
                state_point._to_internal_datastructure()
            )

        return states.add_state_line(persistable_points, persistable_state_line_points)

    def add_state_correlation(
        self,
        correlated_state_ids: list[int],
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ):
        """
        Add state correlation between the given state point ids.

        Args:
            correlated_state_ids (list[int]): The state point ids to correlate.
            scenario_index (int | None): scenario to add to, defaults to the current scenario.
            stage_index (int | None): stage to add to, defaults to the current stage.

        Returns:
            None
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        state_correlations = self._get_state_correlations(scenario_index, stage_index)

        for state_id in correlated_state_ids:
            try:
                _ = self._get_state(scenario_index, stage_index).get_state(state_id)
            except ValueError:
                raise ValueError(f"No state point with id '{state_id} in this geometry")

        persistable_state_correlation = PersistableStateCorrelation(
            CorrelatedStateIds=correlated_state_ids, IsFullyCorrelated=True
        )

        state_correlations.add_state_correlation(persistable_state_correlation)

    def add_excavation(
        self,
        points: list[Point],
        label: str,
        notes: str = "",
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ):
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        persistable_excavation = PersistableExcavation(
            Label=label,
            Notes=notes,
            Points=[PersistablePoint(X=p.x, Z=p.z) for p in points],
        )
        self._get_excavations(scenario_index, stage_index).append(
            persistable_excavation
        )

    def add_load(
        self,
        load: DStabilityLoad,
        consolidations: list[Consolidation] | None = None,
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> None:
        """Add a load to the object.

        The geometry should be defined before adding loads.

        If no consolidations are provided, a Consolidation with default values will be made for each SoilLayer.
        It is not possible to set consolidation degrees of loads afterwards since they don't have an id.

        Args:
            load: A subclass of DStabilityLoad.
            scenario_index (int | None): scenario to add to, defaults to the current scenario.
            stage_index (int | None): stage to add to, defaults to the current stage.

        Raises:
            ValueError: When the provided load is no subclass of DStabilityLoad, an invalid stage_index is provided, or the datastructure is no longer valid.
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        if not issubclass(type(load), DStabilityLoad):
            raise ValueError(
                f"load should be a subclass of DstabilityReinforcement, received {load}"
            )
        if self.datastructure.has_soil_layers(
            scenario_index, stage_index
        ) and self.datastructure.has_loads(scenario_index, stage_index):
            if consolidations is None:
                consolidations = self._get_default_consolidations(
                    scenario_index, stage_index
                )
            else:
                self._verify_consolidations(consolidations, scenario_index, stage_index)
            self._get_loads(scenario_index, stage_index).add_load(load, consolidations)
        else:
            raise ValueError(
                f"No loads found for scenario {scenario_index} stage {stage_index}"
            )

    def add_soil_layer_consolidations(
        self,
        soil_layer_id: int,
        consolidations: list[Consolidation] | None = None,
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> None:
        """Add consolidations for a layer (layerload).

        Consolidations cannot be added when adding soil layers since in the consolidations, all other soil layers need to be referred.
        Therefore, all soillayers in a stage should be defined before setting consolidation and
        the number of consolidations given should equal the amount of layers.

        Args:
            soil_layer_id: Consolidation is set for this soil layer id.
            consolidations: List of Consolidation. Must contain a Consolidation for every other layer.
            scenario_index (int | None): scenario to add to, defaults to the current scenario.
            stage_index (int | None): stage to add to, defaults to the current stage.

        Raises:
            ValueError: When the provided load is no subclass of DStabilityLoad, an invalid stage_index is provided, or the datastructure is no longer valid.
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        if self.datastructure.has_soil_layer(
            scenario_index, stage_index, soil_layer_id
        ) and self.datastructure.has_loads(scenario_index, stage_index):
            if consolidations is None:
                consolidations = self._get_default_consolidations(
                    scenario_index, stage_index, soil_layer_id
                )
            else:
                self._verify_consolidations(
                    consolidations, scenario_index, stage_index, soil_layer_id
                )

            self._get_loads(scenario_index, stage_index).add_layer_load(
                soil_layer_id, consolidations
            )
        else:
            raise ValueError(
                f"No soil layer loads found for scenario {scenario_index} stage {stage_index}"
            )

    def _get_default_consolidations(
        self,
        scenario_index: int,
        stage_index: int,
        exclude_soil_layer_id: int | None = None,
    ) -> list[Consolidation]:
        """Length of the consolidations is equal to the amount of soil layers.

        If exclude_soil_layer_id is provided, that specific soil layer id is not included in the consolidations.
        """
        if self.datastructure.has_soil_layers(scenario_index, stage_index):
            soil_layer_ids = self._get_soil_layers(scenario_index, stage_index).get_ids(
                exclude_soil_layer_id
            )
            return [Consolidation(layer_id=layer_id) for layer_id in soil_layer_ids]

        raise ValueError(f"No soil layers found for stage at index {stage_index}")

    def _verify_consolidations(
        self,
        consolidations: list[Consolidation],
        scenario_index: int,
        stage_index: int,
        exclude_soil_layer_id: int | None = None,
    ) -> None:
        if self.datastructure.has_soil_layers(scenario_index, stage_index):
            consolidation_soil_layer_ids: set[str] = {
                str(c.layer_id) for c in consolidations
            }
            soil_layer_ids = self._get_soil_layers(scenario_index, stage_index).get_ids(
                exclude_soil_layer_id
            )

            if consolidation_soil_layer_ids != soil_layer_ids:
                raise ValueError(
                    f"Received consolidations ({consolidation_soil_layer_ids}) should contain all soil layer ids ({soil_layer_ids})"
                )
        else:
            raise ValueError(f"No soil layers found for stage at index {stage_index}")

    def add_reinforcement(
        self,
        reinforcement: DStabilityReinforcement,
        scenario_index: int | None = None,
        stage_index: int | None = None,
    ) -> None:
        """Add a reinforcement to the model.

        Args:
            reinforcement: A subclass of DStabilityReinforcement.
            scenario_index (int | None): scenario to add to, defaults to the current scenario.
            stage_index (int | None): stage to add to, defaults to the current stage.

        Returns:
            int: Assigned id of the reinforcements (collection object of all reinforcements for a stage).

        Raises:
            ValueError: When the provided reinforcement is no subclass of DStabilityReinforcement, an invalid stage_index is provided, or the datastructure is no longer valid.
        """
        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        if not issubclass(type(reinforcement), DStabilityReinforcement):
            raise ValueError(
                f"reinforcement should be a subclass of DstabilityReinforcement, received {reinforcement}"
            )

        if self.datastructure.has_reinforcements(scenario_index, stage_index):
            self._get_reinforcements(scenario_index, stage_index).add_reinforcement(
                reinforcement
            )
        else:
            raise ValueError(
                f"No reinforcements found for scenario {scenario_index} stage {stage_index}"
            )

    def add_soil_correlation(self, list_correlated_soil_ids: list[str]):
        """Add a soil correlation to the model.

        Args:
            list_correlated_soil_ids: A list of soil ids that are correlated.
        """
        self.soil_correlations.add_soil_correlation(list_correlated_soil_ids)

    def set_model(
        self,
        analysis_method: DStabilityAnalysisMethod,
        scenario_index: int | None = None,
        calculation_index: int | None = None,
    ) -> None:
        """Sets the model and applies the given parameters

        Args:
            analysis_method (DStabilityAnalysisMethod): A subclass of DStabilityAnalysisMethod.
            scenario_index (int | None): scenario to add to, defaults to the current scenario
            calculation_index (int | None): calculation to add to, defaults to the current calculation

        Raises:
            ValueError: When the provided analysis method is no subclass of DStabilityAnalysisMethod,
            an invalid stage_index is provided, the analysis method is not known or the datastructure is no longer valid.
        """
        scenario_index = self.get_scenario_index(scenario_index)
        calculation_index = self.get_calculation_index(calculation_index)

        calculationsettings = self._get_calculation_settings(
            scenario_index, calculation_index
        )

        _analysis_method_mapping = {
            AnalysisType.BISHOP: calculationsettings.set_bishop,
            AnalysisType.BISHOP_BRUTE_FORCE: calculationsettings.set_bishop_brute_force,
            AnalysisType.SPENCER: calculationsettings.set_spencer,
            AnalysisType.SPENCER_GENETIC: calculationsettings.set_spencer_genetic,
            AnalysisType.UPLIFT_VAN: calculationsettings.set_uplift_van,
            AnalysisType.UPLIFT_VAN_PARTICLE_SWARM: calculationsettings.set_uplift_van_particle_swarm,
        }

        try:
            _analysis_method_mapping[analysis_method.analysis_type](
                analysis_method._to_internal_datastructure()
            )
        except KeyError:
            raise ValueError(
                f"Unknown analysis method {analysis_method.analysis_type.value} found"
            )

    def get_scenario_index(self, scenario_index: int | None):
        if scenario_index is None:
            return self.current_scenario
        else:
            return scenario_index

    def get_stage_index(self, stage_index: int | None):
        if stage_index is None:
            return self.current_stage
        else:
            return stage_index

    def get_calculation_index(self, calculation_index: int | None):
        if calculation_index is None:
            return self.current_calculation
        else:
            return calculation_index

    @staticmethod
    def get_soil_id_from_layer_id(
        layers: SoilLayerCollection, layer_id: str
    ) -> str | None:
        for layer in layers.SoilLayers:
            if layer.LayerId == layer_id:
                return layer.SoilId
        return None

    @staticmethod
    def get_color_from_soil_id(
        soil_visualizations: SoilVisualisation, soil_id: str
    ) -> str:
        for soil_visualization in soil_visualizations.SoilVisualizations:
            if soil_visualization.SoilId == soil_id:
                return soil_visualization.Color

        return "#88888888"

    def _get_color_of_layer(
        self, layers_collection: SoilLayerCollection, layer: PersistableLayer
    ) -> str:
        layer_id = layer.Id
        # use the layer id to get the soil type id
        soil_type_id = DStabilityModel.get_soil_id_from_layer_id(
            layers_collection, layer_id
        )
        # get the color of the soil type
        color = DStabilityModel.get_color_from_soil_id(
            self.input.soilvisualizations, soil_type_id
        )
        return color.replace("#80", "#")

    def plot(self, scenario_index: int | None = None, stage_index: int | None = None):

        scenario_index = self.get_scenario_index(scenario_index)
        stage_index = self.get_stage_index(stage_index)

        geometry = self._get_geometry(scenario_index, stage_index)
        layers_collection = self._get_soil_layers(scenario_index, stage_index)
        fig, ax = plt.subplots()
        # loop over the layers
        for layer in geometry.Layers:
            # get list of x and y coordinates
            x = [p.X for p in layer.Points]
            y = [p.Z for p in layer.Points]
            # get color of layer
            color = self._get_color_of_layer(layers_collection, layer)
            # create a polygon
            ax.fill(x, y, color=color, edgecolor='#222222', label=layer.Label)
        ax.grid(linestyle=':')
        ax.legend()

        ax.set_title(self.scenarios[scenario_index].Label + ":" +
                     self.scenarios[scenario_index].Stages[stage_index].Label)
        return fig, ax
