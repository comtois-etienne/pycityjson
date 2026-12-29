import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from pycityjson import io
from pycityjson.model import GeometryInstance, TransformationMatrix

if TYPE_CHECKING:
    import ifcopenshell

TEST_FILES = Path(__file__).parent.parent / 'test_files'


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


def _world_extent(product: 'ifcopenshell.entity_instance') -> np.ndarray:
    """
    Get the bounding box of the points used by an IFC product.

    :param product: ifcopenshell.entity_instance, product with a geometry.
    :return: np.ndarray, minimum and maximum coordinates with shape (2, 3).
    """
    model = product.file
    loops = [entity for entity in model.traverse(product.Representation) if entity.is_a('IfcPolyLoop')]
    points = np.array([point.Coordinates for loop in loops for point in loop.Polygon])
    points += _world_origin(product) if product.ObjectPlacement else _map_origin(model)
    return np.array([points.min(axis=0), points.max(axis=0)])


def _map_origin(model: 'ifcopenshell.file') -> list[float]:
    """
    Get the offset of the IfcMapConversion.

    :param model: ifcopenshell.file, georeferenced model.
    :return: list[float], x, y and z in metres.
    """
    conversion = model.by_type('IfcMapConversion')[0]
    return [conversion.Eastings, conversion.Northings, conversion.OrthogonalHeight]


def _area(product: 'ifcopenshell.entity_instance') -> float:
    """
    Compute the area of a product as triangulated by IfcOpenShell.

    :param product: ifcopenshell.entity_instance, product with a geometry.
    :return: float, area in square metres.
    """
    geom = pytest.importorskip('ifcopenshell.geom')
    shape = geom.create_shape(geom.settings(), product)
    vertices = np.array(shape.geometry.verts).reshape(-1, 3)
    triangles = vertices[np.array(shape.geometry.faces).reshape(-1, 3)]
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    return float(np.linalg.norm(normals, axis=1).sum() / 2)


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


def test_write_as_ifc_converts_template_instances(tmp_path: Path) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    city = io.read_cityjson(TEST_FILES / 'railway.city.json')
    output_path = tmp_path / 'railway.ifc'
    io.write_as_ifc(city, output_path)

    products = {product.Name: product for product in ifcopenshell.open(str(output_path)).by_type('IfcProduct')}
    instances = [(cityobject.uuid(), geometry) for cityobject in city.cityobjects for geometry in cityobject.geometries if geometry.is_geometry_instance()]
    assert len(instances) == 15
    for uuid, geometry in instances:
        extent = _world_extent(products[uuid])
        assert extent == pytest.approx(np.array(geometry.get_min_max()), abs=0.002)


def test_write_as_ifc_uses_lod_zero_without_lod(tmp_path: Path) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    city = io.read_cityjson(TEST_FILES / 'surface_with_holes.city.json')
    for cityobject in city.cityobjects:
        cityobject.geometries[0].lod = None
    io.write_as_ifc(city, tmp_path / 'city.ifc')

    contexts = ifcopenshell.open(str(tmp_path / 'city.ifc')).by_type('IfcGeometricRepresentationSubContext')
    assert [context.UserDefinedTargetView for context in contexts] == ['LOD0']


def test_write_as_ifc_keeps_holes(tmp_path: Path) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    io.write_as_ifc(io.read_cityjson(TEST_FILES / 'surface_with_holes.city.json'), tmp_path / 'holes.ifc')

    model = ifcopenshell.open(str(tmp_path / 'holes.ifc'))
    building = next(item for item in model.by_type('IfcBuilding') if item.Name == 'wall-with-openings')
    assert _area(building) == pytest.approx(45 * 2**0.5)
    assert _area(model.by_type('IfcSlab')[0]) == pytest.approx(96)
    assert _area(model.by_type('IfcRoof')[0]) == pytest.approx(96)
    assert _area(model.by_type('IfcWall')[0]) == pytest.approx(240)


def test_write_as_ifc_keeps_template_semantics(tmp_path: Path) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    city = io.read_cityjson(TEST_FILES / 'surface_with_holes.city.json')
    building = city.cityobjects['courtyard-building']
    building.geometries = [GeometryInstance(building.geometries[0], TransformationMatrix())]
    io.write_as_ifc(city, tmp_path / 'template.ifc')

    model = ifcopenshell.open(str(tmp_path / 'template.ifc'))
    assert [_area(model.by_type(name)[0]) for name in ('IfcSlab', 'IfcRoof', 'IfcWall')] == pytest.approx([96, 96, 240])


@pytest.mark.parametrize(('options', 'expected'), [({}, 'CityJSON'), ({'project_name': 'Railway'}, 'Railway')])
def test_write_as_ifc_names_project(tmp_path: Path, options: dict[str, str], expected: str) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    city = io.read_cityjson(TEST_FILES / 'surface_with_holes.city.json')
    io.write_as_ifc(city, tmp_path / 'project.ifc', **options)

    model = ifcopenshell.open(str(tmp_path / 'project.ifc'))
    assert [project.Name for project in model.by_type('IfcProject')] == [expected]


def test_write_as_ifc_exports_loaded_file(tmp_path: Path) -> None:
    ifcopenshell = pytest.importorskip('ifcopenshell')
    pytest.importorskip('ifccityjson.cityjson2ifc')
    city = io.read_cityjson(TEST_FILES / 'surface_with_holes.city.json')
    building = city.cityobjects['wall-with-openings']
    building.set_attribute('photo', TEST_FILES / 'capsule' / 'capsule0.jpg', load_content=True)
    io.write_as_ifc(city, tmp_path / 'photo.ifc')

    properties = ifcopenshell.open(str(tmp_path / 'photo.ifc')).by_type('IfcPropertySingleValue')
    values = {item.Name: (item.NominalValue.is_a(), item.NominalValue.wrappedValue) for item in properties}
    photo = building.get_attribute('photo')
    assert values == {'photo.name': ('IfcLabel', photo['name']), 'photo.data': ('IfcText', photo['data'])}
