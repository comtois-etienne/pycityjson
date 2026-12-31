from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import numpy as np

from pycityjson.io import CityParser, CitySerializer
from pycityjson.model import City

from ._content import _Contents
from .keys import VERSIONING_EXTENSION, VERSIONING_KEY

# Hash of a member saved as one block, or hash of each of its entries.
MemberHashes = str | dict[str, str]
# Members that are not compared: the model is saved by object, and the history does not contain itself.
UNVERSIONED_MEMBERS = {'type', 'version', 'CityObjects', 'vertices', VERSIONING_KEY}
# Members whose entries refer to each other.
BLOCK_MEMBERS = {'geometry-templates'}


@dataclass
class _State:
    """Hashes of everything that a city contains at one version."""

    objects: dict[str, str] = field(default_factory=dict)
    members: dict[str, MemberHashes] = field(default_factory=dict)


def _entry_changes(old: dict[str, str], new: dict[str, str]) -> dict[str, str | None]:
    """
    Compare hashes by name.

    :param old: dict[str, str], previous hashes.
    :param new: dict[str, str], new hashes.
    :return: dict[str, str | None], hashes added or changed, and None for each removed name.
    """
    changes: dict[str, str | None] = {key: value for key, value in new.items() if old.get(key) != value}
    changes.update({key: None for key in old if key not in new})
    return changes


def _member_changes(
    old: dict[str, MemberHashes],
    new: dict[str, MemberHashes],
) -> dict[str, str | dict[str, str | None] | None]:
    """
    Compare the members of two states.

    :param old: dict[str, MemberHashes], previous members.
    :param new: dict[str, MemberHashes], new members.
    :return: dict, hash of each changed block, changes of each changed member, and None for each removed member.
    """
    changes: dict[str, str | dict[str, str | None] | None] = {key: None for key in old if key not in new}
    for key, hashes in new.items():
        previous = old.get(key)
        if hashes == previous:
            continue
        if isinstance(hashes, dict):
            changes[key] = _entry_changes(previous if isinstance(previous, dict) else {}, hashes)
        else:
            changes[key] = hashes
    return changes


def _apply_entries(hashes: dict[str, str], changes: dict[str, str | None]) -> dict[str, str]:
    """
    Apply changes to hashes by name.

    :param hashes: dict[str, str], previous hashes.
    :param changes: dict[str, str | None], result of `_entry_changes`.
    :return: dict[str, str], new hashes.
    """
    return {key: value for key, value in {**hashes, **changes}.items() if value is not None}


def _apply_changes(state: _State, version: dict[str, Any]) -> _State:
    """
    Apply the changes of a version to the state of its parent.

    :param state: _State, state of the parent.
    :param version: dict[str, Any], version in the format of the extension.
    :return: _State, state of the version.
    """
    members = dict(state.members)
    for key, change in version.get('members', {}).items():
        if isinstance(change, dict):
            previous = members.get(key)
            members[key] = _apply_entries(previous if isinstance(previous, dict) else {}, change)
        elif change is None:
            members.pop(key, None)
        else:
            members[key] = change
    return _State(_apply_entries(state.objects, version.get('objects', {})), members)


def _map_indices(boundaries: list, new_indices: dict[int, int]) -> list:
    """
    Number the vertices of a boundary in their order of use.

    :param boundaries: list, nested vertex indices.
    :param new_indices: dict[int, int], new index by index, completed in place.
    :return: list, nested new indices.
    """
    return [
        _map_indices(item, new_indices) if isinstance(item, list) else new_indices.setdefault(item, len(new_indices))
        for item in boundaries
    ]


def _shift_indices(boundaries: list, offset: int) -> list:
    """
    Add an offset to the vertex indices of a boundary.

    :param boundaries: list, nested vertex indices.
    :param offset: integer, number of vertices before those of the object.
    :return: list, nested new indices.
    """
    return [_shift_indices(item, offset) if isinstance(item, list) else item + offset for item in boundaries]


def _object_content(cityobject: dict[str, Any], coordinates: list[list[float]]) -> dict[str, Any]:
    """
    Separate a CityObject from the vertices of its file.

    :param cityobject: dict[str, Any], CityObject in the CityJSON format.
    :param coordinates: list[list[float]], coordinates of the vertices of the file.
    :return: dict[str, Any], CityObject and its own vertices.
    """
    if 'geometry' not in cityobject:
        return {'object': cityobject}
    new_indices: dict[int, int] = {}
    geometries = [
        {**geometry, 'boundaries': _map_indices(geometry['boundaries'], new_indices)}
        for geometry in cityobject['geometry']
    ]
    return {'object': {**cityobject, 'geometry': geometries}, 'vertices': [coordinates[index] for index in new_indices]}


def _decimals(values: Iterable[float]) -> int:
    """
    Count the decimals needed to write numbers.

    :param values: Iterable[float], numbers.
    :return: integer, largest number of decimals.
    """
    return max(max(0, -Decimal(str(value)).as_tuple().exponent) for value in values)


def _coordinates(document: dict[str, Any]) -> list[list[float]]:
    """
    Calculate the coordinates of the vertices of a CityJSON document.

    :param document: dict[str, Any], CityJSON document.
    :return: list[list[float]], coordinates without the transform.
    """
    if not document['vertices']:
        return []
    scale, translate = document['transform']['scale'], document['transform']['translate']
    vertices = np.array(document['vertices']) * np.array(scale) + np.array(translate)
    return np.round(vertices, _decimals([*scale, *translate])).tolist()


def _serialize(city: City) -> dict[str, Any]:
    """
    Convert a city to a CityJSON document without changing its vertices.

    :param city: City, city to convert.
    :return: dict[str, Any], CityJSON document.
    """
    vertices, template_vertices = city.vertices, city.geometry_templates.vertices
    try:
        return CitySerializer(city).serialize()
    finally:
        city.vertices, city.geometry_templates.vertices = vertices, template_vertices


def _versioned_members(document: dict[str, Any], ignored: frozenset[tuple[str, str]]) -> dict[str, Any]:
    """
    Get the root members that are compared between versions.

    :param document: dict[str, Any], CityJSON document.
    :param ignored: frozenset[tuple[str, str]], member and entry names that are left out.
    :return: dict[str, Any], members by name.
    """
    excluded = {*ignored, ('extensions', VERSIONING_EXTENSION)}
    members = {}
    for key, value in document.items():
        if key in UNVERSIONED_MEMBERS:
            continue
        if isinstance(value, dict):
            value = {name: item for name, item in value.items() if (key, name) not in excluded}
        members[key] = value
    return members


def _save_state(city: City, contents: _Contents, ignored: frozenset[tuple[str, str]]) -> _State:
    """
    Store the contents of a city.

    :param city: City, city to save, which is not modified.
    :param contents: _Contents, contents to complete.
    :param ignored: frozenset[tuple[str, str]], member and entry names that are left out.
    :return: _State, hashes of the contents.
    """
    document = _serialize(city)
    coordinates = _coordinates(document)
    objects = {
        uuid: contents.add(_object_content(cityobject, coordinates))
        for uuid, cityobject in document['CityObjects'].items()
    }
    members = {
        key: {name: contents.add(item) for name, item in value.items()}
        if isinstance(value, dict) and value and key not in BLOCK_MEMBERS else contents.add(value)
        for key, value in _versioned_members(document, ignored).items()
    }
    return _State(objects, members)


def _open_members(state: _State, contents: _Contents) -> dict[str, Any]:
    """
    Read the root members of a state.

    :param state: _State, hashes of the contents.
    :param contents: _Contents, stored contents.
    :return: dict[str, Any], members by name.
    """
    return {
        key: {name: contents.get(item) for name, item in hashes.items()}
        if isinstance(hashes, dict) else contents.get(hashes)
        for key, hashes in state.members.items()
    }


def _open_state(state: _State, contents: _Contents) -> City:
    """
    Create the city of a state.

    :param state: _State, hashes of the contents.
    :param contents: _Contents, stored contents.
    :return: City, new city without history.
    """
    document = {'type': 'CityJSON', 'version': '2.0', **_open_members(state, contents)}
    vertices: list[list[float]] = []
    document['CityObjects'] = {}
    for uuid, key in state.objects.items():
        content = contents.get(key)
        for geometry in content['object'].get('geometry', []):
            geometry['boundaries'] = _shift_indices(geometry['boundaries'], len(vertices))
        vertices.extend(content.get('vertices', []))
        document['CityObjects'][uuid] = content['object']
    transform = document['transform']
    if vertices:
        indices = (np.array(vertices) - np.array(transform['translate'])) / np.array(transform['scale'])
        document['vertices'] = np.round(indices).astype(int).tolist()
    return CityParser(document).parse()
