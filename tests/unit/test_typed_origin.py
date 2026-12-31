import pytest

from pycityjson.io import CityParser, CitySerializer
from pycityjson.model import (
    City,
    CityObject,
    GeometryInstance,
    GeometryPrimitive,
    MultiPoint,
    Point,
    TransformationMatrix,
)
from pycityjson.modeling import cuboid
from pycityjson.obj.obj import WavefrontObject
from pycityjson.typed import TypedCity, TypedCityError, create_untyped_cityjson


def _setting(unit: str, system: str = 'metric') -> dict:
    return {'system': system, 'unit': unit, 'decimalPlaces': 0, 'fullPrecision': False, 'currency': ''}


def _box(corner: list[float], size: list[float], lod: str = '1') -> GeometryPrimitive:
    """
    Create a box from its minimum corner.

    :param corner: list[float], minimum corner.
    :param size: list[float], dimensions.
    :param lod: string, level of detail.
    :return: GeometryPrimitive, solid.
    """
    box = cuboid(*size)
    center = [corner[0] + size[0] / 2, corner[1] + size[1] / 2, corner[2]]
    box.transform(TransformationMatrix().translate(center), [0, 0, 0])
    box.set_lod(lod)
    return box


def _city_with_box(unit: str = 'm') -> tuple[TypedCity, CityObject]:
    """
    Convert a regular city that has one box.

    :param unit: string, Length unit of the project.
    :return: tuple[TypedCity, CityObject], typed city and its building.
    """
    city = City()
    building = CityObject(city.cityobjects, 'Building')
    building.add_geometry(_box([10, 20, 5], [4, 6, 3]))
    city.cityobjects.add_cityobject(building)
    typed = TypedCity(city)
    typed.set_unit_setting('Length', _setting(unit))
    return typed, building


def test_conversion_puts_the_origin_at_the_corner_of_the_bounding_cube() -> None:
    typed, building = _city_with_box()
    assert [geometry.get_lod() for geometry in building.geometries] == ['1', 'origin']
    assert building.get_origin() == typed.get_origin(building.uuid()) == [10, 20, 5]
    assert building.set_geographical_extent() == [10, 20, 5, 14, 26, 8]


def test_every_object_has_an_origin() -> None:
    typed, building = _city_with_box()
    typed.add_object_type('BuildingPart')
    part = typed.add_cityobject(CityObject(typed.city.cityobjects, 'BuildingPart'))
    assert part.get_origin() == [0, 0, 0]
    assert typed.get_vertices(part.uuid()) == []

    city = City()
    parent = CityObject(city.cityobjects, 'Building')
    child = CityObject(city.cityobjects, 'BuildingPart')
    child.add_geometry(_box([1, 2, 3], [1, 1, 1]))
    parent.add_child(child)
    for cityobject in (parent, child):
        city.cityobjects.add_cityobject(cityobject)
    TypedCity(city)
    assert parent.get_origin() == child.get_origin() == [1, 2, 3]


def test_origin_is_kept_in_the_file_and_left_out_of_the_regular_city() -> None:
    typed, building = _city_with_box()
    typed.set_origin(building.uuid(), [0, 0, 0], move_geometries=False)
    document = typed.to_cityjson()
    reopened = TypedCity.from_cityjson(document)
    assert reopened.get_origin(building.uuid()) == [0, 0, 0]
    assert len(reopened.get(building.uuid()).geometries) == 2

    raw = create_untyped_cityjson(reopened.city)
    assert [item['lod'] for item in raw['CityObjects'][building.uuid()]['geometry']] == ['1']
    assert TypedCity(CityParser(raw).parse()).get(building.uuid()).get_origin() == [10, 20, 5]
    assert [group.name for group in WavefrontObject.from_city_object(building).groups] == ['lod_1']


def test_transforms_use_the_origin() -> None:
    typed, building = _city_with_box()
    building.transform(TransformationMatrix().scale([2, 2, 2]))
    assert building.get_origin() == pytest.approx([10, 20, 5])
    assert building.set_geographical_extent() == pytest.approx([10, 20, 5, 18, 32, 11])

    building.transform(TransformationMatrix().rotate_z(90))
    assert building.set_geographical_extent() == pytest.approx([10, 12, 5, 22, 20, 11])
    building.transform(TransformationMatrix().translate([1, 2, 3]))
    assert typed.get_origin(building.uuid()) == pytest.approx([11, 22, 8])


@pytest.mark.parametrize('matrix', [
    TransformationMatrix().rotate_z(90), TransformationMatrix().scale([2, 3, 4]),
    TransformationMatrix().translate([1, 2, 3]).rotate_z(30),
])
def test_template_instances_turn_around_the_origin(matrix: TransformationMatrix) -> None:
    city = City()
    objects = [CityObject(city.cityobjects, 'Building') for _ in range(2)]
    placement = TransformationMatrix().translate([10, 20, 5])
    instance = GeometryInstance(cuboid(), placement)
    objects[0].add_geometry(instance)
    objects[1].add_geometry(instance.to_geometry_primitive())
    for cityobject in objects:
        cityobject.set_origin([1, 2, 3])
        cityobject.transform(matrix)
    first, second = (cityobject.get_vertices(flatten=True) for cityobject in objects)
    assert first == [pytest.approx(vertex) for vertex in second]


def test_set_origin_moves_the_geometries_or_leaves_them() -> None:
    typed, building = _city_with_box()
    relative = typed.get_vertices(building.uuid())
    typed.set_origin(building.uuid(), [0, 0, 0])
    assert typed.get_vertices(building.uuid()) == relative
    assert building.set_geographical_extent() == [0, 0, 0, 4, 6, 3]

    typed.set_origin(building.uuid(), [1, 1, 1], move_geometries=False)
    assert building.set_geographical_extent() == [0, 0, 0, 4, 6, 3]
    assert min(typed.get_vertices(building.uuid())) == [-1, -1, -1]


def test_vertices_are_read_in_absolute_or_relative_mode() -> None:
    typed, building = _city_with_box()
    relative = typed.get_vertices(building.uuid())
    absolute = typed.get_vertices(building.uuid(), mode='absolute')
    assert len(relative) == 8
    assert (min(relative), max(relative)) == ([0, 0, 0], [4, 6, 3])
    assert (min(absolute), max(absolute)) == ([10, 20, 5], [14, 26, 8])
    with pytest.raises(TypedCityError, match='mode'):
        typed.get_vertices(building.uuid(), mode='local')


@pytest.mark.parametrize(('mode', 'vertex'), [('relative', [5, 7, 4]), ('absolute', [15, 27, 9])])
def test_moving_a_vertex_keeps_the_faces_connected(mode: str, vertex: list[float]) -> None:
    typed, building = _city_with_box()
    index = typed.get_vertices(building.uuid()).index([4, 6, 3])
    typed.set_vertex(building.uuid(), index, vertex, '1', mode)

    assert len(typed.get_vertices(building.uuid())) == 8
    assert typed.get_vertices(building.uuid(), mode='absolute')[index] == [15, 27, 9]
    assert building.get_vertices(flatten=True).count([15, 27, 9]) == 3
    assert typed.get_origin(building.uuid()) == [10, 20, 5]
    assert building.geo_extent == [10, 20, 5, 15, 27, 9]


def test_vertices_are_replaced_together() -> None:
    typed, building = _city_with_box()
    vertices = [[x * 2, y, z] for x, y, z in typed.get_vertices(building.uuid())]
    typed.set_vertices(building.uuid(), vertices)
    assert typed.get_vertices(building.uuid()) == vertices
    assert building.geo_extent == [10, 20, 5, 18, 26, 8]


def test_invalid_vertices_are_refused_without_a_change() -> None:
    typed, building = _city_with_box()
    uuid, before = building.uuid(), typed.get_vertices(building.uuid())
    for change in (
        lambda: typed.set_vertices(uuid, before[1:]), lambda: typed.set_vertex(uuid, 8, [0, 0, 0]),
        lambda: typed.set_vertex(uuid, -1, [0, 0, 0]), lambda: typed.set_vertex(uuid, 0, [0, 0]),
        lambda: typed.set_vertex(uuid, 0, [0, 0, float('nan')]), lambda: typed.set_vertex(uuid, 0, [0, 0, '1']),
        lambda: typed.get_vertices(uuid, '3'),
    ):
        with pytest.raises(TypedCityError):
            change()
    assert typed.get_vertices(uuid) == before


def test_editing_an_instance_does_not_change_the_template() -> None:
    city = City()
    building = CityObject(city.cityobjects, 'Building')
    template = cuboid()
    building.add_geometry(GeometryInstance(template, TransformationMatrix().translate([10, 20, 5])))
    city.cityobjects.add_cityobject(building)
    typed = TypedCity(city)
    before = template.get_vertices(flatten=True)
    typed.set_vertex(building.uuid(), 0, [9, 9, 9], mode='absolute')
    assert template.get_vertices(flatten=True) == before
    assert building.geometries[0].is_geometry_primitive()


def test_vertices_use_the_project_unit_and_are_saved_in_meters() -> None:
    typed, building = _city_with_box('mm')
    uuid = building.uuid()
    assert typed.get_origin(uuid) == [10000, 20000, 5000]
    assert max(typed.get_vertices(uuid)) == [4000, 6000, 3000]
    typed.set_vertex(uuid, typed.get_vertices(uuid).index([4000, 6000, 3000]), [4500, 6000, 3000])
    assert max(building.get_vertices(flatten=True)) == [14.5, 26, 8]

    before = typed.to_cityjson()['vertices']
    typed.set_unit_setting('Length', _setting('ft', 'imperial'))
    assert typed.to_cityjson()['vertices'] == before
    assert max(typed.get_vertices(uuid))[0] == pytest.approx(4.5 / 0.3048)


@pytest.mark.parametrize(('mode', 'corner'), [('relative', [11, 20, 5]), ('absolute', [1, 0, 0])])
def test_added_geometry_is_placed_from_the_origin(mode: str, corner: list[float]) -> None:
    typed, building = _city_with_box('mm')
    box = _box([1000, 0, 0], [2000, 2000, 2000], '2')
    typed.add_geometry(building.uuid(), box, mode)
    assert min(building.get_geometry(lod='2').get_vertices(flatten=True)) == pytest.approx(corner)
    assert min(box.get_vertices(flatten=True)) == [1000, 0, 0]
    assert typed.get_origin(building.uuid()) == [10000, 20000, 5000]


def test_the_origin_is_not_added_as_a_geometry() -> None:
    typed, building = _city_with_box()
    with pytest.raises(TypedCityError, match='set_origin'):
        typed.add_geometry(building.uuid(), GeometryPrimitive(MultiPoint([Point(0, 0, 0)]), 'origin'))


def test_small_dimensions_are_saved_with_more_decimals() -> None:
    typed, building = _city_with_box()
    before = building.get_vertices(flatten=True)
    typed.set_unit_setting('Length', _setting('in', 'imperial'))
    typed.set_origin(building.uuid(), [1 / 16, 0, 0], move_geometries=False)
    document = typed.to_cityjson()
    assert document['transform']['scale'] == [0.000001] * 3

    reopened = TypedCity.from_cityjson(document)
    assert reopened.get_origin(building.uuid()) == pytest.approx([0.0625, 0, 0], abs=0.00005)
    vertices = reopened.get(building.uuid()).get_vertices(flatten=True)
    assert vertices == [pytest.approx(vertex) for vertex in before]


def test_dimensions_use_the_project_unit_and_are_saved_in_base_units() -> None:
    typed, building = _city_with_box('mm')
    uuid = building.uuid()
    height = typed.add_type_attribute('Building', 'Height', attribute_type='Length')
    glazing = typed.add_instance_attribute(uuid, 'Glazing', 6, 'Area')
    site = typed.add_project_attribute('Site length', 12, 'Distance')
    assert typed.get_dimension(uuid, height) == ''

    typed.set_dimension(uuid, height, 2400)
    assert (building.attributes[height], typed.get_dimension(uuid, height)) == (2.4, 2400)
    typed.set_unit_setting('Length', _setting('ft', 'imperial'))
    assert building.attributes[height] == 2.4
    assert typed.get_dimension(uuid, height) == pytest.approx(2.4 / 0.3048)

    typed.set_unit_setting('Area', _setting('cm²'))
    assert typed.get_dimension(uuid, glazing) == 60000
    typed.set_unit_setting('Distance', _setting('km'))
    typed.set_dimension(None, site, '1.5')
    assert (typed.typing['projectValues'][site], typed.get_dimension(None, site)) == (1500, 1.5)


def test_values_without_a_unit_are_not_converted() -> None:
    typed, building = _city_with_box('mm')
    uuid = building.uuid()
    name = typed.add_type_attribute('Building', 'Use', 'School')
    day = typed.add_type_attribute('Building', 'Built', attribute_type='Date')
    typed.set_dimension(uuid, day, '2026-12-29')
    assert (typed.get_dimension(uuid, name), typed.get_dimension(uuid, day)) == ('School', '2026-12-29')
    assert (typed.unit('Length'), typed.unit('Text')) == ('mm', '')
    height = typed.add_type_attribute('Building', 'Height', attribute_type='Length')
    with pytest.raises(TypedCityError, match='require a number'):
        typed.set_dimension(uuid, height, 'tall')
    with pytest.raises(TypedCityError):
        typed.get_dimension(uuid, 'missing')


def test_duplicate_vertices_of_a_file_keep_their_index() -> None:
    document = {
        'type': 'CityJSON', 'version': '2.0', 'transform': {'scale': [1, 1, 1], 'translate': [0, 0, 0]},
        'CityObjects': {'a': {'type': 'Building', 'geometry': [
            {'type': 'MultiPoint', 'lod': '1', 'boundaries': [1, 2]},
        ]}},
        'vertices': [[0, 0, 0], [0, 0, 0], [5, 5, 5]],
    }
    city = CityParser(document).parse()
    assert city.cityobjects[0].get_vertices(flatten=True) == [[0, 0, 0], [5, 5, 5]]
    assert CitySerializer(city).serialize()['vertices'] == [[0, 0, 0], [5, 5, 5]]
