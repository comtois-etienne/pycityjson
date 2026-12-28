from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from pycityjson import io

SAMPLE = Path(__file__).parent.parent / 'test_files' / 'surface_with_holes.city.json'


@pytest.fixture
def exported_faces(tmp_path: Path) -> dict[str, list[np.ndarray]]:
    """
    Export the sample to OBJ and read its faces.

    :param tmp_path: Path, directory receiving the OBJ file.
    :return: dict[str, list[np.ndarray]], face vertices by CityObject identifier.
    """
    path = tmp_path / 'holes.obj'
    io.write_as_wavefront(io.read_cityjson(SAMPLE), path)
    city = io.read_wavefront(path)
    return {item.uuid(): [np.array(surface.get_vertices(flatten=True)) for surface in item.geometries[0].get_surfaces()] for item in city.cityobjects}


def _fan(face: np.ndarray) -> list[np.ndarray]:
    """
    Split a convex face into triangles.

    :param face: np.ndarray, vertices with shape (n, 3).
    :return: list[np.ndarray], triangles with shape (3, 3).
    """
    return [face[[0, i, i + 1]] for i in range(1, len(face) - 1)]


def test_wavefront_wall_has_openings(exported_faces: dict[str, list[np.ndarray]]) -> None:
    faces = np.array(exported_faces['wall-with-openings'], dtype=float) / 1000
    assert faces.shape[1:] == (3, 3)
    normals = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]) / 2

    # Equal absolute and oriented areas: no overlap and no reversed triangle.
    assert np.linalg.norm(normals, axis=1).sum() == pytest.approx(45 * 2**0.5)
    assert normals.sum(axis=0) == pytest.approx([45, -45, 0])


def test_wavefront_solid_with_courtyard_is_closed(exported_faces: dict[str, list[np.ndarray]]) -> None:
    faces = exported_faces['courtyard-building']
    edges = Counter((tuple(start), tuple(end)) for face in faces for start, end in zip(face.tolist(), np.roll(face, -1, axis=0).tolist()))
    assert all(count == 1 and edges[(end, start)] == 1 for (start, end), count in edges.items())

    origin = faces[0][0]
    volume = sum(np.linalg.det((triangle - origin) / 1000) for face in faces for triangle in _fan(face)) / 6
    assert volume == pytest.approx(480)


def test_cityjson_round_trip_keeps_rings(tmp_path: Path) -> None:
    city = io.read_cityjson(SAMPLE)
    path = tmp_path / 'holes.city.json'
    io.write_as_cityjson(city, path)

    reloaded = io.read_cityjson(path)
    for source, result in zip(city.cityobjects, reloaded.cityobjects, strict=True):
        assert result.geometries[0].get_vertices() == source.geometries[0].get_vertices()
