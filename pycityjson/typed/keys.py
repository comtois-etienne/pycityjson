"""
Members of a typed CityJSON. The declarations are in the root member of the Typing extension.
"""

from typing import Any

from pycityjson.model import City
from pycityjson.model._alias import PROJECT_TYPE

TYPING_EXTENSION = 'Typing'
TYPING_KEY = '+typing'
OBJECT_TYPES_KEY = 'objectTypes'
ATTRIBUTES_KEY = 'attributes'
ATTRIBUTE_ORDERS_KEY = 'attributeOrders'
ATTRIBUTE_TYPES_KEY = 'attributeTypes'
UNIT_SETTINGS_KEY = 'unitSettings'
PROJECT_VALUES_KEY = 'projectValues'
INSTANCE_ATTRIBUTES_KEY = '+instanceAttributes'
# Attribute IDs cannot be empty, so this marker cannot collide with a stored attribute.
GUID_ATTRIBUTE_ID = ''

__all__ = [
    'ATTRIBUTES_KEY',
    'ATTRIBUTE_ORDERS_KEY',
    'ATTRIBUTE_TYPES_KEY',
    'GUID_ATTRIBUTE_ID',
    'INSTANCE_ATTRIBUTES_KEY',
    'OBJECT_TYPES_KEY',
    'PROJECT_TYPE',
    'PROJECT_VALUES_KEY',
    'TYPING_EXTENSION',
    'TYPING_KEY',
    'UNIT_SETTINGS_KEY',
    'typed_attributes',
    'typing_data',
]


def typing_data(city: City) -> dict[str, Any]:
    """
    Get the typing of a city.

    :param city: City, typed or regular city.
    :return: dict[str, Any], root member of the Typing extension, empty for a regular city.
    """
    return city.extra_root_properties.get(TYPING_KEY, {})


def typed_attributes(city: City, object_type: str) -> dict[str, str]:
    """
    Get the attributes that a city declares for an object type.

    :param city: City, typed or regular city.
    :param object_type: string, CityObject type, or `Project` for the city itself.
    :return: dict[str, str], attribute names by attribute ID, empty for an undeclared type.
    """
    return typing_data(city).get(ATTRIBUTES_KEY, {}).get(object_type, {})
