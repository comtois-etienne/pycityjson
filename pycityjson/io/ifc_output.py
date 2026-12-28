import os
import tempfile
from copy import deepcopy
from pathlib import Path

from pycityjson.model import City

from .cityjson_output import CitySerializer


def _without_templates(city: City) -> City:
    """
    Copy a city and replace its template instances with real geometries: IfcCityJSON ignores GeometryInstance.

    :param city: City, left unchanged.
    :return: City, copy without any GeometryInstance.
    """
    city = deepcopy(city)
    for cityobject in city.cityobjects:
        cityobject.to_geometry_primitive()
    return city


def write_as_ifc(
    city: City,
    file_path: str | os.PathLike[str],
    *,
    name: str | None = None,
    lod: str | None = None,
    project_name: str = 'CityJSON',
) -> None:
    """
    Export a City object to an IFC file using IfcCityJSON.

    :param city: City object to be exported.
    :param file_path: path to the output IFC file.
    :param name: CityObject attribute to use for IFC names.
    :param lod: optional LoD value to export.
    :param project_name: string, name of the IfcProject.
    """
    from cjio.cityjson import CityJSON

    from ._ifc_converter import _CityConverter

    output_path = Path(file_path)
    with tempfile.TemporaryDirectory(dir=output_path.parent) as temporary_directory:
        ifc_path = Path(temporary_directory) / output_path.name
        cityjson = CitySerializer(_without_templates(city)).serialize(purge_vertices=False)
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
            name_project=project_name,
        )
        converter.convert(city_model)
        ifc_path.replace(output_path)
