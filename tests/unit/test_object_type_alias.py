import json
from pathlib import Path

import pytest

import pycityjson.io as cjio
from pycityjson.api.service import CityService
from pycityjson.io import CitySerializer
from pycityjson.model import City, CityObject
from pycityjson.typed import TypedCity, TypedCityError

EXTENSION = Path(__file__).parents[2] / 'extensions' / 'object-type-alias.ext.json'


def _city() -> City:
    """
    Create a regular city with a building and a room.

    :return: City, city without aliases.
    """
    city = City()
    for uuid, kind in (('building', 'Building'), ('room', 'BuildingRoom')):
        city.cityobjects.add_cityobject(CityObject(city.cityobjects, kind, uuid=uuid))
    return city


def test_objects_are_selected_by_type_or_alias() -> None:
    city = _city()
    city.set_object_type_alias('BuildingRoom', ' Room ')
    assert city.object_type_aliases() == {'BuildingRoom': 'Room'}
    assert city.get_object_type('Room') == city.get_object_type('BuildingRoom') == 'BuildingRoom'
    assert [obj.uuid() for obj in city.get_by_type('Room')] == ['room']
    assert city.get_by_type('BuildingRoom') == city.get_by_type('Room')
    assert city.get_by_type('Unknown') == []


def test_aliases_are_saved_as_a_declared_extension(tmp_path: Path) -> None:
    path = tmp_path / 'alias.city.json'
    city = _city()
    city.set_object_type_alias('Building', 'Block')
    cjio.write_as_cityjson(city, path)
    saved = json.loads(path.read_text())
    schema = json.loads(EXTENSION.read_text())
    assert saved['+ObjectTypeAlias'] == {'Building': 'Block'}
    assert saved['extensions'] == {schema['name']: {'url': schema['url'], 'version': schema['version']}}
    assert list(schema['extraRootProperties']) == ['+ObjectTypeAlias']

    restored = cjio.read_cityjson(path)
    assert [obj.uuid() for obj in restored.get_by_type('Block')] == ['building']
    restored.set_object_type_alias('Building', '')
    assert '+ObjectTypeAlias' not in CitySerializer(restored).serialize()
    assert restored.extensions == {}


@pytest.mark.parametrize(
    ('kind', 'alias', 'message'),
    [
        ('BuildingRoom', 'Building', 'name of another object type'),
        ('BuildingRoom', 'road', 'name of another object type'),
        ('BuildingRoom', 'Project', 'name of another object type'),
        ('BuildingRoom', '+Pod', 'name of another object type'),
        ('BuildingRoom', 'Block', 'already used by Building'),
        ('BuildingRoom', ' block ', 'already used by Building'),
        ('BuildingRoom', '  ', 'Invalid object type alias'),
        ('BuildingRoom', 1, 'Invalid object type alias'),
        ('NotAType', 'Room', 'Invalid object type'),
        ('NotAType', '', 'Invalid object type'),
    ],
)
def test_ambiguous_aliases_are_refused(kind: str, alias: object, message: str) -> None:
    city = _city()
    city.cityobjects.add_cityobject(CityObject(city.cityobjects, '+Pod', uuid='pod'))
    city.set_object_type_alias('Building', 'Block')
    with pytest.raises(ValueError, match=message):
        city.set_object_type_alias(kind, alias)
    assert city.object_type_aliases() == {'Building': 'Block'}


def test_an_alias_can_be_replaced_and_reused() -> None:
    city = _city()
    city.set_object_type_alias('Building', 'Block')
    city.set_object_type_alias('Building', 'block')
    city.set_object_type_alias('Building', 'Building')
    city.set_object_type_alias('BuildingRoom', 'Block')
    assert city.object_type_aliases() == {'Building': 'Building', 'BuildingRoom': 'Block'}


def test_typed_city_uses_aliases_of_enabled_types() -> None:
    typed = TypedCity(_city())
    typed.set_object_type_alias('BuildingRoom', 'Room')
    assert [obj.uuid() for obj in typed.objects('Room')] == ['room']
    with pytest.raises(TypedCityError, match='Invalid object type'):
        typed.set_object_type_alias('Road', 'Street')
    with pytest.raises(TypedCityError, match='already used'):
        typed.set_object_type_alias('Building', 'Room')
    typed.remove_cityobject('room')
    typed.remove_object_type('BuildingRoom')
    assert typed.city.object_type_aliases() == {}
    assert typed.to_untyped().extensions == {}


@pytest.mark.parametrize('aliases', [[], {'NotAType': 'Room'}, {'Building': ''}, {'Building': 'A', 'Road': 'a'}])
def test_typed_city_refuses_a_file_with_invalid_aliases(aliases: object) -> None:
    data = {**TypedCity().to_cityjson(), '+ObjectTypeAlias': aliases}
    with pytest.raises(TypedCityError, match='object type|already used'):
        TypedCity.from_cityjson(data)


def test_http_api_filters_objects_by_alias() -> None:
    city = _city()
    city.set_object_type_alias('BuildingRoom', 'Room')
    service = CityService()
    city_id = service.load(CitySerializer(city).serialize())
    assert [item['id'] for item in service.list_objects(city_id, type='Room')] == ['room']
