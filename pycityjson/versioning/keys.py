"""
Members of the versioning extension.
"""

from pycityjson.model._versioning import VERSIONING_EXTENSION, VERSIONING_KEY

CURRENT_KEY = 'current'
BRANCHES_KEY = 'branches'
TAGS_KEY = 'tags'
VERSIONS_KEY = 'versions'
CONTENTS_KEY = 'contents'
MAIN_BRANCH = 'main'

__all__ = [
    'BRANCHES_KEY',
    'CONTENTS_KEY',
    'CURRENT_KEY',
    'MAIN_BRANCH',
    'TAGS_KEY',
    'VERSIONING_EXTENSION',
    'VERSIONING_KEY',
    'VERSIONS_KEY',
]
