import mapbox_earcut
import numpy as np


def _ring_normal(ring: np.ndarray) -> np.ndarray:
    """
    Compute the normal of a ring with Newell's method.

    :param ring: np.ndarray, ring vertices with shape (n, 3).
    :return: np.ndarray, normal whose length is twice the area of the ring.
    """
    return np.cross(ring, np.roll(ring, -1, axis=0)).sum(axis=0)


def _orient_triangles(triangles: np.ndarray, points: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """
    Give every triangle the orientation of a normal.

    :param triangles: np.ndarray, vertex indexes with shape (n, 3).
    :param points: np.ndarray, vertices with shape (n, 3).
    :param normal: np.ndarray, normal to follow.
    :return: np.ndarray, vertex indexes with shape (n, 3).
    """
    first, second, third = (points[triangles[:, i]] for i in range(3))
    reversed_triangles = np.cross(second - first, third - first) @ normal < 0
    return np.where(reversed_triangles[:, None], triangles[:, ::-1], triangles)


def _triangulate_rings(rings: list[list[list[float]]]) -> list[list[list[float]]]:
    """
    Triangulate a planar surface with holes, in the orientation of its exterior ring.

    :param rings: list[list[list[float]]], exterior ring followed by the interior rings.
    :return: list[list[list[float]]], triangles made of the original vertices.
    """
    vertices = [vertex for ring in rings for vertex in ring]
    ring_ends = np.cumsum([len(ring) for ring in rings], dtype=np.uint32)
    points = np.array(vertices, dtype=np.float64)
    points -= points[0]
    normal = _ring_normal(points[: ring_ends[0]])
    projected = np.ascontiguousarray(np.delete(points, np.abs(normal).argmax(), axis=1))
    triangles = mapbox_earcut.triangulate_float64(projected, ring_ends).astype(int).reshape(-1, 3)
    return [[vertices[index] for index in triangle] for triangle in _orient_triangles(triangles, points, normal)]
