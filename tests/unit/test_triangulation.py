import numpy as np
import pytest

from pycityjson.model import MultiLineString, MultiPoint, Point
from pycityjson.obj import WavefrontFace
from pycityjson.obj._triangulation import _triangulate_rings

OUTER = [[0, 0], [10, 0], [10, 10], [0, 10]]
HOLE = [[4, 4], [4, 6], [6, 6], [6, 4]]


def _to_3d(ring: list[list[float]], axis: int) -> list[list[float]]:
    """
    Place a 2D ring in a plane perpendicular to an axis, far from the origin.

    :param ring: list[list[float]], 2D vertices.
    :param axis: int, axis perpendicular to the plane.
    :return: list[list[float]], 3D vertices.
    """
    return (np.insert(np.array(ring, dtype=float), axis, 7, axis=1) + [300000, 5000000, 20]).tolist()


@pytest.mark.parametrize('axis', [0, 1, 2])
@pytest.mark.parametrize('outer', [OUTER, OUTER[::-1]])
@pytest.mark.parametrize('hole', [HOLE, HOLE[::-1]])
def test_triangulate_rings_keeps_area_and_orientation(axis: int, outer: list, hole: list) -> None:
    rings = [_to_3d(outer, axis), _to_3d(hole, axis)]
    triangles = np.array(_triangulate_rings(rings))
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]) / 2
    exterior = np.array(rings[0])
    expected = np.cross(exterior[1] - exterior[0], exterior[2] - exterior[1]) * 0.96

    assert np.linalg.norm(normals, axis=1).sum() == pytest.approx(96)
    assert normals.sum(axis=0) == pytest.approx(expected)


def test_surface_without_hole_stays_one_face() -> None:
    surface = MultiLineString([MultiPoint([Point(x, y, 0) for x, y in OUTER])])
    faces = WavefrontFace.from_city_surface(surface)

    assert [[[v.x, v.y, v.z] for v in face.vertices] for face in faces] == [surface.get_vertices(flatten=True)]
