from typing import Literal, TypeAlias, get_args

import numpy as np

from pycityjson.model import (
    ORIGIN_LOD,
    City,
    CityGeometry,
    CityObject,
    GeometryPrimitive,
    Point,
    TransformationMatrix,
)
from pycityjson.model.primitive import _points_in_primitive
from pycityjson.model.vertices import Vertex, Vertices

from .error import TypedCityError

# Coordinates measured from the anchor point of the object, or from the origin of the city.
VertexMode: TypeAlias = Literal['absolute', 'relative']

# Decimals kept in coordinates: 9 decimals of a meter remove the floating-point noise of a subtraction.
_COORDINATE_DECIMALS = 9
# CityJSON stores vertices as multiples of a scale. This one, a micrometer, is used when the current one is too coarse.
_FINE_SCALE = 0.000001


def _ensure_origin(cityobject: CityObject) -> Vertex:
    """
    Get the anchor point of an object, created at the minimum corner of its bounding cube when it has none.
    An object without geometry uses the bounding cube of its descendants, or [0, 0, 0].

    :param cityobject: CityObject, object to read or complete.
    :return: Vertex, absolute coordinates in meters.
    """
    origin = cityobject.get_origin_geometry()
    if origin is not None and origin.get_vertices(flatten=True):
        return cityobject.get_origin()
    if origin is not None:
        cityobject.geometries.remove(origin)
    shapes = cityobject._get_measured_geometries()
    vertices = [vertex for geometry in shapes for vertex in geometry.get_vertices(flatten=True)]
    corner = np.min(np.array(vertices, dtype=float), axis=0).tolist() if vertices else [0.0, 0.0, 0.0]
    cityobject.set_origin(corner)
    return corner


def _reference_point(cityobject: CityObject, mode: VertexMode) -> Vertex:
    """
    Get the point from which coordinates are measured.

    :param cityobject: CityObject, object that holds the coordinates.
    :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
    :return: Vertex, absolute coordinates in meters.
    """
    if mode not in get_args(VertexMode):
        raise TypedCityError('Vertex mode must be absolute or relative')
    return _ensure_origin(cityobject) if mode == 'relative' else [0.0, 0.0, 0.0]


def _shapes(cityobject: CityObject, lod: str | None) -> list[CityGeometry]:
    """
    Get the geometries of an object, without its anchor point.

    :param cityobject: CityObject, object to read.
    :param lod: str | None, level of detail, or None for all the geometries.
    :return: list[CityGeometry], geometries found.
    """
    shapes = [geometry for geometry in cityobject._get_shapes() if lod is None or geometry.get_lod() == str(lod)]
    if lod is not None and not shapes:
        raise TypedCityError(f'Geometry with lod {lod} not found', 404)
    return shapes


def _distinct_vertices(cityobject: CityObject, lod: str | None) -> dict[tuple[float, ...], int]:
    """
    Number the distinct vertices of an object.

    :param cityobject: CityObject, object to read.
    :param lod: str | None, level of detail, or None for all the geometries.
    :return: dict[tuple[float, ...], int], position by absolute coordinates in meters.
    """
    vertices = [vertex for shape in _shapes(cityobject, lod) for vertex in shape.get_vertices(flatten=True)]
    return {vertex: index for index, vertex in enumerate(dict.fromkeys(map(_vertex_key, vertices)))}


def _vertex_key(vertex: Vertex) -> tuple[float, ...]:
    """
    Get the coordinates that identify a vertex.

    :param vertex: Vertex, coordinates in meters.
    :return: tuple[float, ...], coordinates without floating-point noise.
    """
    return tuple(round(float(value), _COORDINATE_DECIMALS) + 0.0 for value in vertex)


def _read_vertices(cityobject: CityObject, lod: str | None, mode: VertexMode) -> list[Vertex]:
    """
    Get the distinct vertices of an object.

    :param cityobject: CityObject, object to read.
    :param lod: str | None, level of detail, or None for all the geometries.
    :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
    :return: list[Vertex], coordinates in meters.
    """
    reference = _reference_point(cityobject, mode)
    return [
        list(_vertex_key([value - start for value, start in zip(vertex, reference)]))
        for vertex in _distinct_vertices(cityobject, lod)
    ]


def _write_vertices(
    cityobject: CityObject, changes: dict[int, Vertex], lod: str | None, mode: VertexMode,
) -> None:
    """
    Move vertices of an object. Template instances become geometries of the object, so the template is unchanged.

    :param cityobject: CityObject, object to change.
    :param changes: dict[int, Vertex], coordinates in meters by position in `_read_vertices`.
    :param lod: str | None, level of detail, or None for all the geometries.
    :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
    :return: None.
    """
    reference = _reference_point(cityobject, mode)
    positions = _distinct_vertices(cityobject, lod)
    for shape in _shapes(cityobject, lod):
        # Compared by identity: two geometries with the same shape are equal.
        index = next(i for i, geometry in enumerate(cityobject.geometries) if geometry is shape)
        cityobject.geometries[index] = shape.to_geometry_primitive()
        for point in _points_in_primitive(cityobject.geometries[index].primitive):
            vertex = changes.get(positions[_vertex_key(point.to_list())])
            if vertex is not None:
                point.x, point.y, point.z = (value + start for value, start in zip(vertex, reference))
    cityobject.set_geographical_extent()


def _place_geometry(
    cityobject: CityObject, geometry: CityGeometry, factor: float, mode: VertexMode,
) -> GeometryPrimitive:
    """
    Copy a geometry, in meters and in absolute coordinates.

    :param cityobject: CityObject, object that will hold the geometry.
    :param geometry: CityGeometry, geometry to copy.
    :param factor: float, factor that converts its coordinates to meters.
    :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
    :return: GeometryPrimitive, geometry to add to the object.
    """
    if not isinstance(geometry, GeometryPrimitive):
        raise TypedCityError('Only a primitive geometry can be placed')
    if geometry.get_lod() == ORIGIN_LOD:
        raise TypedCityError('The anchor point is changed with set_origin')
    reference = _reference_point(cityobject, mode)
    placed = geometry.duplicate()
    placed.transform(TransformationMatrix().scale([factor] * 3), [0, 0, 0])
    placed.transform(TransformationMatrix().translate(reference), [0, 0, 0])
    return placed


def _refine_scale(city: City, vertices: list[Vertex]) -> None:
    """
    Store the vertices of a city with more decimals when the current ones would round the given vertices.

    :param city: City, city to change.
    :param vertices: list[Vertex], coordinates in meters.
    :return: None.
    """
    precision = city.precision()
    tolerance = 10 ** -_COORDINATE_DECIMALS
    fits = all(abs(round(value, precision) - value) <= tolerance for vertex in vertices for value in vertex)
    if fits or max(city.scale) <= _FINE_SCALE:
        return
    city.scale = [min(scale, _FINE_SCALE) for scale in city.scale]
    city.vertices = Vertices(city.vertices.tolist(), city.precision(), keep_duplicates=True)
    templates = city.geometry_templates
    templates.vertices = Vertices(templates.vertices.tolist(), city.precision(), keep_duplicates=True)
