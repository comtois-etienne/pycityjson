from typing import Literal, TypeAlias

import numpy as np

from .geometry import CityGeometry, GeometryInstance
from .primitive import MultiPoint

DistanceMode: TypeAlias = Literal['center_to_center', 'center_to_edge', 'edge_to_center']


def _split_rings(vertices: list) -> list[list[list[float]]]:
    """
    Collect the rings of nested boundaries.

    :param vertices: list, vertices at any depth.
    :return: list[list[list[float]]], rings made of vertices.
    """
    if not vertices:
        return []
    if not isinstance(vertices[0][0], list):
        return [vertices]
    return [ring for child in vertices if child for ring in _split_rings(child)]


def _get_edges(geometries: list[CityGeometry]) -> np.ndarray:
    """
    Get the edges of geometries. The points of a MultiPoint are edges without length.

    :param geometries: list[CityGeometry], geometries to read.
    :return: np.ndarray, start and end of the edges with shape (n, 2, 3).
    """
    edges = [np.empty((0, 2, 3))]
    for geometry in geometries:
        template = geometry.geometry if isinstance(geometry, GeometryInstance) else geometry
        vertices = geometry.get_vertices(flatten=False)
        is_cloud = isinstance(template.primitive, MultiPoint)
        for ring in [[vertex] for vertex in vertices] if is_cloud else _split_rings(vertices):
            points = np.array(ring, dtype=float)
            edges.append(np.stack([points, np.roll(points, -1, axis=0)], axis=1))
    return np.concatenate(edges)


def _distance_to_edges(point: np.ndarray, edges: np.ndarray) -> float:
    """
    Measure the distance from a point to the closest of several edges.

    :param point: np.ndarray, point with shape (d,).
    :param edges: np.ndarray, start and end of the edges with shape (n, 2, d).
    :return: float, smallest distance.
    """
    starts = edges[:, 0] - point
    directions = edges[:, 1] - edges[:, 0]
    lengths = (directions**2).sum(axis=1)
    ratios = -(starts * directions).sum(axis=1) / np.where(lengths == 0, 1, lengths)
    closest = starts + np.clip(ratios, 0, 1)[:, None] * directions
    return float(np.sqrt((closest**2).sum(axis=1).min()))
