from dataclasses import dataclass
from typing import Any

from .error import VersioningError


@dataclass(frozen=True)
class Author:
    """
    Author of a version. The members have the names of the CityJSON `pointOfContact`.
    The name is given by the application, it is never read from the computer.
    """

    name: str
    role: str = 'author'
    organization: str | None = None
    email: str | None = None
    account_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise VersioningError('The name of an author cannot be empty')

    def to_dict(self) -> dict[str, str]:
        """
        Convert to the format of the extension. The members that are not given are left out.

        :return: dict[str, str], author of a version.
        """
        members = {
            'contactName': self.name,
            'role': self.role,
            'organization': self.organization,
            'emailAddress': self.email,
            'id': self.account_id,
        }
        return {key: value for key, value in members.items() if value is not None}

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> 'Author':
        """
        Read the author of a version.

        :param data: dict[str, str], author in the format of the extension.
        :return: Author, author of the version.
        """
        return cls(
            name=data.get('contactName', ''),
            role=data.get('role', 'author'),
            organization=data.get('organization'),
            email=data.get('emailAddress'),
            account_id=data.get('id'),
        )


@dataclass(frozen=True)
class Version:
    """
    Description of a saved version. The author is None when the application did not give a name.
    """

    id: str
    date: str
    message: str = ''
    author: Author | None = None
    parents: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, version_id: str, data: dict[str, Any]) -> 'Version':
        """
        Read the description of a version.

        :param version_id: string, ID of the version.
        :param data: dict[str, Any], version in the format of the extension.
        :return: Version, description of the version.
        """
        author = data.get('author')
        return cls(
            id=version_id,
            date=data['date'],
            message=data.get('message', ''),
            author=None if author is None else Author.from_dict(author),
            parents=tuple(data.get('parents', ())),
        )
