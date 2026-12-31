"""
Versions of a city, stored in the versioning extension of its CityJSON file.
"""

from ._difference import Change, Difference
from .city import VersionedCity
from .error import VersioningError
from .keys import VERSIONING_EXTENSION, VERSIONING_KEY
from .unversioned import create_unversioned_cityjson, write_as_unversioned_cityjson
from .version import Author, Version

__all__ = [
    'VERSIONING_EXTENSION',
    'VERSIONING_KEY',
    'Author',
    'Change',
    'Difference',
    'Version',
    'VersionedCity',
    'VersioningError',
    'create_unversioned_cityjson',
    'write_as_unversioned_cityjson',
]
