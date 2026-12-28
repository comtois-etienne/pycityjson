import os
import tempfile
from copy import deepcopy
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
    from cjio.cityjson import CityJSON

    from ._ifc_converter import _CityConverter

    output_path = Path(file_path)
    with tempfile.TemporaryDirectory(dir=output_path.parent) as temporary_directory:
        ifc_path = Path(temporary_directory) / output_path.name
        cityjson = CitySerializer(deepcopy(city)).serialize(purge_vertices=False)
        city_model = CityJSON(j=cityjson)
        city_model.load_from_j(transform=False)
        # The vertices stay relative to the origin: the converter applies the scale and keeps the translation.
        city_model.is_transformed = True
        converter = _CityConverter()
        converter.configuration(
            file_destination=str(ifc_path),
            name_attribute=name,
            split=False,
            lod=lod,
        )
        converter.convert(city_model)
        ifc_path.replace(output_path)
