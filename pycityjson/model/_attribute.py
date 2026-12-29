import base64
import mimetypes
import os
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

_TIMEOUT_SECONDS = 30


def _read_content(link: str) -> tuple[str, bytes]:
    """
    Read a local file or download an HTTP(S) link.

    :param link: string, file path or URL.
    :return: tuple[str, bytes], file name and content.
    """
    if link.lower().startswith(('http://', 'https://')):
        with urlopen(link, timeout=_TIMEOUT_SECONDS) as response:
            return Path(unquote(urlsplit(link).path)).name, response.read()
    path = Path(link)
    return path.name, path.read_bytes()


def _load_file(link: str) -> dict[str, str]:
    """
    Load the content of a link as an attribute value.

    :param link: string, file path or URL.
    :return: dict[str, str], file `name` and `data` as a base64 data URL.
    """
    name, content = _read_content(link)
    media_type = mimetypes.guess_type(name, strict=False)[0] or 'application/octet-stream'
    return {'name': name, 'data': f'data:{media_type};base64,{base64.b64encode(content).decode("ascii")}'}


def _to_attribute_value(value: Any, load_content: bool) -> Any:
    """
    Convert a value given by the user to the value stored in an attribute.

    :param value: Any, literal value, or file path or URL when `load_content` is True.
    :param load_content: bool, replace the link by the name and data of its file.
    :return: Any, value to store. Path objects are stored as strings.
    """
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not load_content:
        return value
    if not isinstance(value, str):
        raise TypeError(f'A file path or URL is required to load content, not {type(value).__name__}')
    return _load_file(value)
