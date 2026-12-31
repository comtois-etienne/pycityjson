import os
from typing import Any

from pycityjson.io import CitySerializer, _write_json
from pycityjson.model import City

from .keys import VERSIONING_EXTENSION, VERSIONING_KEY


def create_unversioned_cityjson(city: City, purge_vertices: bool = True) -> dict[str, Any]:
    """
    Convert a city to a CityJSON document without its versions, their authors and the declaration of the extension.
    The history of the city itself is kept.

    :param city: City, city to convert.
    :param purge_vertices: bool, if True, the unused vertices are removed. They may be used by unsupported extensions.
    :return: dict[str, Any], CityJSON document of the current model.
    """
    document = CitySerializer(city).serialize(purge_vertices)
    document.pop(VERSIONING_KEY, None)
    document['extensions'] = {
        name: extension for name, extension in document['extensions'].items() if name != VERSIONING_EXTENSION
    }
    return document


def write_as_unversioned_cityjson(
    city: City,
    file_path: str | os.PathLike[str],
    *,
    purge_vertices: bool = True,
    pretty: bool = False,
) -> None:
    """
    Write a city as a CityJSON file without its versions, their authors and the declaration of the extension.

    :param city: City, city to write.
    :param file_path: string | PathLike, path to the CityJSON file.
    :param purge_vertices: bool, if True, the unused vertices are removed. They may be used by unsupported extensions.
    :param pretty: bool, if True, the JSON is written with one space indentation.
    :return: None.
    """
    _write_json(create_unversioned_cityjson(city, purge_vertices), file_path, 1 if pretty else 0)
