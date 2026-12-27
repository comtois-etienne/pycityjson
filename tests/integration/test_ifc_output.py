import subprocess
from pathlib import Path

import pytest

from pycityjson import io


def test_write_as_ifc_with_ifccityjson(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    source = {
        'type': 'CityJSON',
        'version': '2.0',
        'transform': {'scale': [1, 1, 1], 'translate': [0, 0, 0]},
        'metadata': {'presentLoDs': ['1', '2']},
        'vertices': [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
        'CityObjects': {
            'building-id': {
                'type': 'Building',
                'attributes': {'label': 'Example building'},
                'geometry': [
                    {'type': 'MultiSurface', 'lod': '1', 'boundaries': [[[0, 1, 2]]]},
                    {'type': 'MultiSurface', 'lod': '2', 'boundaries': [[[0, 1, 2]]]},
                ],
            },
        },
    }
    city = io.CityParser(source).parse()
    output_path = tmp_path / 'city.ifc'

    def reject_subprocess(*args: object, **kwargs: object) -> None:
        raise AssertionError(f'IFC conversion launched a subprocess: {args}, {kwargs}')

    monkeypatch.setattr(subprocess, 'run', reject_subprocess)
    io.write_as_ifc(city, output_path, name='label', lod='1')

    model = ifcopenshell.open(str(output_path))
    buildings = model.by_type('IfcBuilding')
    assert len(buildings) == 1
    assert buildings[0].Name == 'Example building'
    assert len(buildings[0].Representation.Representations) == 1
    assert buildings[0].Representation.Representations[0].ContextOfItems.UserDefinedTargetView == 'LOD1'
