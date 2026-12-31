import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from pycityjson.model import City
from pycityjson.typed import TypedCity, TypedCityError, is_typed, typed_attributes, typing_data

EXTENSION = Path(__file__).parents[2] / 'extensions' / 'typing.ext.json'
UNITS = {'Length': {'system': 'metric', 'unit': 'cm', 'decimalPlaces': 0, 'fullPrecision': False, 'currency': ''}}
OLD_FILE: dict[str, Any] = {
    'type': 'CityJSON',
    'version': '2.0',
    'transform': {'scale': [0.001, 0.001, 0.001], 'translate': [0, 0, 0]},
    'metadata': {
        'title': 'Block',
        '+ObjectTypes': ['Building'],
        '+ProjectAttributes': {'budget': 'Budget', 'title': 'Title'},
        '+ProjectAttributesOrder': ['title', 'budget'],
        '+BuildingAttributes': {'height': 'Height'},
        '+BuildingAttributesOrder': ['', 'height'],
        '+AttributeTypes': {'budget': 'Currency', 'height': 'Length'},
        '+UnitSettings': UNITS,
        'budget': 1000,
    },
    'CityObjects': {'b1': {'type': 'Building', 'attributes': {'height': 3.5}}},
    'vertices': [],
}


def test_typing_is_a_declared_root_member() -> None:
    typed = TypedCity()
    typed.add_object_type('Building')
    saved = typed.to_cityjson()
    schema = json.loads(EXTENSION.read_text())
    (key,) = schema['extraRootProperties']
    assert saved['extensions'] == {schema['name']: {'url': schema['url'], 'version': schema['version']}}
    assert set(saved[key]) == set(schema['extraRootProperties'][key]['required'])
    assert saved['metadata'] == {}


def test_older_file_moves_its_typing_out_of_the_metadata() -> None:
    typed = TypedCity.from_cityjson(deepcopy(OLD_FILE))
    assert typed.city.metadata == {'title': 'Block'}
    assert typed.typing == {
        'objectTypes': ['Building'],
        'attributes': {'Project': {'budget': 'Budget', 'title': 'Title'}, 'Building': {'height': 'Height'}},
        'attributeOrders': {'Project': ['title', 'budget'], 'Building': ['', 'height']},
        'attributeTypes': {'budget': 'Currency', 'height': 'Length'},
        'unitSettings': UNITS,
        'projectValues': {'budget': 1000, 'title': 'Block'},
    }
    assert typed.get_dimension('b1', 'height') == 350
    saved = typed.to_cityjson()
    assert TypedCity.from_cityjson(deepcopy(saved)).to_cityjson() == saved


@pytest.mark.parametrize('key', ['+ProjectAttributesOrder', '+ObjectTypes', '+Reserved'])
def test_older_project_attribute_cannot_use_a_metadata_key(key: str) -> None:
    class _CustomCity(TypedCity):
        reserved_metadata_keys = ('+Reserved',)

    data = deepcopy(OLD_FILE)
    data['metadata']['+ProjectAttributes'] = {key: 'Name'}
    with pytest.raises(TypedCityError, match='conflicts with attribute metadata'):
        _CustomCity.from_cityjson(data)


@pytest.mark.parametrize(
    ('typing', 'message'),
    [
        ([], 'Invalid typing data'),
        ({'attributes': []}, 'Invalid typing data for attributes'),
        ({'attributes': {'Building': []}}, 'Invalid attribute schema for Building'),
        ({'objectTypes': ['Tower']}, 'Invalid object type metadata'),
        ({'objectTypes': [], 'attributes': {'Building': {}}}, 'Undeclared object type Building'),
    ],
)
def test_invalid_typing_is_refused(typing: object, message: str) -> None:
    city = City()
    city.extra_root_properties['+typing'] = typing
    with pytest.raises(TypedCityError, match=message):
        TypedCity(city)


def test_typing_is_read_from_any_city() -> None:
    assert typing_data(City()) == typed_attributes(City(), 'Building') == {}
    typed = TypedCity.from_cityjson(deepcopy(OLD_FILE))
    assert is_typed(typed.city)
    assert typing_data(typed.city) is typed.typing
    assert typed_attributes(typed.city, 'Building') == {'height': 'Height'}
    assert typed.to_untyped().extensions == {}
