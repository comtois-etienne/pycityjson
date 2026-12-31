from dataclasses import dataclass, field
from typing import Any

from ._content import _Contents
from ._state import _entry_changes, _State


@dataclass(frozen=True)
class Change:
    """Value before and after a change. None stands for a missing value."""

    before: Any
    after: Any


@dataclass(frozen=True)
class Difference:
    """
    Differences between two versions.
    The changes of an object are named by member, such as `geometry`, or `attributes/height` for an attribute.
    The changes of the other members of the file are named the same way, such as `metadata/title`.
    """

    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: dict[str, dict[str, Change]] = field(default_factory=dict)
    members: dict[str, Change] = field(default_factory=dict)


def _flatten_object(content: dict[str, Any]) -> dict[str, Any]:
    """
    Name the values of a saved object. The vertices are part of the geometry.

    :param content: dict[str, Any], CityObject and its own vertices.
    :return: dict[str, Any], values by name.
    """
    values = {key: value for key, value in content['object'].items() if key not in ('attributes', 'geometry')}
    if 'geometry' in content['object']:
        values['geometry'] = {'geometry': content['object']['geometry'], 'vertices': content['vertices']}
    attributes = content['object'].get('attributes', {})
    return {**values, **{f'attributes/{name}': value for name, value in attributes.items()}}


def _flatten_members(state: _State) -> dict[str, str]:
    """
    Name the hashes of the root members.

    :param state: _State, hashes of a version.
    :return: dict[str, str], hashes by name.
    """
    hashes = {}
    for key, value in state.members.items():
        hashes.update({f'{key}/{name}': item for name, item in value.items()} if isinstance(value, dict) else {key: value})
    return hashes


def _value_changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Change]:
    """
    Compare named values.

    :param before: dict[str, Any], previous values.
    :param after: dict[str, Any], new values.
    :return: dict[str, Change], values that differ.
    """
    return {
        key: Change(before.get(key), after.get(key))
        for key in {**before, **after}
        if key not in before or key not in after or before[key] != after[key]
    }


def _compare(before: _State, after: _State, contents: _Contents) -> Difference:
    """
    Compare two states.

    :param before: _State, previous state.
    :param after: _State, new state.
    :param contents: _Contents, contents of both states.
    :return: Difference, differences by object and member.
    """
    objects = _entry_changes(before.objects, after.objects)
    old_members, new_members = _flatten_members(before), _flatten_members(after)
    return Difference(
        added=[uuid for uuid in objects if uuid not in before.objects],
        removed=[uuid for uuid, key in objects.items() if key is None],
        changed={
            uuid: _value_changes(
                _flatten_object(contents.get(before.objects[uuid])), _flatten_object(contents.get(key)),
            )
            for uuid, key in objects.items() if key is not None and uuid in before.objects
        },
        members={
            name: Change(
                contents.get(old_members[name]) if name in old_members else None,
                contents.get(new_members[name]) if name in new_members else None,
            )
            for name in _entry_changes(old_members, new_members)
        },
    )
