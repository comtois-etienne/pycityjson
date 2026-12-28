import pytest

from pycityjson import io
from pycityjson.model import City, GeometryInstance, GeometryPrimitive, TransformationMatrix

MEMBERS = ('type', 'lod', 'boundaries', 'semantics', 'material', 'texture')


@pytest.fixture
def city() -> City:
    """
    Parse a building whose geometry has semantics, materials and a texture.

    :return: City, city with one CompositeSurface.
    """
    geometry = {
        'type': 'CompositeSurface',
        'lod': '2',
        'boundaries': [[[0, 1, 2]], [[0, 2, 3]], [[0, 1, 3]]],
        'semantics': {'surfaces': [{'type': 'RoofSurface', 'slope': 30}, {'type': 'WallSurface'}], 'values': [0, 1, 1]},
        'material': {'visual': {'value': 0}, 'thermal': {'values': [0, 1, None]}},
        'texture': {'visual': {'values': [[[0, 0, 1, 2]], [[None]], [[None]]]}},
    }
    source = {
        'type': 'CityJSON',
        'version': '2.0',
        'transform': {'scale': [0.001, 0.001, 0.001], 'translate': [0, 0, 0]},
        'appearance': {
            'materials': [{'name': 'red'}, {'name': 'blue'}],
            'textures': [{'type': 'PNG', 'image': 'roof.png'}],
            'vertices-texture': [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]],
        },
        'vertices': [[0, 0, 0], [1000, 0, 0], [1000, 1000, 0], [0, 0, 1000]],
        'CityObjects': {'building': {'type': 'Building', 'geometry': [geometry]}},
    }
    return io.CityParser(source).parse()


def _serialize(city: City) -> dict:
    """
    Serialize the geometry of the building.

    :param city: City, city containing the building.
    :return: dict, CityJSON geometry.
    """
    geometry = io.CitySerializer(city).serialize(purge_vertices=False)['CityObjects']['building']['geometry'][0]
    assert set(geometry) == set(MEMBERS)
    return geometry


def _geometry(city: City) -> GeometryPrimitive:
    """
    Get the geometry of the building.

    :param city: City, city containing the building.
    :return: GeometryPrimitive, geometry of the building.
    """
    return city.cityobjects['building'].geometries[0]


def test_instance_conversion_keeps_everything(city: City) -> None:
    expected = _serialize(city)
    instance = GeometryInstance(_geometry(city), TransformationMatrix())
    city.cityobjects['building'].geometries = [instance.to_geometry_primitive()]

    assert _serialize(city) == expected


def test_duplicate_keeps_everything(city: City) -> None:
    expected = _serialize(city)
    city.cityobjects['building'].geometries = [_geometry(city).duplicate()]

    assert _serialize(city) == expected


def test_at_lod_keeps_everything(city: City) -> None:
    assert _serialize(city.at_lod('2')) == _serialize(city)


def test_duplicate_has_independent_semantics_and_texture(city: City) -> None:
    geometry = _geometry(city)
    duplicate = geometry.duplicate()
    roof, wall, other_wall = duplicate.get_surfaces()
    roof.semantic['slope'] = 45
    duplicate.texture['visual']['values'] = []

    assert geometry.get_surfaces()[0].semantic['slope'] == 30
    assert geometry.texture['visual']['values'] != []
    assert wall.semantic is other_wall.semantic


def test_duplicate_shares_materials(city: City) -> None:
    duplicate = _geometry(city).duplicate()

    assert duplicate.get_surfaces()[0].get_material('visual') is city.materials[0]
    assert duplicate.get_surfaces()[1].get_material('thermal') is city.materials[1]
    assert duplicate.get_surfaces()[2].get_material('thermal') is None
