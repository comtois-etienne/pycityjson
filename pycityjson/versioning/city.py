from collections.abc import Iterable
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from pycityjson.model import City
from pycityjson.model.city import EXTENSIONS_URL

from ._content import _Contents, _hash
from ._difference import Difference, _compare
from ._history import _ancestors, _new_history, _remove_unused, _validate_history
from ._state import _apply_changes, _entry_changes, _member_changes, _open_state, _save_state, _State
from .error import VersioningError
from .keys import (
    BRANCHES_KEY,
    CONTENTS_KEY,
    CURRENT_KEY,
    TAGS_KEY,
    VERSIONING_EXTENSION,
    VERSIONING_KEY,
    VERSIONS_KEY,
)
from .version import Author, Version


class VersionedCity:
    """
    A city with its previous versions, stored in the root member of the versioning extension.
    The city can be regular or typed, and is still modified and saved like any other city.
    A version can be named by its ID, by a branch or by a tag.
    """

    def __init__(self, city: City, ignored: Iterable[tuple[str, str]] = ()):
        """
        Open the history of a city. A city without history is not modified until a version is saved.

        :param city: City, regular or typed city.
        :param ignored: Iterable[tuple[str, str]], names of a root member and of its entry that are not versioned,
            such as the state of a display.
        """
        self.city: City = city
        self._ignored: frozenset[tuple[str, str]] = frozenset(ignored)
        self._text_hashes: dict[str, str] = {}
        self._latest_state: tuple[str, _State] | None = None
        if VERSIONING_KEY in city.extra_root_properties:
            _validate_history(self._history)

    # ---- reading ----

    @property
    def _history(self) -> dict[str, Any]:
        """
        Get the root member of the extension.

        :return: dict[str, Any], stored history, or an empty one.
        """
        return self.city.extra_root_properties.get(VERSIONING_KEY) or _new_history()

    @property
    def current_branch(self) -> str:
        """
        Get the branch that the model belongs to.

        :return: string, name of the branch.
        """
        return self._history[CURRENT_KEY]

    @property
    def current_version(self) -> str | None:
        """
        Get the latest version of the current branch.

        :return: string | None, ID of the version, or None when nothing is saved.
        """
        return self.branches().get(self.current_branch)

    def branches(self) -> dict[str, str]:
        """
        List the branches.

        :return: dict[str, str], ID of the latest version by branch.
        """
        return dict(self._history[BRANCHES_KEY])

    def tags(self) -> dict[str, str]:
        """
        List the named versions.

        :return: dict[str, str], ID of the version by tag.
        """
        return dict(self._history[TAGS_KEY])

    def _find(self, name: str) -> str:
        """
        Find a version.

        :param name: string, branch, tag or version ID.
        :return: string, ID of the version.
        """
        version_id = self.branches().get(name) or self.tags().get(name) or name
        if version_id not in self._history[VERSIONS_KEY]:
            raise VersioningError(f'Unknown version {name}')
        return version_id

    def get_version(self, name: str) -> Version:
        """
        Describe a version.

        :param name: string, branch, tag or version ID.
        :return: Version, author, date, message and parents.
        """
        version_id = self._find(name)
        return Version.from_dict(version_id, self._history[VERSIONS_KEY][version_id])

    def log(self, name: str | None = None) -> list[Version]:
        """
        List the versions that lead to a version, newest first.

        :param name: string | None, branch, tag or version ID, or None for the current branch.
        :return: list[Version], versions with their author, date and message.
        """
        if name is None and self.current_version is None:
            return []
        versions = self._history[VERSIONS_KEY]
        included = _ancestors(versions, [self._find(name or self.current_branch)])
        return [Version.from_dict(key, versions[key]) for key in reversed(list(versions)) if key in included]

    def next_versions(self, name: str | None = None) -> list[Version]:
        """
        List the versions made from a version, newest first. They can belong to no branch after `move_to`.

        :param name: string | None, branch, tag or version ID, or None for the current branch.
        :return: list[Version], versions whose first parent is the given version.
        """
        if name is None and self.current_version is None:
            return []
        version_id = self._find(name or self.current_branch)
        versions = [Version.from_dict(key, data) for key, data in reversed(self._history[VERSIONS_KEY].items())]
        return [version for version in versions if version.parents[:1] == (version_id,)]

    def object_history(self, uuid: str) -> list[Version]:
        """
        List the versions of the current branch that added, changed or removed an object, newest first.

        :param uuid: string, ID of the CityObject.
        :return: list[Version], versions with their author, date and message.
        """
        versions = self._history[VERSIONS_KEY]
        return [version for version in self.log() if uuid in versions[version.id].get('objects', {})]

    def common_version(self, first: str, second: str) -> str | None:
        """
        Find the version from which two versions were made. It is the starting point of a merge.

        :param first: string, branch, tag or version ID.
        :param second: string, branch, tag or version ID.
        :return: string | None, ID of the latest version that leads to both, or None.
        """
        versions = self._history[VERSIONS_KEY]
        common = _ancestors(versions, [self._find(first)]) & _ancestors(versions, [self._find(second)])
        # A version is always stored after its parents.
        return next((version_id for version_id in reversed(list(versions)) if version_id in common), None)

    # ---- comparison ----

    def _contents(self) -> _Contents:
        """
        Get the stored contents.

        :return: _Contents, contents of all the versions.
        """
        return _Contents(self._history[CONTENTS_KEY], self._text_hashes)

    def _state(self, version_id: str) -> _State:
        """
        Calculate the state of a version from the first version.

        :param version_id: string, ID of the version.
        :return: _State, hashes of the contents of the version.
        """
        if self._latest_state is not None and self._latest_state[0] == version_id:
            return self._latest_state[1]
        versions = self._history[VERSIONS_KEY]
        chain = [version_id]
        while versions[chain[-1]].get('parents'):
            chain.append(versions[chain[-1]]['parents'][0])
        state = _State()
        for key in reversed(chain):
            state = _apply_changes(state, versions[key])
        return state

    def _model_state(self) -> tuple[_State, _Contents]:
        """
        Calculate the state of the model, with or without unsaved changes.

        :return: tuple[_State, _Contents], hashes of the model, and its contents.
        """
        contents = _Contents(text_hashes=self._text_hashes)
        return _save_state(self.city, contents, self._ignored), contents

    def has_changes(self) -> bool:
        """
        Check whether the model differs from the latest version.

        :return: bool, True when there are unsaved changes.
        """
        return self.current_version is None or self._model_state()[0] != self._state(self.current_version)

    def diff(self, first: str, second: str | None = None) -> Difference:
        """
        Compare two versions.

        :param first: string, branch, tag or version ID.
        :param second: string | None, branch, tag or version ID, or None for the model with its unsaved changes.
        :return: Difference, objects and members that differ, by attribute.
        """
        before = self._state(self._find(first))
        if second is not None:
            return _compare(before, self._state(self._find(second)), self._contents())
        state, contents = self._model_state()
        return _compare(before, state, _Contents({**self._history[CONTENTS_KEY], **contents.data}))

    # ---- saving ----

    def save_version(
        self,
        message: str = '',
        author: Author | None = None,
        date: datetime | None = None,
        merged: str | None = None,
    ) -> str | None:
        """
        Save the changes made since the latest version.

        :param message: string, description of the changes.
        :param author: Author | None, author of the changes, when the name is known.
        :param date: datetime | None, date of the version, now by default. A date without time zone is a local date.
        :param merged: string | None, branch, tag or version ID whose changes are included in the model.
        :return: string | None, ID of the version, or None when nothing changed.
        """
        parents = [] if self.current_version is None else [self.current_version]
        previous = self._state(parents[0]) if parents else _State()
        if merged is not None:
            parents.append(self._find(merged))
        state, contents = self._model_state()
        if parents and merged is None and state == previous:
            return None
        version = {
            'author': None if author is None else author.to_dict(),
            'date': (date or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'message': message,
            'parents': parents,
            'objects': _entry_changes(previous.objects, state.objects),
            'members': _member_changes(previous.members, state.members),
        }
        return self._add_version({key: value for key, value in version.items() if value or key == 'date'}, state, contents)

    def _add_version(self, version: dict[str, Any], state: _State, contents: _Contents) -> str:
        """
        Store a version at the end of the current branch.

        :param version: dict[str, Any], version in the format of the extension.
        :param state: _State, state of the version.
        :param contents: _Contents, contents of the version.
        :return: string, ID of the version.
        """
        history = self._history
        self.city.extra_root_properties[VERSIONING_KEY] = history
        self.city.declare_extension(VERSIONING_EXTENSION, f'{EXTENSIONS_URL}/versioning.ext.json', '1.0.0')
        version_id = _hash(version)
        history[VERSIONS_KEY][version_id] = version
        for key, content in contents.data.items():
            history[CONTENTS_KEY].setdefault(key, content)
        history[BRANCHES_KEY][history[CURRENT_KEY]] = version_id
        self._latest_state = (version_id, state)
        return version_id

    # ---- opening ----

    def open_version(self, name: str) -> City:
        """
        Create the city of a version. The current city is not modified.

        :param name: string, branch, tag or version ID.
        :return: City, separate city without history. The ignored entries have their current value.
        """
        city = _open_state(self._state(self._find(name)), self._contents())
        for member, entry in self._ignored:
            source = self._member(self.city, member)
            if entry in source:
                self._member(city, member, create=True)[entry] = deepcopy(source[entry])
        return city

    @staticmethod
    def _member(city: City, name: str, create: bool = False) -> dict[str, Any]:
        """
        Get a root member that can have ignored entries.

        :param city: City, city to read.
        :param name: string, `metadata` or the name of an extension member.
        :param create: bool, whether to create a missing member.
        :return: dict[str, Any], entries of the member, empty when it has none.
        """
        members = {'metadata': city.metadata, **city.extra_root_properties}
        if name not in members and create:
            members[name] = city.extra_root_properties[name] = {}
        member = members.get(name)
        return member if isinstance(member, dict) else {}

    def _replace_model(self, version_id: str) -> None:
        """
        Replace the content of the city with a version. The history is kept.

        :param version_id: string, ID of the version.
        :return: None.
        """
        opened = self.open_version(version_id)
        opened.extra_root_properties[VERSIONING_KEY] = self._history
        opened.extensions[VERSIONING_EXTENSION] = self.city.extensions[VERSIONING_EXTENSION]
        vars(self.city).update(vars(opened))

    def move_to(self, name: str) -> None:
        """
        Go to a version and make it the latest one of the current branch. Unsaved changes are lost.
        The versions after it are kept until `remove_unused_versions` is called.
        The city object stays the same, but its CityObjects are replaced.

        :param name: string, branch, tag or version ID.
        :return: None.
        """
        version_id = self._find(name)
        state = self._state(version_id)
        self._replace_model(version_id)
        self._history[BRANCHES_KEY][self.current_branch] = version_id
        self._latest_state = (version_id, state)

    def restore(self, name: str, message: str | None = None, author: Author | None = None) -> str | None:
        """
        Save the content of an old version as a new version. Unsaved changes must be saved first.

        :param name: string, branch, tag or version ID.
        :param message: string | None, description of the version, which names the old version by default.
        :param author: Author | None, author of the version, when the name is known.
        :return: string | None, ID of the new version, or None when the content is the same.
        """
        self._require_saved()
        version_id = self._find(name)
        self._replace_model(version_id)
        return self.save_version(f'Restore {version_id}' if message is None else message, author)

    def _require_saved(self) -> None:
        """
        Prevent the loss of unsaved changes.

        :return: None.
        """
        if self.has_changes():
            raise VersioningError('Save the changes first')

    # ---- branches and tags ----

    def _require_new_name(self, name: str) -> None:
        """
        Check the name of a new branch or tag.

        :param name: string, name to check.
        :return: None.
        """
        if not isinstance(name, str) or not name.strip():
            raise VersioningError('The name cannot be empty')
        if name in {**self.branches(), **self.tags(), **self._history[VERSIONS_KEY]}:
            raise VersioningError(f'{name} is already used')

    def create_branch(self, name: str, version: str | None = None) -> None:
        """
        Create a branch. The current branch does not change.

        :param name: string, name of the branch.
        :param version: string | None, branch, tag or version ID to start from, or None for the current branch.
        :return: None.
        """
        self._require_new_name(name)
        self._history[BRANCHES_KEY][name] = self._find(version or self.current_branch)

    def switch_branch(self, name: str) -> None:
        """
        Go to the latest version of a branch. Unsaved changes must be saved first.

        :param name: string, name of the branch.
        :return: None.
        """
        if name not in self.branches():
            raise VersioningError(f'Unknown branch {name}')
        self._require_saved()
        self._replace_model(self.branches()[name])
        self._history[CURRENT_KEY] = name

    def remove_branch(self, name: str) -> None:
        """
        Remove a branch. Its versions are kept until `remove_unused_versions` is called.

        :param name: string, name of the branch, which cannot be the current one.
        :return: None.
        """
        if name == self.current_branch or name not in self.branches():
            raise VersioningError(f'Cannot remove branch {name}')
        del self._history[BRANCHES_KEY][name]

    def create_tag(self, name: str, version: str | None = None) -> None:
        """
        Name a version.

        :param name: string, name of the version.
        :param version: string | None, branch, tag or version ID, or None for the latest version.
        :return: None.
        """
        self._require_new_name(name)
        self._history[TAGS_KEY][name] = self._find(version or self.current_branch)

    def remove_tag(self, name: str) -> None:
        """
        Remove the name of a version.

        :param name: string, tag to remove.
        :return: None.
        """
        if name not in self.tags():
            raise VersioningError(f'Unknown tag {name}')
        del self._history[TAGS_KEY][name]

    # ---- cleaning ----

    def remove_unused_versions(self) -> None:
        """
        Remove the versions that no branch or tag leads to, with their contents.

        :return: None.
        """
        if self.current_version is not None:
            _remove_unused(self._history)

    def remove_versions_before(self, name: str) -> None:
        """
        Remove the versions that lead to a version, which becomes the first one.

        :param name: string, branch, tag or version ID.
        :return: None.
        """
        version_id = self._find(name)
        history = self._history
        removed = _ancestors(history[VERSIONS_KEY], [version_id]) - {version_id}
        if removed.intersection([*self.branches().values(), *self.tags().values()]):
            raise VersioningError('A branch or a tag uses an older version')
        kept = {key: version for key, version in history[VERSIONS_KEY].items() if key not in removed}
        rebased = {key: self._without_parents(key, removed) for key in kept if removed.intersection(kept[key].get('parents', []))}
        history[VERSIONS_KEY] = {**kept, **rebased}
        _remove_unused(history)

    def _without_parents(self, version_id: str, removed: set[str]) -> dict[str, Any]:
        """
        Rewrite a version whose parents are removed. It keeps its ID, so that copies of the project recognize it.

        :param version_id: string, ID of the version.
        :param removed: set[str], IDs of the removed versions.
        :return: dict[str, Any], version in the format of the extension.
        """
        version = dict(self._history[VERSIONS_KEY][version_id])
        parents = version.pop('parents')
        if parents[0] in removed:
            state = self._state(version_id)
            version.update(objects=dict(state.objects), members=dict(state.members))
        kept = [parent for parent in parents if parent not in removed]
        if kept and parents[0] in removed:
            raise VersioningError('A merged version needs an older version')
        return {**version, 'parents': kept} if kept else version

    def remove_history(self) -> None:
        """
        Remove all the versions. The model is not modified.

        :return: None.
        """
        self.city.extra_root_properties.pop(VERSIONING_KEY, None)
        self.city.extensions.pop(VERSIONING_EXTENSION, None)
        self._latest_state = None
