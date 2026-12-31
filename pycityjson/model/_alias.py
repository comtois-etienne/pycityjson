from .semantic import CITY_OBJECT_TYPES

OBJECT_TYPE_ALIAS_KEY = '+ObjectTypeAlias'
OBJECT_TYPE_ALIAS_EXTENSION = 'ObjectTypeAlias'
# Stands for the city itself, which can also have an alias.
PROJECT_TYPE = 'Project'


def _is_object_type(name: object) -> bool:
    """
    Check whether a name is an object type: a CityJSON type, a type added by an extension, or `Project`.

    :param name: object, name to check.
    :return: bool, True for an object type.
    """
    return isinstance(name, str) and (name == PROJECT_TYPE or name in CITY_OBJECT_TYPES or name.startswith('+'))


def _validate_alias(aliases: dict[str, str], object_type: str, alias: object, used_types: set[str]) -> None:
    """
    Check that an alias can only designate one object type. Upper and lower case are not distinguished.

    :param aliases: dict[str, str], aliases by object type.
    :param object_type: string, type that has the alias.
    :param alias: object, alias to check.
    :param used_types: set[str], types of the objects of the city.
    :return: None.
    """
    if not _is_object_type(object_type):
        raise ValueError(f'Invalid object type for alias {object_type}')
    if not isinstance(alias, str) or not alias.strip():
        raise ValueError(f'Invalid object type alias for {object_type}')
    name = alias.strip().casefold()
    for other in {PROJECT_TYPE, *CITY_OBJECT_TYPES, *used_types, *aliases} - {object_type}:
        if other.casefold() == name:
            raise ValueError(f'Alias {alias} is the name of another object type')
        if other in aliases and str(aliases[other]).strip().casefold() == name:
            raise ValueError(f'Alias {alias} is already used by {other}')


def _validate_aliases(aliases: object, used_types: set[str]) -> None:
    """
    Check the aliases stored in a city.

    :param aliases: object, aliases by object type.
    :param used_types: set[str], types of the objects of the city.
    :return: None.
    """
    if not isinstance(aliases, dict):
        raise ValueError('Invalid object type alias data')
    for object_type, alias in aliases.items():
        _validate_alias(aliases, object_type, alias, used_types)
