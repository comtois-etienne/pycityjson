import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from pycityjson import write_as_unversioned_cityjson
from pycityjson.io import CityParser, CitySerializer, merge_cityjson_directory
from pycityjson.model import City
from pycityjson.typed import TypedCity
from pycityjson.versioning import Author, Change, VersionedCity, VersioningError, create_unversioned_cityjson

EXTENSION = Path(__file__).parents[2] / 'extensions' / 'versioning.ext.json'
IMAGE = 'A' * 1000
DOCUMENT: dict[str, Any] = {
    'type': 'CityJSON',
    'version': '2.0',
    'transform': {'scale': [0.001, 0.001, 0.001], 'translate': [100, 200.5, 0]},
    'metadata': {'title': 'School'},
    'extensions': {'Noise': {'url': 'https://example.com/noise.ext.json', 'version': '1.0'}},
    '+noise': {'source': 'survey', 'zoom': 1},
    '+list': [1, 2],
    'CityObjects': {
        'b': {'type': 'Building', 'children': ['r1']},
        'r1': {
            'type': 'BuildingRoom', 'parents': ['b'], 'attributes': {'height': 2.5, 'photo': IMAGE},
            'geometry': [{'type': 'MultiSurface', 'lod': '1', 'boundaries': [[[0, 1, 2]]]}],
        },
        'r2': {
            'type': '+Shed', 'attributes': {'height': 3.0},
            'geometry': [{'type': 'MultiSurface', 'lod': '1', 'boundaries': [[[1, 3, 2]]]}],
        },
    },
    'vertices': [[0, 0, 0], [1500, 0, 0], [0, 1500, 0], [1500, 1500, 0]],
}


def _city() -> City:
    return CityParser(deepcopy(DOCUMENT)).parse()


def _saved(city: City) -> dict[str, Any]:
    return deepcopy(create_unversioned_cityjson(city))


def _versioned() -> tuple[VersionedCity, str]:
    versioned = VersionedCity(_city())
    first = versioned.save_version('First')
    assert first is not None
    return versioned, first


def test_city_without_versions_is_not_modified() -> None:
    city = _city()
    versioned = VersionedCity(city)
    assert versioned.has_changes()
    assert (versioned.log(), versioned.next_versions(), versioned.current_version) == ([], [], None)
    versioned.remove_unused_versions()
    assert CitySerializer(city).serialize() == DOCUMENT


def test_versions_are_stored_in_a_declared_extension() -> None:
    versioned, first = _versioned()
    saved = CitySerializer(versioned.city).serialize()
    schema = json.loads(EXTENSION.read_text())
    (key,) = schema['extraRootProperties']
    assert saved['extensions'][schema['name']] == {'url': schema['url'], 'version': schema['version']}
    assert set(saved[key]) == set(schema['extraRootProperties'][key]['required'])
    assert saved[key]['branches'] == {'main': first}
    assert 'parents' not in saved[key]['versions'][first]
    assert 'author' not in saved[key]['versions'][first]


def test_only_changes_are_saved_with_the_author() -> None:
    versioned, first = _versioned()
    assert versioned.save_version('Nothing') is None
    versioned.city['r1'].attributes['height'] = 4
    author = Author('Etienne', organization='Firm')
    date = datetime(2026, 12, 31, 7, tzinfo=timezone(timedelta(hours=7)))
    second = versioned.save_version('Raise', author, date)
    stored = versioned.city.extra_root_properties['+versioning']['versions'][second]
    assert list(stored['objects']) == ['r1']
    assert 'members' not in stored
    assert stored['author'] == {'contactName': 'Etienne', 'role': 'author', 'organization': 'Firm'}
    latest, oldest = versioned.log()
    assert (latest.author, latest.date, latest.message, latest.parents) == (author, '2026-12-31T00:00:00Z', 'Raise', (first,))
    assert (oldest.id, oldest.author) == (first, None)
    assert [version.id for version in versioned.object_history('r2')] == [first]


def test_author_needs_a_name() -> None:
    with pytest.raises(VersioningError):
        Author(' ')


def test_long_texts_are_stored_once() -> None:
    versioned, _ = _versioned()
    versioned.city['r1'].attributes['height'] = 4
    versioned.save_version()
    assert json.dumps(versioned.city.extra_root_properties['+versioning']).count(IMAGE) == 1


def test_open_version_gives_a_separate_equal_city() -> None:
    versioned, first = _versioned()
    before = _saved(versioned.city)
    versioned.city.cityobjects.remove_cityobject('r2')
    versioned.city['r1'].attributes.pop('photo')
    versioned.city.metadata.clear()
    versioned.city.extra_root_properties['+noise'] = 'none'
    versioned.city.extra_root_properties.pop('+list')
    second = versioned.save_version()
    after = _saved(versioned.city)
    assert CitySerializer(versioned.open_version(first)).serialize() == before
    assert CitySerializer(versioned.open_version(second)).serialize() == after
    assert _saved(versioned.city) == after


@pytest.mark.parametrize('scale', [0.001, 0.01])
def test_change_of_scale_does_not_change_the_objects(scale: float) -> None:
    versioned, _ = _versioned()
    versioned.city.scale = [scale] * 3
    versioned.city.origin = [0, 0, 0]
    version = versioned.save_version()
    assert 'objects' not in versioned.city.extra_root_properties['+versioning']['versions'][version]


def test_diff_names_the_changes() -> None:
    versioned, first = _versioned()
    versioned.city['r1'].attributes['height'] = 4
    versioned.city.metadata['title'] = 'College'
    versioned.city.extra_root_properties['+list'] = [3]
    versioned.city.cityobjects.remove_cityobject('r2')
    unsaved = versioned.diff(first)
    second = versioned.save_version()
    difference = versioned.diff(first, second)
    assert difference == unsaved
    assert (difference.added, difference.removed) == ([], ['r2'])
    assert difference.changed == {'r1': {'attributes/height': Change(2.5, 4)}}
    assert difference.members == {'metadata/title': Change('School', 'College'), '+list': Change([1, 2], [3])}
    assert versioned.diff(second, first).added == ['r2']


def test_diff_names_a_geometry_change() -> None:
    versioned, first = _versioned()
    versioned.city['r1'].geometries = []
    change = versioned.diff(first).changed['r1']['geometry']
    assert change.after is None
    assert change.before['vertices'][0] == [100, 200.5, 0]


def test_restore_adds_a_version_and_keeps_the_city() -> None:
    versioned, first = _versioned()
    city = versioned.city
    before = _saved(city)
    city['r1'].attributes['height'] = 4
    with pytest.raises(VersioningError, match='Save the changes'):
        versioned.restore(first)
    versioned.save_version()
    restored = versioned.restore(first, author=Author('Etienne'))
    assert versioned.city is city
    assert _saved(city) == before
    assert versioned.get_version('main').id == restored
    assert versioned.log()[0].message == f'Restore {first}'
    assert len(versioned.log()) == 3


def test_move_to_goes_back_and_forward() -> None:
    versioned, first = _versioned()
    before = _saved(versioned.city)
    versioned.city['r1'].attributes['height'] = 4
    second = versioned.save_version()
    after = _saved(versioned.city)
    versioned.move_to(first)
    assert (_saved(versioned.city), versioned.has_changes()) == (before, False)
    assert [version.id for version in versioned.next_versions()] == [second]
    versioned.move_to(second)
    assert _saved(versioned.city) == after
    versioned.move_to(first)
    versioned.remove_unused_versions()
    assert versioned.next_versions() == []
    with pytest.raises(VersioningError, match='Unknown version'):
        versioned.move_to(second)
    contents = versioned.city.extra_root_properties['+versioning']['contents']
    assert not any(isinstance(item, dict) and item.get('object', {}).get('attributes', {}).get('height') == 4 for item in contents.values())
    assert _saved(versioned.open_version(first)) == before


def test_ignored_entries_keep_their_current_value() -> None:
    versioned = VersionedCity(_city(), ignored=[('+noise', 'zoom')])
    first = versioned.save_version()
    versioned.city.extra_root_properties['+noise']['zoom'] = 5
    assert not versioned.has_changes()
    versioned.city.metadata['title'] = 'College'
    versioned.save_version()
    versioned.move_to(first)
    assert versioned.city.metadata['title'] == 'School'
    assert versioned.city.extra_root_properties['+noise'] == {'source': 'survey', 'zoom': 5}


def test_branches_tags_and_merge() -> None:
    versioned, first = _versioned()
    versioned.create_tag('Permit set')
    versioned.create_branch('option')
    versioned.city['r1'].attributes['height'] = 4
    main = versioned.save_version('Main')
    versioned.switch_branch('option')
    assert versioned.city['r1'].attributes['height'] == 2.5
    versioned.city['r2'].attributes['height'] = 5
    option = versioned.save_version('Option')
    assert versioned.common_version('main', 'option') == first == versioned.get_version('Permit set').id
    versioned.city['r1'].attributes['height'] = 4
    merge = versioned.save_version('Merge', merged='main')
    assert versioned.get_version(merge).parents == (option, main)
    assert versioned.common_version('main', 'option') == main
    assert {version.id for version in versioned.log()} == {first, main, option, merge}
    assert versioned.open_version(merge)['r2'].attributes['height'] == 5


def test_names_of_branches_and_tags_are_checked() -> None:
    versioned, _ = _versioned()
    versioned.create_branch('option')
    versioned.create_tag('tag')
    for name in ('main', 'option', 'tag', ' '):
        with pytest.raises(VersioningError):
            versioned.create_branch(name)
        with pytest.raises(VersioningError):
            versioned.create_tag(name)
    for action in (versioned.switch_branch, versioned.remove_branch, versioned.remove_tag):
        with pytest.raises(VersioningError):
            action('missing')
    with pytest.raises(VersioningError):
        versioned.remove_branch('main')
    versioned.remove_branch('option')
    versioned.remove_tag('tag')
    assert (versioned.branches(), versioned.tags()) == ({'main': versioned.current_version}, {})


def test_remove_versions_before_keeps_the_recent_versions() -> None:
    versioned, first = _versioned()
    documents = {}
    for height in (4, 5, 6):
        versioned.city['r1'].attributes['height'] = height
        documents[versioned.save_version()] = _saved(versioned.city)
    second, third, fourth = documents
    versioned.create_tag('kept', third)
    with pytest.raises(VersioningError, match='tag'):
        versioned.remove_versions_before(fourth)
    versioned.remove_versions_before(third)
    versioned = VersionedCity(CityParser(CitySerializer(versioned.city).serialize()).parse())
    assert [version.id for version in versioned.log()] == [fourth, third]
    assert versioned.get_version(third).parents == ()
    assert _saved(versioned.open_version(third)) == documents[third]
    assert _saved(versioned.open_version(fourth)) == documents[fourth]


def test_export_without_versions(tmp_path: Path) -> None:
    versioned, _ = _versioned()
    assert create_unversioned_cityjson(versioned.city) == DOCUMENT
    write_as_unversioned_cityjson(versioned.city, tmp_path / 'saved.city.json')
    assert json.loads((tmp_path / 'saved.city.json').read_text()) == DOCUMENT
    assert len(versioned.log()) == 1
    versioned.remove_history()
    assert CitySerializer(versioned.city).serialize() == DOCUMENT


def test_merged_files_have_no_versions(tmp_path: Path) -> None:
    versioned, _ = _versioned()
    (tmp_path / 'a.city.json').write_text(json.dumps(CitySerializer(versioned.city).serialize()))
    merged = merge_cityjson_directory(tmp_path)
    assert '+versioning' not in merged.extra_root_properties
    assert 'Versioning' not in merged.extensions


def test_history_survives_numbers_written_by_javascript() -> None:
    versioned = VersionedCity(_city())
    versioned.city['r1'].attributes['height'] = 4.0
    first = versioned.save_version()
    saved = json.dumps(CitySerializer(versioned.city).serialize()).replace('4.0', '4')
    opened = VersionedCity(CityParser(json.loads(saved)).parse())
    assert not opened.has_changes()
    assert opened.open_version(first)['r1'].attributes['height'] == 4


def test_typed_city_is_versioned_with_its_typing() -> None:
    typed = TypedCity()
    typed.add_object_type('Building')
    versioned = VersionedCity(typed.city)
    first = versioned.save_version()
    attribute_id = typed.add_type_attribute('Building', 'Height', attribute_type='Length')
    typed.set_object_type_alias('Building', 'House')
    versioned.save_version()
    versioned.move_to(first)
    assert typed.attribute_definitions('Building') == {}
    assert typed.city.object_type_aliases() == {}
    versioned.move_to(versioned.next_versions()[0].id)
    assert typed.attribute_definitions('Building') == {attribute_id: 'Height'}
    assert typed.city.object_type_aliases() == {'Building': 'House'}
    assert 'Versioning' not in typed.to_untyped().extensions


@pytest.mark.parametrize('damage', [
    lambda history: history.pop('contents'),
    lambda history: history.update(branches={'main': 'missing'}),
    lambda history: history.update(current='missing'),
    lambda history: next(iter(history['versions'].values())).pop('date'),
    lambda history: next(iter(history['versions'].values())).update(parents=['missing']),
])
def test_invalid_history_is_refused(damage) -> None:
    versioned, _ = _versioned()
    damage(versioned.city.extra_root_properties['+versioning'])
    with pytest.raises(VersioningError):
        VersionedCity(versioned.city)


def test_damaged_content_is_detected() -> None:
    versioned, first = _versioned()
    contents = versioned.city.extra_root_properties['+versioning']['contents']
    key = next(key for key, content in contents.items() if content == 'School')
    contents[key] = 'College'
    with pytest.raises(VersioningError, match='Damaged'):
        versioned.open_version(first)
    del contents[key]
    with pytest.raises(VersioningError, match='Missing'):
        versioned.open_version(first)


def test_reserved_member_is_refused() -> None:
    city = _city()
    city['r1'].attributes['value'] = {'+content': 'text'}
    with pytest.raises(VersioningError, match='reserved'):
        VersionedCity(city).save_version()


def test_templates_and_appearance_are_restored() -> None:
    document = deepcopy(DOCUMENT)
    surface = {'type': 'MultiSurface', 'lod': '1', 'boundaries': [[[0, 1, 2]]]}
    document['appearance'] = {'materials': [{'name': 'red'}], 'default-theme-material': 'visual'}
    document['geometry-templates'] = {'templates': [surface], 'vertices-templates': [[0, 0, 0], [1.5, 0, 0], [0, 1, 0]]}
    document['CityObjects']['r1']['geometry'][0]['material'] = {'visual': {'values': [0]}}
    document['CityObjects']['tree'] = {'type': 'SolitaryVegetationObject', 'geometry': [{
        'type': 'GeometryInstance', 'template': 0, 'boundaries': [3],
        'transformationMatrix': [2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 1],
    }]}
    versioned = VersionedCity(CityParser(document).parse())
    before = _saved(versioned.city)
    first = versioned.save_version()
    versioned.city.cityobjects.remove_cityobject('tree')
    versioned.city.default_theme_material = None
    versioned.save_version()
    versioned.move_to(first)
    assert _saved(versioned.city) == before
