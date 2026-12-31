import json
from copy import deepcopy
from pathlib import Path

import pytest

from pycityjson.io import read_cityjson, write_as_cityjson
from pycityjson.versioning import VersionedCity, create_unversioned_cityjson, write_as_unversioned_cityjson

FILES = Path(__file__).parents[1] / 'test_files'


@pytest.mark.parametrize('name', ['quartierreferencehabitation', 'nuns_island', 'surface_with_holes'])
def test_versions_of_a_file_are_saved_and_restored(tmp_path: Path, name: str) -> None:
    city = read_cityjson(FILES / f'{name}.city.json')
    versioned = VersionedCity(city)
    first = versioned.save_version('First')
    before = deepcopy(create_unversioned_cityjson(city))
    uuid = next(iter(city.cityobjects)).uuid()
    city[uuid].set_attribute('checked', True)
    versioned.save_version('Check')
    write_as_cityjson(city, tmp_path / 'versions.city.json')

    opened = VersionedCity(read_cityjson(tmp_path / 'versions.city.json'))
    assert not opened.has_changes()
    assert [version.message for version in opened.object_history(uuid)] == ['Check', 'First']
    opened.move_to(first)
    write_as_unversioned_cityjson(opened.city, tmp_path / 'first.city.json')
    assert json.loads((tmp_path / 'first.city.json').read_text()) == json.loads(json.dumps(before))
