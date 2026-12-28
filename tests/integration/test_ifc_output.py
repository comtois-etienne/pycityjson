import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from pycityjson import io

if TYPE_CHECKING:
    import ifcopenshell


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


def _export_geometry(
    tmp_path: Path,
    geometry: dict,
    metadata: dict | None = None,
    object_type: str = 'Building',
) -> 'ifcopenshell.file':
    """
    Export a one-object city with a millimetre scale and an offset, then open the IFC file.

    :param tmp_path: Path, directory receiving the IFC file.
    :param geometry: dict, CityJSON geometry of the object.
    :param metadata: dict | None, CityJSON metadata.
    :param object_type: str, CityJSON type of the object.
    :return: ifcopenshell.file, the exported model.
    """
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    source = {
        'type': 'CityJSON',
        'version': '2.0',
        'transform': {'scale': [0.001, 0.001, 0.001], 'translate': [300000, 5000000, 20]},
        'metadata': metadata or {},
        'vertices': [[0, 0, 0], [4000, 0, 0], [4000, 5000, 0]],
        'CityObjects': {'building': {'type': object_type, 'geometry': [geometry]}},
    }
    output_path = tmp_path / 'building.ifc'
    io.write_as_ifc(io.CityParser(source).parse(), output_path)
    return ifcopenshell.open(str(output_path))


def _world_origin(product: 'ifcopenshell.entity_instance') -> list[float]:
    """
    Get the absolute position of an IFC product.

    :param product: ifcopenshell.entity_instance, placed product.
    :return: list[float], x, y and z in metres.
    """
    placement = pytest.importorskip('ifcopenshell.util.placement')
    return placement.get_local_placement(product.ObjectPlacement)[:3, 3].tolist()


def test_write_as_ifc_scales_geometry_and_places_products(tmp_path: Path) -> None:
    geometry = {
        'type': 'MultiSurface',
        'lod': '1',
        'boundaries': [[[0, 1, 2]]],
        'semantics': {'surfaces': [{'type': 'RoofSurface'}], 'values': [0]},
    }
    model = _export_geometry(tmp_path, geometry)

    points = [point.Coordinates for point in model.by_type('IfcPolyLoop')[0].Polygon]
    assert points == [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 5.0, 0.0)]
    products = model.by_type('IfcProduct')
    assert {product.is_a() for product in products} == {'IfcSite', 'IfcBuilding', 'IfcRoof'}
    assert all(_world_origin(product) == [300000, 5000000, 20] for product in products)


def test_write_as_ifc_with_reference_system_uses_map_conversion(tmp_path: Path) -> None:
    geometry = {'type': 'MultiSurface', 'lod': '1', 'boundaries': [[[0, 1, 2]]]}
    metadata = {'referenceSystem': 'https://www.opengis.net/def/crs/EPSG/0/2950'}
    model = _export_geometry(tmp_path, geometry, metadata)

    assert model.by_type('IfcPolyLoop')[0].Polygon[-1].Coordinates == (4.0, 5.0, 0.0)
    conversion = model.by_type('IfcMapConversion')[0]
    assert (conversion.Eastings, conversion.Northings, conversion.OrthogonalHeight) == (300000, 5000000, 20)
    assert conversion.TargetCRS.Name == 'EPSG:2950'
    assert all(product.ObjectPlacement is None for product in model.by_type('IfcProduct'))


def test_write_as_ifc_scales_multipoint(tmp_path: Path) -> None:
    geometry = {'type': 'MultiPoint', 'lod': '1', 'boundaries': [0, 1, 2]}
    model = _export_geometry(tmp_path, geometry)

    assert model.by_type('IfcCartesianPointList3D')[0].CoordList == ((0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 5.0, 0.0))
    assert _world_origin(model.by_type('IfcBuilding')[0]) == [300000, 5000000, 20]


def test_write_as_ifc_includes_generic_city_object(tmp_path: Path) -> None:
    geometry = {'type': 'MultiSurface', 'lod': '1', 'boundaries': [[[0, 1, 2]]]}
    model = _export_geometry(tmp_path, geometry, object_type='GenericCityObject')

    products = model.by_type('IfcCivilElement')
    assert [product.Name for product in products] == ['building']
    assert len(products[0].Representation.Representations) == 1
    assert _world_origin(products[0]) == [300000, 5000000, 20]


def test_write_as_ifc_exports_geometry_instances_without_lod(tmp_path: Path) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    city = io.read_cityjson(Path(__file__).parent.parent / 'test_files' / 'railway.city.json')
    output_path = tmp_path / 'railway.ifc'
    io.write_as_ifc(city, output_path)

    model = ifcopenshell.open(str(output_path))
    names = {product.Name for product in model.by_type('IfcProduct')}
    assert {cityobject.uuid() for cityobject in city.cityobjects} <= names
    targets = {context.UserDefinedTargetView for context in model.by_type('IfcGeometricRepresentationSubContext')}
    assert targets == {'LOD0', 'LOD3'}
