import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pycityjson.model import City

from .cityjson_output import CitySerializer


def write_as_ifc(
    city: City,
    file_path: str | os.PathLike[str],
    *,
    name: str | None = None,
    lod: str | None = None,
) -> None:
    """
    Export a City object to an IFC file using IfcCityJSON.

    :param city: City object to be exported.
    :param file_path: path to the output IFC file.
    :param name: CityObject attribute to use for IFC names.
    :param lod: optional LoD value to export.
    """
    output_path = Path(file_path)
    with tempfile.TemporaryDirectory(dir=output_path.parent) as temporary_directory:
        temporary_path = Path(temporary_directory)
        cityjson_path = temporary_path / 'input.city.json'
        ifc_path = temporary_path / output_path.name
        cityjson = CitySerializer(city).serialize(purge_vertices=False)
        with cityjson_path.open('w') as cityjson_file:
            json.dump(cityjson, cityjson_file)

        command = [
            sys.executable,
            '-m',
            'ifccityjson',
            '-i',
            str(cityjson_path),
            '-o',
            str(ifc_path),
            '--no-split-lod',
        ]
        if name is not None:
            command.extend(['-n', name])
        if lod is not None:
            command.extend(['--lod', lod])

        subprocess.run(command, check=True)
        ifc_path.replace(output_path)
