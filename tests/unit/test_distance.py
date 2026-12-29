import pytest

from pycityjson.model import (
    CityObject,
    CityObjects,
    GeometryInstance,
    GeometryPrimitive,
    MultiLineString,
    MultiPoint,
    MultiSurface,
    Point,
    Solid,
    TransformationMatrix,
)


def _square(x: float, y: float, z: float, size: float) -> GeometryPrimitive:
    """
    Create a horizontal square.

    :param x: float, minimum x.
    :param y: float, minimum y.
    :param z: float, height.
    :param size: float, length of the sides.
    :return: GeometryPrimitive, MultiSurface with one square.
    """
    corners = [(x, y), (x + size, y), (x + size, y + size), (x, y + size)]
    return GeometryPrimitive(MultiSurface([MultiLineString([MultiPoint([Point(a, b, z) for a, b in corners])])]))


def _add(objects: CityObjects, uuid: str, citytype: str, *geometries: GeometryPrimitive | GeometryInstance) -> CityObject:
    """
    Add an object to a collection.

    :param objects: CityObjects, collection to modify.
    :param uuid: string, identifier of the object.
    :param citytype: string, type of the object.
    :param geometries: GeometryPrimitive | GeometryInstance, geometries of the object.
    :return: CityObject, the added object.
    """
    cityobject = CityObject(objects, citytype, geometries=list(geometries), uuid=uuid)
    objects.add_cityobject(cityobject)
    return cityobject


@pytest.fixture
def objects() -> CityObjects:
    """
    Create trees and buildings where the closest building depends on the measure.

    :return: CityObjects, two trees centered on (0, 0) and (0, 30), a large and a small building.
    """
    objects = CityObjects()
    _add(objects, 'tree', 'SolitaryVegetationObject', _square(-1, -1, 0, 2))
    _add(objects, 'other-tree', 'SolitaryVegetationObject', _square(-1, 29, 0, 2))
    _add(objects, 'large', 'Building', _square(5, -20, 12, 40))
    _add(objects, 'small', 'Building', _square(-10, -1, 0, 2))
    return objects


@pytest.mark.parametrize(
    ('mode', 'use_z', 'expected'),
    [
        ('center_to_center', False, 25),
        ('center_to_edge', False, 5),
        ('edge_to_center', False, 24),
        ('center_to_center', True, (25**2 + 12**2) ** 0.5),
        ('center_to_edge', True, 13),
        ('edge_to_center', True, (24**2 + 12**2) ** 0.5),
    ],
)
def test_distance_modes(objects: CityObjects, mode: str, use_z: bool, expected: float) -> None:
    assert objects['tree'].distance_to(objects['large'], mode, use_z) == pytest.approx(expected)


def test_reverse_modes_are_symmetric(objects: CityObjects) -> None:
    tree, building = objects['tree'], objects['large']

    assert tree.distance_to(building, 'edge_to_center') == building.distance_to(tree, 'center_to_edge')
    assert tree.distance_to(building, 'center_to_center') == building.distance_to(tree, 'center_to_center')


def test_closest_depends_on_mode(objects: CityObjects) -> None:
    assert objects.get_closest(objects['tree'], 'Building').uuid() == 'large'
    assert objects.get_closest(objects['tree'], 'Building', 'center_to_center').uuid() == 'small'
    assert objects.get_closest(objects['tree'], 'Building', use_z=True).uuid() == 'small'


def test_closest_of_same_type_is_not_itself(objects: CityObjects) -> None:
    assert objects.get_closest(objects['tree'], 'SolitaryVegetationObject').uuid() == 'other-tree'
    assert objects.get_closest(objects['large'], 'Building').uuid() == 'small'


def test_closest_without_candidate(objects: CityObjects) -> None:
    road = _add(objects, 'road', 'Road')

    assert objects.get_closest(objects['tree'], 'Bridge') is None
    assert objects.get_closest(objects['tree'], 'Road') is None
    assert objects.get_closest(road, 'Building') is None
    assert road.get_center() is None
    assert objects['tree'].distance_to(road, 'center_to_center') is None


def test_unknown_mode_is_rejected(objects: CityObjects) -> None:
    with pytest.raises(ValueError, match='Unknown distance mode'):
        objects['tree'].distance_to(objects['large'], 'closest')


def test_children_are_measured_without_own_geometry(objects: CityObjects) -> None:
    building = _add(objects, 'parent', 'Building')
    building.add_child(_add(objects, 'part', 'BuildingPart', _square(2, -1, 0, 2)))

    assert objects['tree'].distance_to(building) == 2
    assert objects.get_closest(objects['tree'], 'Building') is building


def test_template_instance_is_measured_in_place(objects: CityObjects) -> None:
    instance = GeometryInstance(_square(-1, -1, 0, 2), TransformationMatrix().translate([0, 4, 7]))
    tree = _add(objects, 'instance', 'SolitaryVegetationObject', instance)

    assert tree.get_center() == [0, 4, 7]
    assert objects['tree'].distance_to(tree) == 3


def test_solid_and_points_are_measured(objects: CityObjects) -> None:
    solid = Solid([_square(3, -1, 0, 2).primitive])
    cloud = MultiPoint([Point(-3, -3, 0), Point(3, 4, 0), Point(-3, 40, 0)])

    assert objects['tree'].distance_to(_add(objects, 'solid', 'Building', GeometryPrimitive(solid))) == 3
    # The points are not joined: a segment between the first and last ones would be at 3.
    assert objects['tree'].distance_to(_add(objects, 'cloud', 'Building', GeometryPrimitive(cloud))) == pytest.approx(18**0.5)


def test_get_by_type(objects: CityObjects) -> None:
    assert objects.get_by_type('Building') == [objects['large'], objects['small']]
    assert objects.get_by_type('Bridge') == []
