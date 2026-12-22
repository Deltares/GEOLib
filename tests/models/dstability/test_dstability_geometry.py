import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from geolib.geometry import Point
from shapely.geometry import Polygon, LineString
from geolib.models.dstability.dstability_model import DStabilityModel
from geolib.models.dstability.internal import PersistablePoint
from geolib.soils import Soil
from tests.utils import TestUtils


class TestDStabilityGeometry:
    @pytest.mark.unittest
    def test_dstability_add_layer_without_soil_raises(self):
        dstability_model = DStabilityModel()
        points = [
            Point(x=-20.0, z=2.0),
            Point(x=50.0, z=2.0),
            Point(x=50.0, z=-5.0),
            Point(x=-20.0, z=-5.0),
        ]

        with pytest.raises(ValueError):
            _ = dstability_model.add_layer(points=points, soil_code="Peat")

    @pytest.mark.unittest
    def test_dstability_add_layer_with_soil(self):
        dstability_model = DStabilityModel()
        points = [
            Point(x=-20.0, z=2.0),
            Point(x=50.0, z=2.0),
            Point(x=50.0, z=-5.0),
            Point(x=-20.0, z=-5.0),
        ]

        _ = dstability_model.add_soil(Soil(code="Peat"))
        dstability_model.add_layer(points=points, soil_code="Peat")
        assert len(dstability_model.datastructure.soillayers[0].SoilLayers) == 1

    @pytest.mark.unittest
    def test_dstability_add_layer_2points_raises(self):
        dstability_model = DStabilityModel()
        points = [
            Point(x=-20.0, z=2.0),
            Point(x=50.0, z=2.0)        ]

        with pytest.raises(ValueError):
            _ = dstability_model.add_layer(points=points, soil_code="Peat")

    @pytest.mark.unittest
    def test_dstability_add_layer_3points(self):
        dstability_model = DStabilityModel()
        points = [
            Point(x=-20.0, z=2.0),
            Point(x=50.0, z=2.0),
            Point(x=50.0, z=-5.0),
        ]

        _ = dstability_model.add_soil(Soil(code="Peat"))
        dstability_model.add_layer(points=points, soil_code="Peat")
        assert len(dstability_model.datastructure.soillayers[0].SoilLayers) == 1

    @pytest.mark.unittest
    @pytest.mark.parametrize(
        "file_path", [pytest.param("dstability/example_1.stix", id="Input Structure")]
    )
    def test_given_data_contains_num_soillayers(self, file_path: str):
        # 1. Set up test data.
        test_input_filepath = Path(TestUtils.get_local_test_data_dir(file_path))
        dstability_model = DStabilityModel()

        # 2. Verify initial expectations.
        assert os.path.exists(test_input_filepath)

        # 3. Run test.
        dstability_model.parse(test_input_filepath)
        assert len(dstability_model.datastructure.soillayers[0].SoilLayers) == 2

    @pytest.mark.unittest
    @pytest.mark.parametrize(
        "file_path", [pytest.param("dstability/example_1.stix", id="Input Structure")]
    )
    def test_given_data_soillayer_polygon_points_equal(self, file_path: str):
        # 1. Set up test data.
        test_input_filepath = Path(TestUtils.get_local_test_data_dir(file_path))
        dstability_model = DStabilityModel()

        # 2. Verify initial expectations.
        assert os.path.exists(test_input_filepath)

        # 3. Run test.
        dstability_model.parse(test_input_filepath)
        expected_polygon_coords = [
            (70.0, 0.0),
            (20.0, 0.0),
            (20.0, 10.0),
            (30.0, 10.0),
            (50.0, 10.0),
            (70.0, 10.0),
        ]

        layer = dstability_model.datastructure.geometries[3].Layers[0]
        found_polygon_coords = [(p.X, p.Z) for p in layer.Points]
        assert expected_polygon_coords == found_polygon_coords

    @pytest.mark.unittest
    def test_layer_with_incorrectly_ordered_points_are_fixed(self):
        layer = [
            Point(x=-50, z=-10),
            Point(x=20, z=-10),
            Point(x=40, z=-10),
            Point(x=30, z=-10),
            Point(x=50, z=-10),
            Point(x=50, z=-20),
            Point(x=20, z=-20),
            Point(x=40, z=-20),
            Point(x=30, z=-20),
            Point(x=-50, z=-20),
        ]

        dstability_model = DStabilityModel()
        dstability_model.add_soil(Soil(code="Peat"))
        dstability_model.add_layer(points=layer, soil_code="Peat")

        expected_layer = [
            PersistablePoint(X=-50, Z=-10),
            PersistablePoint(X=20, Z=-10),
            PersistablePoint(X=30, Z=-10),
            PersistablePoint(X=40, Z=-10),
            PersistablePoint(X=50, Z=-10),
            PersistablePoint(X=50, Z=-20),
            PersistablePoint(X=40, Z=-20),
            PersistablePoint(X=30, Z=-20),
            PersistablePoint(X=20, Z=-20),
            PersistablePoint(X=-50, Z=-20),
        ]

        # The layer coordinates need to be a closed chain, but the order does not matter.
        actual_layer = dstability_model.datastructure.geometries[0].Layers[0].Points
        target = expected_layer[0]
        start = actual_layer.index(target)
        actual_layer = actual_layer[start:] + actual_layer[:start]
        assert ( actual_layer == expected_layer )

    @pytest.mark.unittest
    def test_layer_with_missing_points_on_edge_are_fixed(self):
        layer1 = [
            Point(x=-50, z=-10),
            Point(x=50, z=-10),
            Point(x=50, z=-20),
            Point(x=-50, z=-20),
        ]

        layer2 = [
            Point(x=-50, z=-10),
            Point(x=-25, z=-10),
            Point(x=25, z=-10),
            Point(x=50, z=-10),
            Point(x=50, z=20),
            Point(x=-50, z=20),
        ]

        dstability_model = DStabilityModel()
        dstability_model.add_soil(Soil(code="Peat"))
        dstability_model.add_layer(points=layer1, soil_code="Peat")
        dstability_model.add_layer(points=layer2, soil_code="Peat")

        expected_layer = [
            PersistablePoint(X=50, Z=-20),
            PersistablePoint(X=-50, Z=-20),
            PersistablePoint(X=-50, Z=-10),
            PersistablePoint(X=-25, Z=-10),
            PersistablePoint(X=25, Z=-10),
            PersistablePoint(X=50, Z=-10),
        ]

        # The layer coordinates need to be a closed chain, but the order does not matter.
        actual_layer = dstability_model.datastructure.geometries[0].Layers[0].Points
        target = expected_layer[0]
        start = actual_layer.index(target)
        actual_layer = actual_layer[start:] + actual_layer[:start]
        assert ( actual_layer == expected_layer )

    @pytest.mark.unittest
    def test_multiple_layers_with_missing_points_on_edge_are_fixed(self):
        layer1 = [
            Point(x=0, z=0),
            Point(x=100, z=0),
            Point(x=100, z=10),
            Point(x=0, z=10),
        ]

        layer2 = [
            Point(x=10, z=10),
            Point(x=20, z=10),
            Point(x=20, z=20),
            Point(x=10, z=20),
        ]

        layer3 = [
            Point(x=25, z=10),
            Point(x=20, z=15),
            Point(x=25, z=20),
            Point(x=30, z=15),
            Point(x=30, z=10),
        ]

        dstability_model = DStabilityModel()
        dstability_model.add_soil(Soil(code="Peat"))
        dstability_model.add_layer(points=layer1, soil_code="Peat", label="L1")
        dstability_model.add_layer(points=layer2, soil_code="Peat", label="L2")
        dstability_model.add_layer(points=layer3, soil_code="Peat", label="L3")

        expected_layer = [
            PersistablePoint(X=100, Z=0),
            PersistablePoint(X=0, Z=0),
            PersistablePoint(X=0, Z=10),
            PersistablePoint(X=10, Z=10),
            PersistablePoint(X=20, Z=10),
            PersistablePoint(X=25, Z=10),
            PersistablePoint(X=30, Z=10),
            PersistablePoint(X=100, Z=10),
        ]

        # The layer coordinates need to be a closed chain, but the order does not matter.
        actual_layer = dstability_model.datastructure.geometries[0].Layers[0].Points
        target = expected_layer[0]
        start = actual_layer.index(target)
        actual_layer = actual_layer[start:] + actual_layer[:start]
        assert ( actual_layer == expected_layer )

    @pytest.mark.unittest
    def test_dstability_add_layer_overwrite(self):
        r"""

        O------------------------------------------O
        | fourth  o..........o..........o          |
        |         : first =  : third    :          |
        |         : second   :          :          |
        |         o..........o..........o          |
        O------------------------------------------O

         """

        dm = DStabilityModel()

        points = [Point(x=25, z=-10),  Point(x=25, z=10), # a 2nd layer not connected to the first
                  Point(x=50, z=10),   Point(x=50, z=-10)]
        layer_id1 = dm.add_layer(points, 'Sand', label='first')

        # overwrite with exactly same layer: old layer should disappear
        layer_id2 = dm.add_layer(points, 'Sand', label='second')
        assert len(layer_id2) == 2
        assert layer_id2[1] < 0
        assert dm.get_layer_values_by_id(layer_id2[0])[1].Label=='second'

        # add adjacent layer
        points = [Point(x=50, z=-10),  Point(x=50, z=10), # a 2nd layer not connected to the first
                  Point(x=75, z=10),   Point(x=75, z=-10)]
        layer_id3 = dm.add_layer(points, 'Sand', label='first')        

        # overwrite 2 layers with a bigger one: both old layers should be removed
        points = [Point(x=0, z=-20),  Point(x=0, z=20),
                  Point(x=100, z=20),   Point(x=100, z=-20)]
        layer_id4 = dm.add_layer(points, 'Sand', label='fourth')
        assert len(layer_id4) == 3
        assert layer_id4[1] < 0
        assert layer_id4[2] < 0
        assert dm.get_layer_values_by_id(layer_id4[0])[1].Label=='fourth'

        # dm.serialize('test_dstability_add_layer_overwrite.stix')
        # fig, ax = dm.plot()
        # fig.savefig('test_dstability_add_layer_overwrite.png', dpi=300)


    @pytest.mark.unittest
    def test_dstability_add_layer_overlapping_splitting(self):
        r"""
                   o------o
                   |      |                                            o---o   o---o
                   |touch |   o------o                                 |:c:|   |:v:|
                   |  on  |   |pressd|                                 |:v:|   |:v:|
        o----------o------o---o  in  o---o------o--------------o---o---o:r:o---o:r:o-------o z=0
        |                     |      |   |touch |              |:c:|   |:1:|   |:2:|       |
        |                     o------o   |  in  |   o------o   |:o:|   o---o---o---o       |
        |                                |      |   |      |   |:v:|   |   .   .   |       |
        |     base                       o------o   |lense |   |:e:|   |   .   .   |       |
        |                                           |      |   |:r:|   |   .   .   |       |
        |                                           o------o   |:::|   o---o---o---o       |
        |                                                      |:::|   |:::|   |:::|       |
        o------------------------------------------------------o---o---o---o---o:::o-------o z=-10
                                                                               |:::|
                                                                               o---o
        after which the base layer has been split into 5 parts |:::|

        o......o
        :      :
        :      :   o------o
        :      :   |      |                                            o---o   o---o
        o......o   |      |   o------o                                 |   |   |   |
                   |      |   |      |                                 |   |   |   |
        o----------o------o---o      o---o------o--------------o---o---o   o---o   o-------o z=0
        |1::::::::::::::::::::|      |:::|      |::::::::::::::|   |2::|   |3t:|   |:4:::::|
        |:::::::::::::::::::::o------o:::|      |:::o------o:::|   |:::o --o---o---o:::::::|
        |::::::::::::::::::::::::::::::::|      |:::|      |:::|   |:::|   .   .   |:::::::|
        |::::::::::::::::::::::::::::::::o------o:::|      |:::|   |:::|   .   .   |:::::::|
        |:::::::::::::::::::::::::::::::::::::::::::|      |:::|   |:::|   .   .   |:::::::|
        |:::::::::::::::::::::::::::::::::::::::::::o------o:::|   |:::o---o---o---o:::::::|
        |::::::::::::::::::::::::::::::::::::::::::::::::::::::|   |:::|   |3b:|   |:::::::|
        o------------------------------------------------------o---o---o---o---o   o-------o z=-10
                                                                               |   |
                                                                               o---o
        """

        dm = DStabilityModel()

        INPUT = {}
        INPUT['base']          = [Point(x=-50, z=0),   Point(x=50, z=0),
                                  Point(x=50, z=-10),  Point(x=-50, z=-10)]   

        # The baselayer should receive cuts from each overlapping new layer,
        # possibly leading to splitting.

        INPUT['touchon']       = [Point(x=-35, z=6),    Point(x=-30, z=6),
                                  Point(x=-30, z=0),    Point(x=-35, z=0),]

        INPUT['pressedin']     = [Point(x=-25, z=3),    Point(x=-20, z=3),
                                  Point(x=-20, z=-3),   Point(x=-25, z=-3),]

        INPUT['touchin']       = [Point(x=-15, z=0),    Point(x=-10, z=0),
                                  Point(x=-10, z=-6),   Point(x=-15, z=-6),]

        INPUT['lense']         = [Point(x= -5, z=-2),   Point(x=  0, z=-2),
                                  Point(x=  0, z=-8),   Point(x= -5, z=-8),]

        INPUT['cover']         = [Point(x=  5, z=0),    Point(x= 10, z=0),
                                  Point(x= 10, z=-10),  Point(x=  5, z=-10),]

        INPUT['cover1p']       = [Point(x= 15, z=2),    Point(x= 20, z=2),
                                  Point(x= 20, z=-10),  Point(x= 15, z=-10),]
        INPUT['cover1pt']      = [Point(x= 15, z=2),    Point(x= 20, z=2),
                                  Point(x= 20, z=-2),  Point(x= 15, z=-2),] # tompouce top
        INPUT['cover1pb']      = [Point(x= 15, z=-8),    Point(x= 20, z=-8),
                                  Point(x= 20, z=-10),  Point(x= 15, z=-10),] # tompouce bottom

        INPUT['cover2p']       = [Point(x= 25, z=2),    Point(x= 30, z=2),
                                  Point(x= 30, z=-12),  Point(x= 25, z=-12),]
        INPUT['cover2pt']      = [Point(x= 25, z=2),    Point(x= 30, z=2),
                                  Point(x= 30, z=-2),  Point(x= 25, z=-2),]   # tompouce top
        INPUT['cover2pb']      = [Point(x= 25, z=-8),    Point(x= 30, z=-8),
                                  Point(x= 30, z=-12),  Point(x= 25, z=-12),] # tompouce bottom


        INPUT['tompouce']      =  [Point(x= 15, z=-2),    Point(x= 30, z=-2),
                                   Point(x= 30, z=-8),    Point(x= 15, z=-8),]

        soil_and_layer_labels = [
            ("Sand",           1, "base"),
            ("H_Ro_z&k",       1, "touchon"),   # intersects
            ("H_vbv_v",        1, "pressedin"), # intersects & crosses & overlaps            : base looses overlap
            ("H_vhv_v",        1, "touchin"),   # intersects   .         .        & contains : base looses overlap
            ("H_Rk_k_shallow", 1, "lense"),     # .            .         .          contains : base looses overlap
            ("H_Aa_ht_new",    2, "cover"),     # intersects & .         .          contains : base becomes MultiPolygon
            ("H_Aa_ht_old",    2, "cover1p"),   # intersects & .       & overlaps   .        : base becomes MultiPolygon
            ("H_Rk_k_deep",    2, "cover2p"),   # intersects & crosses & overlaps   .        : base becomes MultiPolygon
            ("S_Tau material", 4, "tompouce"),  # intersects & crosses & overlaps 4x: so 3 new layers created
        ]

        for soil, n, label in soil_and_layer_labels:
            layer_id = dm.add_layer(INPUT[label], soil, label=f'{label} ({soil})')
            print(soil, label, layer_id)
            assert isinstance(layer_id, int) or len(layer_id)==n # check splitting of layers leading to new layers

        # dm.serialize('test_adding_overlapping_layers_and_surface.stix')
        # fig, ax = dm.plot()
        # fig.savefig('test_adding_overlapping_layers_and_surface.png', dpi=300)

        expected_polygon_coords = {}

        # the base has been split into 4 polygons
        expected_polygon_coords['base1'] = ((-50.0,-10.0),(-50.0,0.0),(-35.0,0.0),(-30.0,0.0),(-25.0,0.0),(-25.0,-3.0),(-20.0,-3.0),(-20.0,0.0),(-15.0,0.0),(-15.0,-6.0),(-10.0,-6.0),(-10.0,0.0),(5.0,0.0),(5.0,-10.0),)
        expected_polygon_coords['base2'] = ((10.0,-10.0),(10.0,0.0),(15.0,0.0),(15.0,-10.0))
        expected_polygon_coords['base3t'] = ((20.0,-2.0),(20.0,0.0),(25.0,0.0),(25.0,-2.0))
        expected_polygon_coords['base3b'] = ((20.0,-10.0),(20.0,-8),(25.0,-8),(25.0,-10.0))
        expected_polygon_coords['base4'] =  ((30.0,-10.0),(30.0,0.0),(50.0,0.0),(50.0,-10.0))

        # redefine final tompouce: it has now extra connection points
        expected_polygon_coords['tompouce'] =  (( 15, -2),( 20,-2),( 25,-2),( 30, -2),(30,-8),(25,-8),(20,-8),(15,-8))
        
        # these newly added layers should be present added AS-IS: they have no extra connection points
        newlayers = ['touchon', 'pressedin', 'touchin', 'lense', 'cover', 'cover1pt', 'cover1pb', 'cover2pt', 'cover2pb']
        for newlayer in newlayers:
            expected_polygon_coords[newlayer] = tuple([(p.x,p.z) for p in INPUT[newlayer]])
        
        # check if each requested layer is actually in D-stability
        for key in expected_polygon_coords.keys():
            checks = []
            for layer in dm.datastructure.geometries[-1].Layers:
                checks.append(dm.to_shapely_polygon(layer.Points).equals(Polygon(expected_polygon_coords[key])))
            assert any(checks)

        # check if each D-stability layer is in the requested set
        for layer in dm.datastructure.geometries[-1].Layers:
            checks = []
            for key in expected_polygon_coords.keys():
                checks.append(dm.to_shapely_polygon(layer.Points).equals(Polygon(expected_polygon_coords[key])))
            assert any(checks)


    @pytest.mark.unittest
    def test_make_valid(self):

        r"""
                        _________
                       /         \
                      /   dike    \
        o------------o----o--------o------------o
        |                  \                    |
        |  layer_L          \          layer_R  |
        |                    \                  |
        o---------------------o-----------------o
        |                                       |
        | layer_base   o---------o              |
        |             /  oldlens  \             |
        o------------o-------------o------------o
        
        Where for layer_L the segments ==||\\ are kept, while segment xx is discarded
                        _________
                       /         \
                      /   dike    \
        o============o====o--------o------------o
        ||:::::::::::::::::\\                   |
        ||:layer_L::::::::::\\         layer_R  |
        ||:::::::::::::::::::\\                 |
        o=====================oxxxxxxxxxxxxxxxxxo
        |                                       |
        | layer_base   o---------o              |
        |             /  oldlens  \             |
        o------------o-------------o------------o
        """

        dm = DStabilityModel()
        layer_base = [
            Point(x=-50, z=0),  # LL
            Point(x=-50, z=10), # UL
                                # extra point [B] will be added at T-crosscorads with layer_L/layer_R
            Point(x=50, z=10),  # UR
            Point(x=50, z=0),   # LR
        ]
        layer_L = [
            Point(x=-50, z=5), # LL
            Point(x=-50, z=10),# UL
            Point(x=-1, z=10), # [A]
            Point(x= 1, z=5),  # [B]
            Point(x=50, z=5),  # UR - LineString will be removed
        ]
        layer_R = [
            Point(x=-50, z=5), # LL - LineString will be removed
            Point(x=1, z=5),   # [A]
            Point(x=-1, z=10), # [B]
            Point(x=50, z=10), # UR
            Point(x=50, z=5),  # LR
        ]
        dike = [
            Point(x=-50, z=10), # L- LineString will be removed 
                Point(x=-10, z=10),
                Point(x=-5, z=12),
                Point(x=5, z=12),
                Point(x=10, z=10),
            Point(x=50, z=10),  # R- LineString will be removed 
                                # extra point [A] will be added at T-crosscorads with layer_L/layer_R
        ]
        oldlens = [
            Point(x=-50, z=0), # L- LineString will be removed 
                Point(x=-10, z=0),
                Point(x=-5, z=2),
                Point(x=5, z=2),
                Point(x=10, z=0),
            Point(x=50, z=0),  # R- LineString will be removed 
        ]

        layers_and_soils_labels = [
            (layer_base, "H_Rk_k_deep", "layer_base"), # gamma 15.6 choose clay for OCR/POP
            (layer_L, "H_Aa_ht_old", "layer_L"),    # gamma 18
            (layer_R, "H_Aa_ht_new", "layer_R"),    # gamma 19.3
            (dike, "H_vbv_v", "dike"),    # gamma 19.3
            (oldlens, "H_vbv_v", "oldlens"),    # gamma 19.3
        ]

        layer_ids = []
        for layer, soil, label in layers_and_soils_labels:
            layer_id = dm.add_layer(layer, soil, label=label)
            layer_ids.append(layer_id)

        expected_polygon_coords = {}

        expected_polygon_coords['layer_base'] = ((50.0,5.0),(50.0,0.0),(10.0,0.0),(5.0,2.0),(-5.0,2.0),(-10.0,0.0),(-50.0,0.0),(-50.0,5.0),(1.0,5.0),)
        expected_polygon_coords['layer_L'] = ((-50.0,5.0),(-50.0,10.0),(-10.0,10.0),(-1.0,10.0),(1.0,5.0),)
        expected_polygon_coords['layer_R'] = ((10.0,10.0),(50.0,10.0),(50.0,5.0),(1.0,5.0),(-1.0,10.0))
        expected_polygon_coords['dike'] = ((-1.0,10.0),(-10.0,10.0),(-5.0,12.0),(5.0,12.0),(10.0,10.0))
        expected_polygon_coords['oldlens'] = ((5.0,2.0),(10.0,0.0),(-10.0,0.0),(-5.0,2.0))

        # check each output is in result
        checks = []
        for key in expected_polygon_coords.keys():
            for layer in dm.datastructure.geometries[-1].Layers:
                if key == layer.Label:
                    checks.append(dm.to_shapely_polygon(layer.Points).equals(Polygon(expected_polygon_coords[key])))
        assert all(checks) and len(checks)==5
