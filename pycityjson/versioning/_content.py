import json
from hashlib import sha256
from typing import Any

from .error import VersioningError

# An object with only this member stands for the content that has this hash.
REFERENCE_KEY = '+content'
# Longer texts, such as embedded images, are stored once and referenced.
LONG_TEXT_LENGTH = 256
HASH_LENGTH = 32


def _normalize(value: Any) -> Any:
    """
    Copy a JSON value with one form for each number, because other software can write `1.0` as `1`.

    :param value: Any, JSON value.
    :return: Any, copy of the value.
    """
    if isinstance(value, dict):
        return {key: _normalize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _hash(value: Any) -> str:
    """
    Identify a JSON value, whatever the order of its members.

    :param value: Any, JSON value.
    :return: string, hash of the value.
    """
    text = json.dumps(_normalize(value), sort_keys=True, separators=(',', ':'))
    return sha256(text.encode()).hexdigest()[:HASH_LENGTH]


def _references(value: Any) -> set[str]:
    """
    Find the contents that a stored content refers to.

    :param value: Any, stored content.
    :return: set[str], hashes of the contents.
    """
    if isinstance(value, dict):
        if set(value) == {REFERENCE_KEY}:
            return {value[REFERENCE_KEY]}
        return set().union(*(_references(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(_references(item) for item in value))
    return set()


class _Contents:
    """Contents stored once, by hash."""

    def __init__(self, data: dict[str, Any] | None = None, text_hashes: dict[str, str] | None = None):
        """
        Open the stored contents.

        :param data: dict[str, Any] | None, contents by hash, modified in place.
        :param text_hashes: dict[str, str] | None, hashes of the long texts that are already known.
        """
        self.data: dict[str, Any] = {} if data is None else data
        self._text_hashes: dict[str, str] = {} if text_hashes is None else text_hashes

    def add(self, value: Any) -> str:
        """
        Store a copy of a value.

        :param value: Any, JSON value.
        :return: string, hash of the content.
        """
        content = self._pack(value)
        key = _hash(content)
        self.data.setdefault(key, content)
        return key

    def get(self, key: str) -> Any:
        """
        Read a content.

        :param key: string, hash of the content.
        :return: Any, copy of the value.
        """
        if key not in self.data:
            raise VersioningError(f'Missing content {key}')
        content = self.data[key]
        if _hash(content) != key:
            raise VersioningError(f'Damaged content {key}')
        return self._unpack(content)

    def _pack(self, value: Any) -> Any:
        """
        Copy a value and replace its long texts with references.

        :param value: Any, JSON value.
        :return: Any, value to store.
        """
        if isinstance(value, dict):
            if set(value) == {REFERENCE_KEY}:
                raise VersioningError(f'{REFERENCE_KEY} is reserved for the contents of the versions')
            return {key: self._pack(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._pack(item) for item in value]
        if isinstance(value, str) and len(value) > LONG_TEXT_LENGTH:
            return {REFERENCE_KEY: self._add_text(value)}
        return _normalize(value)

    def _add_text(self, text: str) -> str:
        """
        Store a long text.

        :param text: string, text to store.
        :return: string, hash of the text.
        """
        key = self._text_hashes.get(text)
        if key is None:
            key = self._text_hashes[text] = _hash(text)
        self.data.setdefault(key, text)
        return key

    def _unpack(self, content: Any) -> Any:
        """
        Copy a stored content and restore its long texts.

        :param content: Any, stored content.
        :return: Any, copy of the value.
        """
        if isinstance(content, dict):
            if set(content) == {REFERENCE_KEY}:
                return self.get(content[REFERENCE_KEY])
            return {key: self._unpack(item) for key, item in content.items()}
        if isinstance(content, list):
            return [self._unpack(item) for item in content]
        return content
