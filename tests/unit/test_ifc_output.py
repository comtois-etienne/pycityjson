from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from pycityjson import io, write_as_ifc
from pycityjson.model import City

if TYPE_CHECKING:
    from cjio.cityjson import CityJSON
    from ifccityjson.cityjson2ifc import Cityjson2ifc


@pytest.fixture
def converter_class() -> type['Cityjson2ifc']:
    return pytest.importorskip('ifccityjson.cityjson2ifc').Cityjson2ifc


def test_write_as_ifc_converts_in_memory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    converter_class: type['Cityjson2ifc'],
) -> None:
    output_path = tmp_path / 'city.ifc'
    city = City()
    city.metadata['description'] = 'test city'

    def convert(converter: 'Cityjson2ifc', city_model: 'CityJSON') -> None:
        assert city_model.j['metadata'] == city.metadata
        assert city_model.is_transformed is False
        assert converter.properties['name_attribute'] == 'name'
        assert converter.properties['lod'] == '1.2'
        assert converter.properties['split'] is False
        city_model.j['metadata']['description'] = 'changed'
        path = converter.properties['file_destination'] + converter.properties['file_extension']
        Path(path).write_text('IFC content')

    monkeypatch.setattr(converter_class, 'convert', convert)
    write_as_ifc(city, output_path, name='name', lod='1.2')

    assert output_path.read_text() == 'IFC content'
    assert city.metadata['description'] == 'test city'


def test_write_as_ifc_preserves_existing_output_when_converter_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    converter_class: type['Cityjson2ifc'],
) -> None:
    output_path = tmp_path / 'city.ifc'
    output_path.write_text('existing IFC')

    def fail_conversion(converter: 'Cityjson2ifc', city_model: 'CityJSON') -> None:
        assert converter.properties['split'] is False
        assert city_model.j['type'] == 'CityJSON'
        raise ValueError('conversion failed')

    monkeypatch.setattr(converter_class, 'convert', fail_conversion)

    with pytest.raises(ValueError, match='conversion failed'):
        io.write_as_ifc(City(), output_path)

    assert output_path.read_text() == 'existing IFC'
