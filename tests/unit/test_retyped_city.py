import pytest

from pycityjson.guid import guid
from pycityjson.model import City, CityObject
from pycityjson.typed import TypedCity, TypedCityError, create_untyped_cityjson, is_typed
from pycityjson.typed.units import UNIT_OPTIONS

VALUES = {
    'Text': 'Main hall', 'Integer': '12', 'Number': '1.5', 'Length': 2.4, 'Distance': 30, 'Speed': 2, 'Volume': 40,
    'Time': 60, 'Cost per Area': 12.5, 'Area': 18.25, 'Angle': 45, 'Slope': 5, 'Currency': 1000, 'Mass Density': 2400,
    'URL': 'https://example.org/a', 'Boolean': 'Yes', 'Multiline Text': 'One\nTwo', 'Date': '2026-12-29',
}


def _typed_city(kinds: dict[str, object]) -> tuple[TypedCity, dict[str, str]]:
    """
    Create a typed city with two rooms that have one attribute of each type.

    :param kinds: dict[str, object], value by attribute type.
    :return: tuple[TypedCity, dict[str, str]], city and attribute types by ID.
    """
    typed = TypedCity()
    typed.add_object_type('BuildingRoom')
    types = {typed.add_type_attribute('BuildingRoom', f'My {kind}', attribute_type=kind): kind for kind in kinds}
    for _ in range(2):
        room = CityObject(typed.city.cityobjects, 'BuildingRoom')
        typed.add_cityobject(room, {key: kinds[kind] for key, kind in types.items()})
    return typed, types


def _regular_city(*attributes: dict[str, object]) -> City:
    """
    Create a regular city with one room for each dictionary.

    :param attributes: dict[str, object], attributes of a room.
    :return: City, regular city.
    """
    city = City()
    for values in attributes:
        city.cityobjects.add_cityobject(CityObject(city.cityobjects, 'BuildingRoom', values))
    return city


def test_untyped_city_gets_its_types_names_and_values_back() -> None:
    typed, types = _typed_city(VALUES)
    room = typed.objects('BuildingRoom')[0]
    reference = typed.add_type_attribute('BuildingRoom', 'Next', room.uuid(), 'Object Reference')
    note = typed.add_instance_attribute(room.uuid(), 'Height (max)', 3, 'Length')
    budget = typed.add_project_attribute('Budget', 500, 'Currency')

    restored = TypedCity.from_untyped(typed.to_untyped())

    metadata = restored.city.metadata
    assert metadata['+AttributeTypes'] == {**types, reference: 'Object Reference', note: 'Length', budget: 'Currency'}
    assert restored.attribute_definitions('BuildingRoom') == typed.attribute_definitions('BuildingRoom')
    assert restored.get(room.uuid()).attributes == room.attributes
    assert restored.instance_definitions(restored.get(room.uuid())) == {note: 'Height (max)'}
    assert restored.get_project_attribute(budget) == 500
    assert metadata['+UnitSettings'] == {}


@pytest.mark.parametrize(
    ('kind', 'system', 'unit'),
    [
        (kind, system, unit)
        for kind, systems in UNIT_OPTIONS.items() if kind not in ('Date', 'Distance')
        for system, units in systems.items() for unit in units if (kind, unit) != ('Length', 'm')
    ],
)
def test_every_unit_is_restored(kind: str, system: str, unit: str) -> None:
    typed, types = _typed_city({kind: 7.25})
    setting = {'system': system, 'unit': unit, 'decimalPlaces': 2, 'fullPrecision': True, 'currency': ''}
    typed.set_unit_setting(kind, setting)
    before = create_untyped_cityjson(typed.city)

    restored = TypedCity(typed.to_untyped())

    (attribute_id,) = types
    assert restored.city.metadata['+AttributeTypes'] == {attribute_id: kind}
    for room in restored.objects('BuildingRoom'):
        assert room.attributes[attribute_id] == pytest.approx(7.25, rel=1e-9)
    assert create_untyped_cityjson(restored.city)['CityObjects'] == before['CityObjects']


@pytest.mark.parametrize('currency', ['€', 'CAD', 'CA$'])
def test_currency_is_restored(currency: str) -> None:
    typed, types = _typed_city({'Cost per Area': 12, 'Currency': 30})
    setting = {'system': '', 'unit': '', 'decimalPlaces': 2, 'fullPrecision': False, 'currency': currency}
    typed.set_unit_setting('Currency', setting)
    restored = TypedCity(typed.to_untyped())
    assert restored.city.metadata['+AttributeTypes'] == types
    assert restored.city.metadata['+UnitSettings']['Currency']['currency'] == currency


@pytest.mark.parametrize(
    ('values', 'kind'),
    [
        (('', ''), 'Text'), (('5 mm', '5 m²'), 'Text'), (('5 mm', 'tall'), 'Text'), (('5 apples', '6 apples'), 'Text'),
        (('5 mm', ''), 'Length'), (('5 m', '6 m'), 'Distance'), (('007', '101'), 'Text'), (('1', '2.5'), 'Number'),
        ((1, 2), 'Integer'), ((True, False), 'Boolean'), (('2026-02-30', '2026-02-01'), 'Text'),
    ],
)
def test_type_must_fit_every_value(values: tuple[object, ...], kind: str) -> None:
    attribute_id = guid()
    typed = TypedCity.from_untyped(_regular_city(*({f'A ({attribute_id})': value} for value in values)))
    assert typed.city.metadata['+AttributeTypes'] == {attribute_id: kind}


def test_types_can_be_given() -> None:
    attribute_id = guid()
    city = _regular_city({f'Reach ({attribute_id})': '500 mm'}, {f'Reach ({attribute_id})': ''})
    typed = TypedCity.from_untyped(city, {attribute_id: 'Distance'})
    assert typed.city.metadata['+AttributeTypes'] == {attribute_id: 'Distance'}
    assert [room.attributes[attribute_id] for room in typed.objects('BuildingRoom')] == [0.5, '']
    assert typed.city.metadata['+UnitSettings']['Distance']['unit'] == 'mm'

    with pytest.raises(TypedCityError, match='require a number'):
        TypedCity.from_untyped(_regular_city({f'A ({attribute_id})': 'tall'}), {attribute_id: 'Length'})


def test_wrong_formats_are_refused_and_opened_as_text() -> None:
    attribute_id = guid()
    two_names = _regular_city({f'A ({attribute_id})': '1 mm'}, {f'B ({attribute_id})': '2 mm'})
    with pytest.raises(TypedCityError, match='several names'):
        TypedCity.from_untyped(two_names)
    assert not is_typed(two_names)
    assert set(TypedCity(two_names).attribute_definitions('BuildingRoom').values()) == {
        f'A ({attribute_id})', f'B ({attribute_id})',
    }
    with pytest.raises(TypedCityError, match='no attribute named'):
        TypedCity.from_untyped(_regular_city({'Height (max)': 3}))
    with pytest.raises(TypedCityError, match='already typed'):
        TypedCity.from_untyped(TypedCity().city)


def test_other_attributes_are_kept_beside_the_restored_ones() -> None:
    attribute_id = guid()
    city = _regular_city({f'A ({attribute_id})': '1 mm', 'height': 3})
    city.metadata = {'title': 'Block'}
    typed = TypedCity(city)
    assert sorted(typed.attribute_definitions('BuildingRoom').values()) == ['A', 'height']
    assert typed.city.metadata['title'] == 'Block'
