from typing import Any

from ._content import _references
from .error import VersioningError
from .keys import BRANCHES_KEY, CONTENTS_KEY, CURRENT_KEY, MAIN_BRANCH, TAGS_KEY, VERSIONS_KEY


def _new_history() -> dict[str, Any]:
    """
    Create the root member of the versioning extension.

    :return: dict[str, Any], history without versions.
    """
    return {CURRENT_KEY: MAIN_BRANCH, BRANCHES_KEY: {}, TAGS_KEY: {}, VERSIONS_KEY: {}, CONTENTS_KEY: {}}


def _is_version(version: Any) -> bool:
    """
    Check the format of a version.

    :param version: Any, value read from a file.
    :return: bool, True when the members have the expected types.
    """
    if not isinstance(version, dict) or not isinstance(version.get('date'), str):
        return False
    types = {'objects': dict, 'members': dict, 'parents': list, 'message': str, 'author': dict}
    return all(isinstance(version[key], kind) for key, kind in types.items() if key in version)


def _validate_history(history: Any) -> None:
    """
    Check that a history read from a file can be used.

    :param history: Any, root member of the versioning extension.
    :return: None.
    """
    keys = (BRANCHES_KEY, TAGS_KEY, VERSIONS_KEY, CONTENTS_KEY)
    if not isinstance(history, dict) or not all(isinstance(history.get(key), dict) for key in keys):
        raise VersioningError('Invalid versioning data')
    versions = history[VERSIONS_KEY]
    if not all(_is_version(version) for version in versions.values()):
        raise VersioningError('Invalid version')
    used = [*history[BRANCHES_KEY].values(), *history[TAGS_KEY].values()]
    used.extend(parent for version in versions.values() for parent in version.get('parents', []))
    if not all(isinstance(version_id, str) and version_id in versions for version_id in used):
        raise VersioningError('Missing version')
    if versions and history.get(CURRENT_KEY) not in history[BRANCHES_KEY]:
        raise VersioningError('Missing current branch')


def _ancestors(versions: dict[str, dict], version_ids: list[str]) -> set[str]:
    """
    Find the versions that lead to other versions.

    :param versions: dict[str, dict], versions by ID.
    :param version_ids: list[str], IDs of the latest versions.
    :return: set[str], IDs of the given versions and of all their ancestors.
    """
    found: set[str] = set()
    remaining = list(version_ids)
    while remaining:
        version_id = remaining.pop()
        if version_id not in found:
            found.add(version_id)
            remaining.extend(versions[version_id].get('parents', []))
    return found


def _changed_contents(version: dict[str, Any]) -> set[str]:
    """
    List the contents named by a version.

    :param version: dict[str, Any], version in the format of the extension.
    :return: set[str], hashes of the contents.
    """
    hashes = set(version.get('objects', {}).values())
    for change in version.get('members', {}).values():
        hashes.update(change.values() if isinstance(change, dict) else [change])
    return hashes - {None}


def _remove_unused(history: dict[str, Any]) -> None:
    """
    Remove the versions that no branch or tag leads to, and the contents that no version uses.

    :param history: dict[str, Any], history to change.
    :return: None.
    """
    tips = [*history[BRANCHES_KEY].values(), *history[TAGS_KEY].values()]
    kept = _ancestors(history[VERSIONS_KEY], tips)
    history[VERSIONS_KEY] = {key: version for key, version in history[VERSIONS_KEY].items() if key in kept}
    contents = history[CONTENTS_KEY]
    used = set().union(*(_changed_contents(version) for version in history[VERSIONS_KEY].values()))
    used.update(*(_references(contents[key]) for key in used if key in contents))
    history[CONTENTS_KEY] = {key: content for key, content in contents.items() if key in used}
