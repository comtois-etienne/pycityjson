"""
Metadata and attribute keys of a typed CityJSON. They start with `+`, like the members of a CityJSON extension.
"""

PROJECT_TYPE = 'Project'
OBJECT_TYPES_METADATA_KEY = '+ObjectTypes'
ATTRIBUTE_TYPES_METADATA_KEY = '+AttributeTypes'
UNIT_SETTINGS_METADATA_KEY = '+UnitSettings'
INSTANCE_ATTRIBUTES_KEY = '+instanceAttributes'
# Attribute IDs cannot be empty, so this marker cannot collide with a stored attribute.
GUID_ATTRIBUTE_ID = ''


def attributes_metadata_key(object_type: str) -> str:
    """
    Get the metadata key of the attributes of an object type.

    :param object_type: string, CityObject type, or `Project` for the city itself.
    :return: string, key of the map of attribute names by attribute ID.
    """
    return f'+{object_type}Attributes'
