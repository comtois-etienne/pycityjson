import json
import subprocess
from pathlib import Path

import pytest

from pycityjson import io, write_as_ifc
from pycityjson.model import City


def test_write_as_ifc_serializes_city_and_calls_ifccityjson(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_path = tmp_path / 'city.ifc'
    city = City()
    city.metadata['description'] = 'test city'

    def convert(command: list[str], check: bool) -> None:
        assert check is True
        cityjson_path = Path(command[command.index('-i') + 1])
        ifc_path = Path(command[command.index('-o') + 1])
        assert json.loads(cityjson_path.read_text())['metadata'] == city.metadata
        assert command[command.index('-n') + 1] == 'name'
        assert command[command.index('--lod') + 1] == '1.2'
        assert '--no-split-lod' in command
        ifc_path.write_text('IFC content')

    monkeypatch.setattr('pycityjson.io.ifc_output.subprocess.run', convert)

    write_as_ifc(city, output_path, name='name', lod='1.2')

    assert output_path.read_text() == 'IFC content'


def test_write_as_ifc_preserves_existing_output_when_converter_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_path = tmp_path / 'city.ifc'
    output_path.write_text('existing IFC')

    def fail_conversion(command: list[str], check: bool) -> None:
        assert check is True
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr('pycityjson.io.ifc_output.subprocess.run', fail_conversion)

    with pytest.raises(subprocess.CalledProcessError):
        io.write_as_ifc(City(), output_path)

    assert output_path.read_text() == 'existing IFC'
