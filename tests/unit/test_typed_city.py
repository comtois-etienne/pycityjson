import json

import pytest

import pycityjson.io as cjio
from pycityjson.model import City, CityObject, GeometryPrimitive, MultiPoint, Point
from pycityjson.typed import TypedCity, TypedCityError, create_untyped_cityjson, is_typed
from pycityjson.typed.units import ATTRIBUTE_TYPES

MILLIMETERS = {'system': 'metric', 'unit': 'mm', 'decimalPlaces': 0, 'fullPrecision': False, 'currency': ''}


def _typed_city() -> tuple[TypedCity, CityObject, str]:
    """
    Create a typed city with one building that has a height.

    :return: tuple[TypedCity, CityObject, str], city, building and ID of the height attribute.
    """
    typed = TypedCity()
    typed.add_object_type('Building')
    height = typed.add_type_attribute('Building', 'Height', attribute_type='Length')
    building = CityObject(typed.city.cityobjects, 'Building')
    building.add_geometry(GeometryPrimitive(MultiPoint([Point(1, 2, 3)]), '1'))
    return typed, typed.add_cityobject(building, {height: 3.5}), height


def test_is_typed_separates_typed_and_regular_cities() -> None:
    assert not is_typed(City())
    assert is_typed(TypedCity().city)


def test_type_attributes_apply_to_every_object_of_the_type() -> None:
    typed, building, height = _typed_city()
    second = typed.add_cityobject(CityObject(typed.city.cityobjects, 'Building'))
    assert (building.attributes[height], second.attributes[height]) == (3.5, '')

    use = typed.add_type_attribute('Building', 'Use', 'School')
    assert [obj.attributes[use] for obj in typed.objects('Building')] == ['School', 'School']
    assert typed.attribute_order('Building') == [height, '', use]
    assert typed.name_attribute('Building') == height

    typed.rename_attribute('Building', use, 'Usage')
    typed.set_attribute_order('Building', [use, height])
    assert typed.attribute_definitions('Building') == {height: 'Height', use: 'Usage'}
    typed.remove_type_attribute('Building', use)
    assert use not in building.attributes
    assert use not in typed.typing['attributeTypes']


def test_instance_attributes_belong_to_one_object() -> None:
    typed, building, _ = _typed_city()
    area = typed.add_instance_attribute(building.uuid(), 'Roof', 12, 'Area')
    note = typed.add_instance_attribute(building.uuid(), 'Note', 'New')

    assert typed.instance_definitions(building) == {area: 'Roof', note: 'Note'}
    assert typed.typing['attributeTypes'][area] == 'Area'
    typed.set_attribute(building.uuid(), area, 15)
    assert building.attributes[area] == 15

    typed.remove_cityobject(building.uuid())
    assert area not in typed.typing['attributeTypes']


def test_project_attributes_are_stored_outside_the_metadata() -> None:
    typed = TypedCity()
    budget = typed.add_project_attribute('Budget', 1000, 'Currency')
    typed.set_project_attribute(budget, 2000)
    assert typed.typing['projectValues'][budget] == typed.get_project_attribute(budget) == 2000
    assert typed.typing['attributes']['Project'] == {budget: 'Budget'}
    typed.remove_project_attribute(budget)
    assert typed.typing['projectValues'] == {}
    assert typed.city.metadata == {}


@pytest.mark.parametrize(
    ('kind', 'value'),
    [
        ('Integer', 1.5), ('Length', 'tall'), ('Area', float('inf')), ('Date', '2026-02-30'),
        ('Image', 'not base64!'), ('Object Reference', 'missing'),
    ],
)
def test_values_must_match_the_attribute_type(kind: str, value: object) -> None:
    typed, building, _ = _typed_city()
    attribute_id = typed.add_type_attribute('Building', 'Value', attribute_type=kind)
    with pytest.raises(TypedCityError):
        typed.set_attribute(building.uuid(), attribute_id, value)
    assert building.attributes[attribute_id] == ''


def test_invalid_types_and_units_are_refused() -> None:
    typed = TypedCity()
    with pytest.raises(TypedCityError, match='Invalid CityObject type'):
        typed.add_object_type('House')
    with pytest.raises(TypedCityError, match='Invalid attribute type'):
        typed.add_project_attribute('Mood', attribute_type='Mood')
    with pytest.raises(TypedCityError, match='Invalid measurement unit'):
        typed.set_unit_setting('Length', {**MILLIMETERS, 'unit': 'kg'})
    with pytest.raises(TypedCityError, match='Unsupported object type'):
        typed.add_cityobject(CityObject(typed.city.cityobjects, 'Road'))


def test_typed_city_round_trips_through_a_file(tmp_path) -> None:
    typed, building, height = _typed_city()
    typed.add_instance_attribute(building.uuid(), 'Roof', 12, 'Area')
    typed.set_unit_setting('Length', MILLIMETERS)
    path = tmp_path / 'typed.city.json'
    cjio.write_as_cityjson(typed.city, path)

    city = cjio.read_cityjson(path)
    assert is_typed(city)
    loaded = TypedCity(city)
    assert loaded.to_cityjson() == json.loads(path.read_text())
    assert loaded.get(building.uuid()).attributes == building.attributes
    assert loaded.attribute_definitions('Building') == {height: 'Height'}


def test_regular_city_becomes_typed_with_text_attributes() -> None:
    city = City()
    city.metadata = {'title': 'Block'}
    building = CityObject(city.cityobjects, 'Building', {'height': 3})
    city.cityobjects.add_cityobject(building)

    typed = TypedCity(city)
    (height,) = typed.attribute_definitions('Building')
    assert typed.attribute_definitions('Building') == {height: 'height'}
    assert building.attributes == {height: 3}
    assert typed.city.metadata['title'] == 'Block'
    added = typed.add_cityobject(CityObject(city.cityobjects, 'Building', {'height': 4}))
    assert added.attributes == {height: 4}


def test_untyped_city_has_named_values_with_units() -> None:
    typed, building, height = _typed_city()
    roof = typed.add_instance_attribute(building.uuid(), 'Roof', 12, 'Area')
    photo = typed.add_type_attribute('Building', 'Photo', attribute_type='Image')
    budget = typed.add_project_attribute('Budget', 1000, 'Currency')
    before = json.dumps(typed.to_cityjson(), sort_keys=True)

    untyped = typed.to_untyped()

    assert not is_typed(untyped)
    assert untyped.cityobjects[building.uuid()].attributes == {f'Height ({height})': '3500 mm', f'Roof ({roof})': '12 m²'}
    assert untyped.metadata == {f'Budget ({budget})': '1000 $'}
    assert untyped.cityobjects[building.uuid()].get_vertices(flatten=True) == [[1, 2, 3]]
    assert photo in building.attributes
    assert json.dumps(typed.to_cityjson(), sort_keys=True) == before


def test_untyped_conversion_uses_the_unit_settings() -> None:
    typed, building, height = _typed_city()
    typed.set_unit_setting('Length', {**MILLIMETERS, 'unit': 'cm'})
    data = create_untyped_cityjson(typed.city)
    assert data['CityObjects'][building.uuid()]['attributes'][f'Height ({height})'] == '350 cm'


def test_untyped_conversion_accepts_computed_values_and_skips_geometries() -> None:
    typed, building, height = _typed_city()
    computed = {building.uuid(): {height: ('8', 'Area')}}
    data = create_untyped_cityjson(typed.city, computed, lambda geometry: geometry.lod == '1')
    assert data['CityObjects'][building.uuid()] == {'type': 'Building', 'attributes': {f'Height ({height})': '8 m²'}}


def test_a_subclass_can_add_attribute_types() -> None:
    class _CustomCity(TypedCity):
        attribute_types = (*ATTRIBUTE_TYPES, 'Mood')

    typed = _CustomCity()
    mood = typed.add_project_attribute('Mood', 'Calm', 'Mood')
    assert _CustomCity.from_cityjson(typed.to_cityjson()).get_project_attribute(mood) == 'Calm'
    with pytest.raises(TypedCityError, match='Invalid attribute type metadata'):
        TypedCity.from_cityjson(typed.to_cityjson())
