"""
Conversion of the typed files that kept their declarations in `metadata`, before the Typing extension.
"""

from typing import Any

from pycityjson.model import City
from pycityjson.model.semantic import CITY_OBJECT_TYPES

from .error import TypedCityError
from .keys import (
    ATTRIBUTE_ORDERS_KEY,
    ATTRIBUTE_TYPES_KEY,
    ATTRIBUTES_KEY,
    OBJECT_TYPES_KEY,
    PROJECT_TYPE,
    PROJECT_VALUES_KEY,
    TYPING_KEY,
    UNIT_SETTINGS_KEY,
)

_METADATA_KEYS = {
    '+ObjectTypes': OBJECT_TYPES_KEY,
    '+AttributeTypes': ATTRIBUTE_TYPES_KEY,
    '+UnitSettings': UNIT_SETTINGS_KEY,
}
_ATTRIBUTES_METADATA_KEYS = {kind: f'+{kind}Attributes' for kind in (PROJECT_TYPE, *CITY_OBJECT_TYPES)}
_ORDER_METADATA_KEYS = {kind: f'{key}Order' for kind, key in _ATTRIBUTES_METADATA_KEYS.items()}
# A project attribute can have the name of a standard member as ID. This member stays in the metadata.
_STANDARD_METADATA_KEYS = (
    'geographicalExtent', 'identifier', 'pointOfContact', 'referenceDate', 'referenceSystem', 'title',
)


def _has_typed_metadata(city: City) -> bool:
    """
    Check whether the metadata of a city declares typed attributes.

    :param city: City, city to read.
    :return: bool, True for a typed file written before the Typing extension.
    """
    metadata = city.metadata or {}
    return any(key in metadata for key in _ATTRIBUTES_METADATA_KEYS.values())


def _pop_project_values(metadata: dict[str, Any], definitions: Any, reserved: tuple[str, ...]) -> dict[str, Any]:
    """
    Take the values of the project attributes out of the metadata.

    :param metadata: dict[str, Any], metadata of the city.
    :param definitions: Any, names of the project attributes by attribute ID.
    :param reserved: tuple[str, ...], other metadata keys that cannot be an attribute ID.
    :return: dict[str, Any], values by attribute ID.
    """
    if not isinstance(definitions, dict):
        raise TypedCityError(f'Invalid attribute schema for {PROJECT_TYPE}')
    keys = {*_METADATA_KEYS, *_ATTRIBUTES_METADATA_KEYS.values(), *_ORDER_METADATA_KEYS.values(), *reserved}
    for attribute_id in definitions:
        if attribute_id in keys:
            raise TypedCityError(f'Attribute ID {attribute_id} conflicts with attribute metadata')
    return {
        key: metadata[key] if key in _STANDARD_METADATA_KEYS else metadata.pop(key)
        for key in definitions if key in metadata
    }


def _move_typed_metadata(city: City, reserved: tuple[str, ...] = ()) -> None:
    """
    Move the typing of an older file from the metadata to the root member of the Typing extension.

    :param city: City, city to change. One that already uses the extension is left as is.
    :param reserved: tuple[str, ...], other metadata keys that cannot be the ID of a project attribute.
    :return: None.
    """
    metadata = city.metadata
    if TYPING_KEY in city.extra_root_properties or not any(
        key in metadata for key in (*_METADATA_KEYS, *_ATTRIBUTES_METADATA_KEYS.values())
    ):
        return
    values = _pop_project_values(metadata, metadata.get(_ATTRIBUTES_METADATA_KEYS[PROJECT_TYPE], {}), reserved)
    city.extra_root_properties[TYPING_KEY] = {
        **{key: metadata.pop(old) for old, key in _METADATA_KEYS.items() if old in metadata},
        ATTRIBUTES_KEY: {kind: metadata.pop(key) for kind, key in _ATTRIBUTES_METADATA_KEYS.items() if key in metadata},
        ATTRIBUTE_ORDERS_KEY: {kind: metadata.pop(key) for kind, key in _ORDER_METADATA_KEYS.items() if key in metadata},
        PROJECT_VALUES_KEY: values,
    }
