import base64
import binascii
import re
from datetime import date
from math import isfinite
from typing import Any

from pycityjson.guid import guid
from pycityjson.io import CityParser, CitySerializer
from pycityjson.model import City, CityGeometry, CityObject
from pycityjson.model.city import EXTENSIONS_URL
from pycityjson.model.semantic import CITY_OBJECT_TYPES
from pycityjson.model.vertices import Vertex

from ._legacy import _has_typed_metadata, _move_typed_metadata
from .dimensions import _to_unit, _unit_factor, _unit_setting
from .error import TypedCityError
from .geometry import (
    VertexMode,
    _ensure_origin,
    _place_geometry,
    _read_vertices,
    _refine_scale,
    _write_vertices,
)
from .keys import (
    ATTRIBUTE_ORDERS_KEY,
    ATTRIBUTE_TYPES_KEY,
    ATTRIBUTES_KEY,
    GUID_ATTRIBUTE_ID,
    INSTANCE_ATTRIBUTES_KEY,
    OBJECT_TYPES_KEY,
    PROJECT_TYPE,
    PROJECT_VALUES_KEY,
    TYPING_EXTENSION,
    TYPING_KEY,
    UNIT_SETTINGS_KEY,
)
from .retyped import restore_types
from .units import (
    ATTRIBUTE_TYPES,
    LEGACY_ATTRIBUTE_TYPES,
    NUMERIC_TYPES,
    PRECISION_TYPES,
    STORED_DECIMALS,
    UNIT_OPTIONS,
)
from .untyped import create_untyped_cityjson


def is_typed(city: City) -> bool:
    """
    Check whether a city declares typed attributes.

    :param city: City, typed or regular city.
    :return: bool, True when the city uses the Typing extension, or has the metadata of an older typed file.
    """
    return TYPING_KEY in city.extra_root_properties or _has_typed_metadata(city)


class TypedCity:
    """
    A city whose attributes are declared with a name, a type and a unit.
    The declarations are stored in the root member of the Typing extension, so it can be saved like any other city.
    The typing of older files is moved there from their metadata.
    Every object has a geometry at LoD `origin`: its anchor point, created at the corner of its bounding cube.
    Opening a regular city restores the attributes written by `to_untyped`, and declares the others as Text attributes.
    """

    # Attribute types that can be declared. A subclass can add its own.
    attribute_types: tuple[str, ...] = ATTRIBUTE_TYPES
    # Object types enabled when the city does not list them.
    undeclared_object_types: tuple[str, ...] = ()
    # Attribute IDs that are not GUIDs, accepted when a regular city is converted.
    known_attribute_ids: tuple[str, ...] = ()
    # Metadata keys of older files that cannot be the ID of a project attribute.
    reserved_metadata_keys: tuple[str, ...] = ()

    def __init__(self, city: City | None = None):
        """
        Open a typed or regular city. The city is modified in place.

        :param city: City, city to open, or None to create an empty one.
        """
        self.city: City = city if city is not None else self._new_city()
        if not self.city.metadata:
            self.city.metadata = {}
        _move_typed_metadata(self.city, self.reserved_metadata_keys)
        if not is_typed(self.city):
            self._restore_types()
        self._initialize_typing()
        self._validate_aliases()
        self._initialize_object_types()
        self._migrated_guid_orders: set[str] = self._initialize_attributes()
        self._initialize_units()
        for cityobject in self.city.cityobjects:
            _ensure_origin(cityobject)

    # ---- loading ----

    @staticmethod
    def _new_city() -> City:
        """
        Create the city used when none is given.

        :return: City, empty city without object types.
        """
        city = City()
        city.extra_root_properties[TYPING_KEY] = {OBJECT_TYPES_KEY: []}
        return city

    def _restore_types(self) -> None:
        """
        Convert a regular city written by `to_untyped`. Any other city is left as is.

        :return: None.
        """
        try:
            restore_types(self.city, self.known_attribute_ids)
        except TypedCityError:
            return

    @property
    def typing(self) -> dict[str, Any]:
        """
        Get the root member of the Typing extension.

        :return: dict[str, Any], declarations, unit settings and project values.
        """
        return self.city.extra_root_properties[TYPING_KEY]

    def _initialize_typing(self) -> None:
        """
        Create the missing members of the typing and declare the extension.

        :return: None.
        """
        typing = self.city.extra_root_properties.setdefault(TYPING_KEY, {})
        if not isinstance(typing, dict):
            raise TypedCityError('Invalid typing data')
        for key in (ATTRIBUTES_KEY, ATTRIBUTE_ORDERS_KEY, ATTRIBUTE_TYPES_KEY, UNIT_SETTINGS_KEY, PROJECT_VALUES_KEY):
            if not isinstance(typing.setdefault(key, {}), dict):
                raise TypedCityError(f'Invalid typing data for {key}')
        self.city.declare_extension(TYPING_EXTENSION, f'{EXTENSIONS_URL}/typing.ext.json', '1.0.0')

    def _initialize_object_types(self) -> None:
        """
        Find the enabled object types.

        :return: None.
        """
        declared_types = self.typing.get(OBJECT_TYPES_KEY)
        if OBJECT_TYPES_KEY in self.typing and (
            not isinstance(declared_types, list)
            or not all(isinstance(kind, str) and kind in CITY_OBJECT_TYPES for kind in declared_types)
            or len(set(declared_types)) != len(declared_types)
        ):
            raise TypedCityError('Invalid object type metadata')
        object_types = list(self.undeclared_object_types if declared_types is None else declared_types)
        used_types = {*self.typing[ATTRIBUTES_KEY], *(obj.type for obj in self.city.cityobjects)}
        for kind in CITY_OBJECT_TYPES:
            if kind in used_types and kind not in object_types:
                if declared_types is not None:
                    raise TypedCityError(f'Undeclared object type {kind}')
                object_types.append(kind)
        self.typing[OBJECT_TYPES_KEY] = object_types

    def _initialize_attributes(self) -> set[str]:
        """
        Load the attribute declarations and declare the attributes that are not.

        :return: set[str], object types whose order did not contain the GUID.
        """
        saved_orders = self._pop_saved_orders()
        self._validate_definitions()
        for attribute_id in self.attribute_definitions(PROJECT_TYPE):
            self.typing[PROJECT_VALUES_KEY].setdefault(attribute_id, '')
        for object_type in self.object_types():
            for obj in self.objects(object_type):
                self._declare_object_attributes(obj)
        return self._initialize_orders(saved_orders, {})

    def _pop_saved_orders(self) -> dict[str, Any]:
        """
        Take out the attribute orders while the attributes are loaded.

        :return: dict[str, Any], saved orders by object type.
        """
        saved_orders = self.typing[ATTRIBUTE_ORDERS_KEY]
        self.typing[ATTRIBUTE_ORDERS_KEY] = {}
        return saved_orders

    def _validate_definitions(self) -> set[str]:
        """
        Check that every attribute has a name and an ID used once in the city.

        :return: set[str], attribute IDs in use.
        """
        seen: set[str] = set()
        for kind in self.attribute_classes():
            schema = self.typing[ATTRIBUTES_KEY].setdefault(kind, {})
            if not isinstance(schema, dict):
                raise TypedCityError(f'Invalid attribute schema for {kind}')
            for attribute_id, name in schema.items():
                if (
                    not isinstance(attribute_id, str) or not attribute_id
                    or not isinstance(name, str) or not name.strip()
                ):
                    raise TypedCityError(f'Invalid attribute for {kind}')
                if attribute_id in seen or attribute_id == INSTANCE_ATTRIBUTES_KEY:
                    raise TypedCityError(f'Attribute ID {attribute_id} is used by multiple classes')
                seen.add(attribute_id)
        self._validate_instance_definitions(seen)
        return seen

    def _validate_instance_definitions(self, seen: set[str]) -> None:
        """
        Check the instance attributes of every object.

        :param seen: set[str], attribute IDs in use, completed with those of the instance attributes.
        :return: None.
        """
        for obj in self.city.cityobjects:
            for attribute_id, name in self.instance_definitions(obj).items():
                if (
                    not isinstance(attribute_id, str) or not attribute_id
                    or attribute_id == INSTANCE_ATTRIBUTES_KEY or attribute_id in seen
                ):
                    raise TypedCityError(f'Conflicting instance attribute ID {attribute_id}')
                self._check_attribute_name(name)
                seen.add(attribute_id)

    def _declare_object_attributes(self, cityobject: CityObject) -> None:
        """
        Declare the attributes that an object holds by name, and store their values by attribute ID.

        :param cityobject: CityObject, object of an enabled type.
        :return: None.
        """
        object_type = cityobject.type
        instance_ids = self.instance_definitions(cityobject)
        for key, value in list(cityobject.attributes.items()):
            if (
                key != INSTANCE_ATTRIBUTES_KEY
                and key not in instance_ids
                and key not in self.attribute_definitions(object_type)
            ):
                attribute_id = self._attribute_id_by_name(object_type, key)
                if attribute_id in cityobject.attributes:
                    raise TypedCityError(f'Conflicting values for attribute {key}')
                cityobject.attributes[attribute_id] = value
                del cityobject.attributes[key]

    def _initialize_orders(self, saved_orders: dict[str, Any], primary: dict[str, str | None]) -> set[str]:
        """
        Restore the saved attribute orders and create the missing ones.

        :param saved_orders: dict[str, Any], saved orders by object type.
        :param primary: dict[str, str | None], attribute to put first in a created order, by object type.
        :return: set[str], object types whose order did not contain the GUID.
        """
        migrated_guid_orders: set[str] = set()
        for object_type in self.attribute_classes():
            attribute_id = primary.get(object_type)
            if object_type in saved_orders:
                order = saved_orders[object_type]
                if object_type != PROJECT_TYPE and isinstance(order, list) and GUID_ATTRIBUTE_ID not in order:
                    order = [*order, GUID_ATTRIBUTE_ID]
                    migrated_guid_orders.add(object_type)
                self._validate_attribute_order(object_type, order)
                order = list(order)
            else:
                order = list(self.attribute_definitions(object_type))
                if attribute_id is not None:
                    order.remove(attribute_id)
                    order.insert(0, attribute_id)
                if object_type != PROJECT_TYPE:
                    order.append(GUID_ATTRIBUTE_ID)
                    migrated_guid_orders.add(object_type)
            self.typing[ATTRIBUTE_ORDERS_KEY][object_type] = order
        return migrated_guid_orders

    # ---- object types, types and units ----

    def object_types(self) -> list[str]:
        """
        List the enabled CityObject types.

        :return: list[str], enabled types.
        """
        return list(self.typing[OBJECT_TYPES_KEY])

    def attribute_classes(self) -> list[str]:
        """
        List what can have attributes: the city itself, named `Project`, and the enabled CityObject types.

        :return: list[str], `Project` and the enabled types.
        """
        return [PROJECT_TYPE, *self.object_types()]

    def _validate_aliases(self) -> None:
        """
        Check the aliases of the object types.

        :return: None.
        """
        try:
            self.city.object_type_aliases()
        except ValueError as error:
            raise TypedCityError(str(error)) from error

    def set_object_type_alias(self, object_type: str, alias: str) -> None:
        """
        Name an object type. An alias cannot be the name of another object type, or the alias of another one.

        :param object_type: string, enabled CityObject type, or `Project` for the city itself.
        :param alias: string, alias, or an empty string to remove it.
        :return: None.
        """
        if object_type not in self.attribute_classes():
            raise TypedCityError('Invalid object type for alias')
        try:
            self.city.set_object_type_alias(object_type, alias.strip() if isinstance(alias, str) else alias)
        except ValueError as error:
            raise TypedCityError(str(error)) from error

    def _initialize_units(self) -> None:
        """
        Validate the attribute types and the unit settings.

        :return: None.
        """
        types = self.typing[ATTRIBUTE_TYPES_KEY]
        settings = self.typing[UNIT_SETTINGS_KEY]
        if not all(
            isinstance(key, str) and key and isinstance(value, str)
            and value in (*self.attribute_types, *LEGACY_ATTRIBUTE_TYPES)
            for key, value in types.items()
        ):
            raise TypedCityError('Invalid attribute type metadata')
        for key, value in types.items():
            types[key] = LEGACY_ATTRIBUTE_TYPES.get(value, value)
        known_ids = {key for kind in self.attribute_classes() for key in self.attribute_definitions(kind)}
        known_ids.update(key for obj in self.city.cityobjects for key in self.instance_definitions(obj))
        if not set(types).issubset(known_ids):
            raise TypedCityError('Attribute type metadata refers to an unknown attribute')
        for kind, setting in settings.items():
            self._validate_unit_setting(kind, setting)

    @staticmethod
    def _validate_unit_setting(kind: str, setting: object) -> None:
        """
        Validate a unit and precision setting for an attribute type.

        :param kind: attribute type.
        :param setting: unit and precision settings.
        :return: None.
        """
        if kind not in (*PRECISION_TYPES, 'Date') or not isinstance(setting, dict):
            raise TypedCityError('Invalid unit setting')
        places = setting.get('decimalPlaces')
        if (set(setting) != {'system', 'unit', 'decimalPlaces', 'fullPrecision', 'currency'}
                or not isinstance(places, int) or isinstance(places, bool) or not 0 <= places <= 15
                or not isinstance(setting['fullPrecision'], bool)
                or not isinstance(setting['currency'], str) or len(setting['currency']) > 3):
            raise TypedCityError('Invalid unit setting')
        options = UNIT_OPTIONS.get(kind)
        if options:
            if setting['system'] not in options or setting['unit'] not in options[setting['system']]:
                raise TypedCityError('Invalid measurement unit')
        elif setting['system'] != '' or setting['unit'] != '':
            raise TypedCityError('This attribute type has no measurement unit')

    def set_unit_setting(self, kind: str, setting: dict) -> None:
        """
        Save the display settings for an attribute type.

        :param kind: attribute type.
        :param setting: unit and precision settings.
        :return: None.
        """
        self._validate_unit_setting(kind, setting)
        self.typing[UNIT_SETTINGS_KEY][kind] = dict(setting)

    def _attribute_type(self, attribute_id: str) -> str:
        """
        Return an attribute's type, defaulting legacy attributes to Text.

        :param attribute_id: attribute identifier.
        :return: attribute type.
        """
        return self.typing[ATTRIBUTE_TYPES_KEY].get(attribute_id, 'Text')

    def _set_new_attribute_type(self, attribute_id: str, kind: str) -> None:
        """
        Record an attribute's immutable type.

        :param attribute_id: attribute identifier.
        :param kind: attribute type.
        :return: None.
        """
        if not isinstance(kind, str) or kind not in self.attribute_types:
            raise TypedCityError('Invalid attribute type')
        existing = self.typing[ATTRIBUTE_TYPES_KEY].get(attribute_id)
        if existing is not None and existing != kind:
            raise TypedCityError('Attribute type cannot be changed')
        self.typing[ATTRIBUTE_TYPES_KEY][attribute_id] = kind

    def _validate_typed_value(self, kind: str, value: Any) -> None:
        """
        Validate typed attribute values.

        :param kind: attribute type.
        :param value: value to validate.
        :return: None.
        """
        if value == '':
            return
        if kind == 'Object Reference':
            if not isinstance(value, str) or self.city.cityobjects.get_by_uuid(value) is None:
                raise TypedCityError('Object Reference attributes require an existing object GUID')
        elif kind == 'Integer':
            if isinstance(value, bool) or not re.fullmatch(r'-?\d+', str(value)):
                raise TypedCityError('Integer attributes require a whole number')
        elif kind in NUMERIC_TYPES:
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                raise TypedCityError('Numeric attributes require a number')
            try:
                number = float(value)
            except (ValueError, OverflowError) as error:
                raise TypedCityError('Numeric attributes require a number') from error
            if not isfinite(number):
                raise TypedCityError('Numeric attributes require a finite number')
        elif kind == 'Date':
            if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                raise TypedCityError('Date attributes require a date in YYYY-MM-DD format')
            try:
                date.fromisoformat(value)
            except ValueError as error:
                raise TypedCityError('Date attributes require a valid date') from error
        elif kind == 'Image':
            if not isinstance(value, str):
                raise TypedCityError('Image attributes require base64 text')
            try:
                base64.b64decode(value, validate=True)
            except (ValueError, binascii.Error) as error:
                raise TypedCityError('Image attributes require base64 text') from error

    def _stored_value(self, kind: str, value: Any) -> Any:
        """
        Validate a value and round measurements to the stored precision.

        :param kind: attribute type.
        :param value: value to store, in base units.
        :return: value to store; types without measurement units are unchanged.
        """
        self._validate_typed_value(kind, value)
        if value == '' or kind not in NUMERIC_TYPES or kind not in UNIT_OPTIONS:
            return value
        number = float(value)
        rounded = round(number, STORED_DECIMALS) + 0.0
        if rounded == number:
            return value
        return str(rounded).removesuffix('.0') if isinstance(value, str) else rounded

    def add_object_type(self, object_type: str) -> None:
        """
        Enable a CityObject type.

        :param object_type: string, CityObject type to enable.
        :return: None.
        """
        if object_type not in CITY_OBJECT_TYPES:
            raise TypedCityError(f'Invalid CityObject type {object_type}')
        if object_type in self.object_types():
            raise TypedCityError(f'CityObject type {object_type} already exists')
        self.typing[OBJECT_TYPES_KEY].append(object_type)
        self.typing[ATTRIBUTES_KEY][object_type] = {}
        self.typing[ATTRIBUTE_ORDERS_KEY][object_type] = [GUID_ATTRIBUTE_ID]

    def remove_object_type(self, object_type: str) -> None:
        """
        Disable a CityObject type that has no objects, and delete its attributes and its alias.

        :param object_type: string, enabled CityObject type.
        :return: None.
        """
        if object_type not in self.object_types():
            raise TypedCityError(f'Invalid object type {object_type}')
        if self.objects(object_type):
            raise TypedCityError(f'Cannot remove {object_type} while objects of that type exist')
        for attribute_id in self.attribute_definitions(object_type):
            self.typing[ATTRIBUTE_TYPES_KEY].pop(attribute_id, None)
        self.set_object_type_alias(object_type, '')
        self.typing[OBJECT_TYPES_KEY].remove(object_type)
        del self.typing[ATTRIBUTES_KEY][object_type]
        del self.typing[ATTRIBUTE_ORDERS_KEY][object_type]

    # ---- type and project attributes ----

    def attribute_definitions(self, object_type: str) -> dict[str, str]:
        """
        Get the attributes of an object type.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :return: dict[str, str], attribute names by attribute ID.
        """
        if object_type not in self.attribute_classes():
            raise TypedCityError(f'Invalid attribute class {object_type}')
        return self.typing[ATTRIBUTES_KEY][object_type]

    def name_attribute(self, object_type: str) -> str | None:
        """
        Get the attribute that names the objects of a type: the first one in the order.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :return: str | None, attribute ID, or None without attributes.
        """
        order = self.attribute_order(object_type)
        return next((attribute_id for attribute_id in order if attribute_id != GUID_ATTRIBUTE_ID), None)

    def attribute_order(self, object_type: str) -> list[str]:
        """
        Get the order of the attributes. The GUID of the objects is an empty string.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :return: list[str], attribute IDs in order.
        """
        if object_type not in self.attribute_classes():
            raise TypedCityError(f'Invalid attribute class {object_type}')
        return self.typing[ATTRIBUTE_ORDERS_KEY][object_type]

    def _validate_attribute_order(self, object_type: str, order: Any) -> None:
        """
        Check that an order contains every attribute once.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :param order: Any, attribute IDs in order.
        :return: None.
        """
        if object_type not in self.attribute_classes():
            raise TypedCityError(f'Invalid attribute class {object_type}')
        expected = set(self.attribute_definitions(object_type))
        if object_type != PROJECT_TYPE:
            expected.add(GUID_ATTRIBUTE_ID)
        if (
            not isinstance(order, list)
            or not all(isinstance(attribute_id, str) for attribute_id in order)
            or len(order) != len(expected)
            or len(set(order)) != len(order)
            or set(order) != expected
        ):
            raise TypedCityError(f'Invalid attribute order for {object_type}')

    def set_attribute_order(self, object_type: str, order: list[str]) -> None:
        """
        Reorder the attributes of an object type.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :param order: list[str], every attribute ID in order.
        :return: None.
        """
        if object_type != PROJECT_TYPE and isinstance(order, list) and GUID_ATTRIBUTE_ID not in order:
            order = list(order)
            position = self.attribute_order(object_type).index(GUID_ATTRIBUTE_ID)
            order.insert(min(position, len(order)), GUID_ATTRIBUTE_ID)
        self._validate_attribute_order(object_type, order)
        self.typing[ATTRIBUTE_ORDERS_KEY][object_type] = list(order)

    def _add_attribute(self, object_type: str, name: str) -> str:
        """
        Declare an attribute without a type or values.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :param name: string, name of the attribute.
        :return: str, ID of the attribute.
        """
        name = self._check_attribute_name(name)
        attribute_id = self.generate_attribute_ids(1)[0]
        self.attribute_definitions(object_type)[attribute_id] = name
        order = self.typing[ATTRIBUTE_ORDERS_KEY].get(object_type)
        if order is not None:
            # The first attribute goes before the GUID so that it names the objects.
            order.insert(0 if order == [GUID_ATTRIBUTE_ID] else len(order), attribute_id)
        return attribute_id

    def generate_attribute_ids(self, count: int, excluded: list[str] | None = None) -> list[str]:
        """
        Generate attribute IDs that the city does not use.

        :param count: integer, number of IDs.
        :param excluded: list[str] | None, other IDs to avoid.
        :return: list[str], new attribute IDs.
        """
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise TypedCityError('Invalid attribute ID count')
        if excluded is not None and (
            not isinstance(excluded, list) or not all(isinstance(item, str) for item in excluded)
        ):
            raise TypedCityError('Invalid excluded attribute IDs')
        used: set[str] = set()
        for kind in self.attribute_classes():
            used.update(self.attribute_definitions(kind))
        for obj in self.city.cityobjects:
            used.update(obj.attributes)
            used.update(self.instance_definitions(obj))
        used.update(excluded or [])
        used.add(INSTANCE_ATTRIBUTES_KEY)
        result = []
        while len(result) < count:
            attribute_id = guid()
            if attribute_id not in used:
                used.add(attribute_id)
                result.append(attribute_id)
        return result

    def _attribute_id_by_name(self, object_type: str, name: str) -> str:
        """
        Find an attribute by name, or declare it.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :param name: string, name of the attribute.
        :return: str, ID of the attribute.
        """
        name = self._check_attribute_name(name)
        matches = [key for key, value in self.attribute_definitions(object_type).items() if value == name]
        if len(matches) > 1:
            raise TypedCityError(f'Ambiguous attribute {name}')
        return matches[0] if matches else self._add_attribute(object_type, name)

    def _require_attribute(self, object_type: str, attribute_id: str) -> None:
        """
        Check that an object type has an attribute.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :param attribute_id: string, ID of the attribute.
        :return: None.
        """
        if attribute_id not in self.attribute_definitions(object_type):
            raise TypedCityError(f'Attribute {attribute_id} not found', 404)

    def add_project_attribute(self, name: str, value: Any = '', attribute_type: str = 'Text') -> str:
        """
        Add an attribute to the city itself.

        :param name: string, name of the attribute.
        :param value: Any, value in base units.
        :param attribute_type: string, one of the attribute types.
        :return: str, ID of the attribute.
        """
        if attribute_type not in self.attribute_types:
            raise TypedCityError('Invalid attribute type')
        value = self._stored_value(attribute_type, value)
        attribute_id = self._add_attribute(PROJECT_TYPE, name)
        self._set_new_attribute_type(attribute_id, attribute_type)
        self.typing[PROJECT_VALUES_KEY][attribute_id] = value
        return attribute_id

    def set_project_attribute(self, attribute_id: str, value: Any) -> None:
        """
        Set the value of an attribute of the city.

        :param attribute_id: string, ID of the attribute.
        :param value: Any, value in base units.
        :return: None.
        """
        self._require_attribute(PROJECT_TYPE, attribute_id)
        self.typing[PROJECT_VALUES_KEY][attribute_id] = self._stored_value(self._attribute_type(attribute_id), value)

    def get_project_attribute(self, attribute_id: str) -> Any:
        """
        Get the value of an attribute of the city.

        :param attribute_id: string, ID of the attribute.
        :return: Any, value in base units.
        """
        self._require_attribute(PROJECT_TYPE, attribute_id)
        return self.typing[PROJECT_VALUES_KEY][attribute_id]

    def remove_project_attribute(self, attribute_id: str) -> None:
        """
        Delete an attribute of the city and its value.

        :param attribute_id: string, ID of the attribute.
        :return: None.
        """
        self._require_attribute(PROJECT_TYPE, attribute_id)
        del self.attribute_definitions(PROJECT_TYPE)[attribute_id]
        del self.typing[PROJECT_VALUES_KEY][attribute_id]
        self.typing[ATTRIBUTE_TYPES_KEY].pop(attribute_id, None)
        self.attribute_order(PROJECT_TYPE).remove(attribute_id)

    def rename_attribute(self, object_type: str, attribute_id: str, new_name: str) -> None:
        """
        Rename an attribute. Its ID and values do not change.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :param attribute_id: string, ID of the attribute.
        :param new_name: string, new name.
        :return: None.
        """
        self._require_attribute(object_type, attribute_id)
        self.attribute_definitions(object_type)[attribute_id] = self._check_attribute_name(new_name)

    def add_type_attribute(self, object_type: str, name: str, value: Any = '', attribute_type: str = 'Text') -> str:
        """
        Add an attribute to every object of a type.

        :param object_type: string, enabled CityObject type.
        :param name: string, name of the attribute.
        :param value: Any, value given to the existing objects, in base units.
        :param attribute_type: string, one of the attribute types.
        :return: str, ID of the attribute.
        """
        if object_type not in self.object_types():
            raise TypedCityError('Invalid object type')
        if attribute_type not in self.attribute_types:
            raise TypedCityError('Invalid attribute type')
        value = self._stored_value(attribute_type, value)
        attribute_id = self._add_attribute(object_type, name)
        self._set_new_attribute_type(attribute_id, attribute_type)
        for obj in self.objects(object_type):
            obj.set_attribute(attribute_id, value)
        return attribute_id

    def remove_type_attribute(self, object_type: str, attribute_id: str) -> None:
        """
        Delete an attribute of an object type and its values.

        :param object_type: string, enabled CityObject type.
        :param attribute_id: string, ID of the attribute.
        :return: None.
        """
        if object_type not in self.object_types():
            raise TypedCityError('Invalid object type')
        self._require_attribute(object_type, attribute_id)
        schema = self.attribute_definitions(object_type)
        del schema[attribute_id]
        self.typing[ATTRIBUTE_TYPES_KEY].pop(attribute_id, None)
        self.attribute_order(object_type).remove(attribute_id)
        for obj in self.objects(object_type):
            obj.attributes.pop(attribute_id, None)

    # ---- objects ----

    def add_cityobject(
        self, cityobject: CityObject, attributes: dict[str, Any] | None = None, instance_attributes: list | None = None,
    ) -> CityObject:
        """
        Add an object with its attributes. Type attributes without a value are empty.
        Attributes that the object already holds by name are declared. An object without anchor point gets one.

        :param cityobject: CityObject, new object of an enabled type.
        :param attributes: dict[str, Any] | None, values in base units by attribute ID.
        :param instance_attributes: list | None, attributes with an `id`, a `name`, a `value` and a `type`.
        :return: CityObject, added object.
        """
        if cityobject.type not in self.object_types():
            raise TypedCityError('Unsupported object type')
        instances = self._validate_instance_attributes(instance_attributes if instance_attributes is not None else [])
        for key, value in (attributes or {}).items():
            self._require_attribute(cityobject.type, key)
            cityobject.set_attribute(key, self._stored_value(self._attribute_type(key), value))
        self._declare_object_attributes(cityobject)
        for key in self.attribute_definitions(cityobject.type):
            if key not in cityobject.attributes:
                cityobject.set_attribute(key, '')
        self._assign_instance_attributes(cityobject, instances)
        _ensure_origin(cityobject)
        self.city.cityobjects.add_cityobject(cityobject)
        return cityobject

    def remove_cityobject(self, uuid: str) -> None:
        """
        Remove an object and the types of its instance attributes. Its parents and children are not changed.

        :param uuid: string, GUID of the object.
        :return: None.
        """
        self._forget_instance_types(self.get(uuid))
        self.city.cityobjects.remove_cityobject(uuid)

    def add_instance_attribute(self, uuid: str, name: str, value: Any = '', attribute_type: str = 'Text') -> str:
        """
        Add an attribute to one object.

        :param uuid: string, GUID of the object.
        :param name: string, name of the attribute.
        :param value: Any, value in base units.
        :param attribute_type: string, one of the attribute types.
        :return: str, ID of the attribute.
        """
        cityobject = self.get(uuid)
        attribute_id = self.generate_attribute_ids(1)[0]
        attributes = [
            {'id': key, 'name': label, 'value': cityobject.attributes.get(key, '')}
            for key, label in self.instance_definitions(cityobject).items()
        ]
        new_attribute = {'id': attribute_id, 'name': name, 'value': value, 'type': attribute_type}
        self.set_instance_attributes(uuid, [*attributes, new_attribute])
        return attribute_id

    def get(self, uuid: str, type: str | None = None) -> CityObject:
        """
        Get an object by GUID.

        :param uuid: string, GUID of the object.
        :param type: str | None, CityObject type that the object must have.
        :return: CityObject, object found.
        """
        cityobject = self.city.cityobjects.get_by_uuid(uuid)
        if cityobject is None or (type is not None and cityobject.type != type):
            raise TypedCityError(f'Object {uuid} not found', 404)
        return cityobject

    def objects(self, object_type: str) -> list[CityObject]:
        """
        List the objects of a type.

        :param object_type: string, CityObject type or alias.
        :return: list[CityObject], objects of this type.
        """
        return self.city.get_by_type(object_type)

    # ---- values and instance attributes ----

    @staticmethod
    def _check_attribute_name(name: Any) -> str:
        """
        Check an attribute name and remove the spaces around it.

        :param name: Any, name to check.
        :return: str, name to store.
        """
        if not isinstance(name, str) or not name.strip():
            raise TypedCityError('Attribute name must be a non-empty string')
        name = name.strip()
        return name

    @staticmethod
    def instance_definitions(cityobject: CityObject) -> dict[str, str]:
        """
        Get the attributes that only one object has.

        :param cityobject: CityObject, object to read.
        :return: dict[str, str], attribute names by attribute ID.
        """
        definitions = cityobject.attributes.get(INSTANCE_ATTRIBUTES_KEY, {})
        if not isinstance(definitions, dict):
            raise TypedCityError('Invalid instance attribute schema')
        return definitions

    def _forget_instance_types(self, cityobject: CityObject) -> None:
        """
        Remove the types of the instance attributes of a deleted object.

        :param cityobject: object being removed.
        :return: None.
        """
        for attribute_id in self.instance_definitions(cityobject):
            self.typing[ATTRIBUTE_TYPES_KEY].pop(attribute_id, None)

    def _validate_instance_attributes(self, attributes: list, cityobject: CityObject | None = None) -> list[dict]:
        """
        Check the instance attributes given to an object.

        :param attributes: list, attributes with an `id`, a `name`, a `value` and a `type`.
        :param cityobject: CityObject | None, object that receives them, or None for a new object.
        :return: list[dict], attributes with the value to store.
        """
        if not isinstance(attributes, list):
            raise TypedCityError('Invalid instance attributes')
        existing = self.instance_definitions(cityobject) if cityobject is not None else {}
        used: set[str] = set()
        for kind in self.attribute_classes():
            used.update(self.attribute_definitions(kind))
        for obj in self.city.cityobjects:
            used.update(obj.attributes)
            used.update(self.instance_definitions(obj))
        used.add(INSTANCE_ATTRIBUTES_KEY)
        result = []
        seen: set[str] = set()
        for attribute in attributes:
            if not isinstance(attribute, dict):
                raise TypedCityError('Invalid instance attribute')
            attribute_id = attribute.get('id')
            if not isinstance(attribute_id, str) or not attribute_id or attribute_id in seen:
                raise TypedCityError('Invalid or duplicate instance attribute ID')
            if attribute_id in used and attribute_id not in existing:
                raise TypedCityError(f'Attribute ID {attribute_id} is already in use')
            name = self._check_attribute_name(attribute.get('name'))
            if attribute_id in existing and name == existing[attribute_id].strip():
                name = existing[attribute_id]
            if 'value' not in attribute:
                raise TypedCityError('Instance attribute value is missing')
            kind = attribute.get('type', self._attribute_type(attribute_id))
            if not isinstance(kind, str) or kind not in self.attribute_types:
                raise TypedCityError('Invalid attribute type')
            if attribute_id in existing and kind != self._attribute_type(attribute_id):
                raise TypedCityError('Attribute type cannot be changed')
            value = self._stored_value(kind, attribute['value'])
            seen.add(attribute_id)
            result.append({'id': attribute_id, 'name': name, 'value': value, 'type': kind})
        return result

    def _assign_instance_attributes(self, cityobject: CityObject, attributes: list[dict]) -> None:
        """
        Replace the instance attributes of an object.

        :param cityobject: CityObject, object to change.
        :param attributes: list[dict], validated attributes.
        :return: None.
        """
        removed = set(self.instance_definitions(cityobject)) - {item['id'] for item in attributes}
        for attribute_id in removed:
            cityobject.attributes.pop(attribute_id, None)
            self.typing[ATTRIBUTE_TYPES_KEY].pop(attribute_id, None)
        if attributes:
            cityobject.attributes[INSTANCE_ATTRIBUTES_KEY] = {item['id']: item['name'] for item in attributes}
            for item in attributes:
                self._set_new_attribute_type(item['id'], item['type'])
                cityobject.set_attribute(item['id'], item['value'])
        else:
            cityobject.attributes.pop(INSTANCE_ATTRIBUTES_KEY, None)

    def set_instance_attributes(self, uuid: str, attributes: list) -> CityObject:
        """
        Replace the instance attributes of an object. Those left out are deleted.

        :param uuid: string, GUID of the object.
        :param attributes: list, attributes with an `id`, a `name`, a `value` and a `type`.
        :return: CityObject, changed object.
        """
        cityobject = self.get(uuid)
        if cityobject.type not in self.object_types():
            raise TypedCityError('Unsupported object type')
        instances = self._validate_instance_attributes(attributes, cityobject)
        self._assign_instance_attributes(cityobject, instances)
        return cityobject

    def set_attribute(self, uuid: str, attribute_id: str, value: Any) -> CityObject:
        """
        Set the value of a type or instance attribute of an object.

        :param uuid: string, GUID of the object.
        :param attribute_id: string, ID of the attribute.
        :param value: Any, value in base units.
        :return: CityObject, changed object.
        """
        cityobject = self.get(uuid)
        if attribute_id not in self.instance_definitions(cityobject):
            self._require_attribute(cityobject.type, attribute_id)
        cityobject.set_attribute(attribute_id, self._stored_value(self._attribute_type(attribute_id), value))
        return cityobject

    def remove_attribute(self, uuid: str, attribute_id: str) -> CityObject:
        """
        Delete the value of a type attribute from one object.

        :param uuid: string, GUID of the object.
        :param attribute_id: string, ID of the attribute.
        :return: CityObject, changed object.
        """
        cityobject = self.get(uuid)
        self._require_attribute(cityobject.type, attribute_id)
        if attribute_id == self.name_attribute(cityobject.type):
            raise TypedCityError('The name attribute cannot be removed')
        if attribute_id not in cityobject.attributes:
            raise TypedCityError(f'Attribute {attribute_id} not found', 404)
        del cityobject.attributes[attribute_id]
        return cityobject

    # ---- dimensions in the unit of the project ----

    def _unit_settings(self) -> dict[str, Any]:
        """
        Get the unit settings of the city.

        :return: dict[str, Any], settings by attribute type.
        """
        return self.typing[UNIT_SETTINGS_KEY]

    def unit(self, kind: str) -> str:
        """
        Get the unit of the project for an attribute type.

        :param kind: string, attribute type.
        :return: str, unit such as `mm`, or an empty string for a type without units.
        """
        if kind not in self.attribute_types:
            raise TypedCityError('Invalid attribute type')
        return _unit_setting(kind, self._unit_settings())['unit']

    def get_dimension(self, uuid: str | None, attribute_id: str) -> Any:
        """
        Get the value of an attribute in the unit of the project.

        :param uuid: str | None, GUID of the object, or None for a project attribute.
        :param attribute_id: string, ID of the attribute.
        :return: Any, value in the unit of the project. Values without a unit are returned as stored.
        """
        if uuid is None:
            value = self.get_project_attribute(attribute_id)
        else:
            cityobject = self.get(uuid)
            if attribute_id not in self.instance_definitions(cityobject):
                self._require_attribute(cityobject.type, attribute_id)
            value = cityobject.attributes.get(attribute_id, '')
        kind = self._attribute_type(attribute_id)
        if value in ('', None) or _unit_factor(kind, self._unit_settings()) == 1:
            return value
        return _to_unit(float(value), kind, self._unit_settings())

    def set_dimension(self, uuid: str | None, attribute_id: str, value: Any) -> None:
        """
        Set the value of an attribute in the unit of the project. It is stored in base units.

        :param uuid: str | None, GUID of the object, or None for a project attribute.
        :param attribute_id: string, ID of the attribute.
        :param value: Any, value in the unit of the project.
        :return: None.
        """
        kind = self._attribute_type(attribute_id)
        factor = _unit_factor(kind, self._unit_settings())
        if factor != 1 and value != '':
            self._validate_typed_value(kind, value)
            value = float(value) * factor
        if uuid is None:
            self.set_project_attribute(attribute_id, value)
        else:
            self.set_attribute(uuid, attribute_id, value)

    # ---- anchor point and vertices, in the Length unit of the project ----

    def _to_meters(self, vertices: list[Vertex]) -> list[Vertex]:
        """
        Convert coordinates to meters.

        :param vertices: list[Vertex], coordinates in the Length unit of the project.
        :return: list[Vertex], coordinates in meters.
        """
        if not all(len(vertex) == 3 for vertex in vertices):
            raise TypedCityError('A vertex requires three coordinates')
        for value in (value for vertex in vertices for value in vertex):
            self._validate_typed_value('Length', value)
            if not isinstance(value, (int, float)):
                raise TypedCityError('Coordinates require numbers')
        factor = _unit_factor('Length', self._unit_settings())
        return [[float(self._stored_value('Length', value * factor)) for value in vertex] for vertex in vertices]

    def _from_meters(self, vertices: list[Vertex]) -> list[Vertex]:
        """
        Convert coordinates to the Length unit of the project.

        :param vertices: list[Vertex], coordinates in meters.
        :return: list[Vertex], coordinates in the unit of the project.
        """
        return [[_to_unit(value, 'Length', self._unit_settings()) for value in vertex] for vertex in vertices]

    def get_origin(self, uuid: str) -> Vertex:
        """
        Get the anchor point of an object.

        :param uuid: string, GUID of the object.
        :return: Vertex, absolute coordinates in the Length unit of the project.
        """
        return self._from_meters([_ensure_origin(self.get(uuid))])[0]

    def set_origin(self, uuid: str, vertex: Vertex, move_geometries: bool = True) -> None:
        """
        Move the anchor point of an object.

        :param uuid: string, GUID of the object.
        :param vertex: Vertex, absolute coordinates in the Length unit of the project.
        :param move_geometries: bool, move the geometries with the anchor point, or leave them in place.
        :return: None.
        """
        cityobject = self.get(uuid)
        (vertex,) = self._to_meters([vertex])
        _ensure_origin(cityobject)
        cityobject.set_origin(vertex, move_geometries)
        _refine_scale(self.city, cityobject.get_vertices(flatten=True) + [vertex])

    def add_geometry(self, uuid: str, geometry: CityGeometry, mode: VertexMode = 'relative') -> None:
        """
        Add a copy of a geometry to an object.

        :param uuid: string, GUID of the object.
        :param geometry: CityGeometry, geometry in the Length unit of the project.
        :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
        :return: None.
        """
        cityobject = self.get(uuid)
        placed = _place_geometry(cityobject, geometry, _unit_factor('Length', self._unit_settings()), mode)
        _refine_scale(self.city, placed.get_vertices(flatten=True))
        cityobject.add_geometry(placed)
        cityobject.set_geographical_extent()

    def get_vertices(self, uuid: str, lod: str | None = None, mode: VertexMode = 'relative') -> list[Vertex]:
        """
        Get the distinct vertices of an object, without its anchor point.

        :param uuid: string, GUID of the object.
        :param lod: str | None, level of detail to read, or None for all the geometries.
        :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
        :return: list[Vertex], coordinates in the Length unit of the project.
        """
        return self._from_meters(_read_vertices(self.get(uuid), lod, mode))

    def set_vertices(
        self, uuid: str, vertices: list[Vertex], lod: str | None = None, mode: VertexMode = 'relative',
    ) -> None:
        """
        Replace the distinct vertices of an object. The faces that share a vertex stay connected.

        :param uuid: string, GUID of the object.
        :param vertices: list[Vertex], coordinates in the Length unit of the project, in the order of `get_vertices`.
        :param lod: str | None, level of detail to change, or None for all the geometries.
        :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
        :return: None.
        """
        self._change_vertices(uuid, dict(enumerate(vertices)), lod, mode, len(vertices))

    def set_vertex(
        self, uuid: str, index: int, vertex: Vertex, lod: str | None = None, mode: VertexMode = 'relative',
    ) -> None:
        """
        Move one vertex of an object. The faces that share it stay connected.

        :param uuid: string, GUID of the object.
        :param index: integer, position of the vertex in `get_vertices`.
        :param vertex: Vertex, coordinates in the Length unit of the project.
        :param lod: str | None, level of detail to change, or None for all the geometries.
        :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
        :return: None.
        """
        self._change_vertices(uuid, {index: vertex}, lod, mode)

    def _change_vertices(
        self, uuid: str, changes: dict[int, Vertex], lod: str | None, mode: VertexMode, count: int | None = None,
    ) -> None:
        """
        Move vertices of an object, and leave the others as stored.

        :param uuid: string, GUID of the object.
        :param changes: dict[int, Vertex], coordinates in the unit of the project by position in `get_vertices`.
        :param lod: str | None, level of detail to change, or None for all the geometries.
        :param mode: VertexMode, `relative` to the anchor point of the object, or `absolute`.
        :param count: int | None, number of vertices that the object must have, or None to accept any.
        :return: None.
        """
        cityobject = self.get(uuid)
        total = len(_read_vertices(cityobject, lod, mode))
        if count is not None and count != total:
            raise TypedCityError(f'Expected {total} vertices, got {count}')
        if not all(0 <= index < total for index in changes):
            raise TypedCityError('Vertex not found', 404)
        meters = dict(zip(changes, self._to_meters(list(changes.values()))))
        _write_vertices(cityobject, meters, lod, mode)
        _refine_scale(self.city, cityobject.get_vertices(flatten=True))

    # ---- serialization ----

    def to_cityjson(self) -> dict[str, Any]:
        """
        Serialize the city with its typed attributes.

        :return: dict, CityJSON document.
        """
        return CitySerializer(self.city).serialize()

    @classmethod
    def from_cityjson(cls, data: dict[str, Any]) -> 'TypedCity':
        """
        Open a typed or regular CityJSON document.

        :param data: dict, CityJSON document.
        :return: TypedCity, typed city.
        """
        if not isinstance(data, dict) or data.get('type') != 'CityJSON':
            raise TypedCityError('Not a CityJSON document')
        try:
            city = CityParser(data).parse()
        except Exception as error:
            raise TypedCityError(f'Invalid CityJSON: {error}') from error
        return cls(city)

    def to_untyped(self) -> City:
        """
        Convert to a regular city, whose attributes are named `name (ID)` and hold values with their unit.
        See `create_untyped_cityjson` for what is left out, such as the anchor points. The typed city is not modified.

        :return: City, separate regular city.
        """
        return CityParser(create_untyped_cityjson(self.city)).parse()

    @classmethod
    def from_untyped(cls, city: City, attribute_types: dict[str, str] | None = None) -> 'TypedCity':
        """
        Convert a regular city written by `to_untyped`, or raise an error when it does not have this format.
        Types are read from the values. The city is modified in place.

        :param city: City, regular city whose attributes are named `name (ID)`.
        :param attribute_types: dict[str, str] | None, types by attribute ID, instead of those read from the values.
        :return: TypedCity, typed city.
        """
        if is_typed(city):
            raise TypedCityError('The city is already typed')
        if not city.metadata:
            city.metadata = {}
        restore_types(city, cls.known_attribute_ids, attribute_types)
        typed = cls(city)
        typed._validate_values()
        return typed

    def _validate_values(self) -> None:
        """
        Check that every value matches the type of its attribute.

        :return: None.
        """
        sources = [self.typing[PROJECT_VALUES_KEY], *(obj.attributes for obj in self.city.cityobjects)]
        for attribute_id, kind in self.typing[ATTRIBUTE_TYPES_KEY].items():
            for source in sources:
                if source.get(attribute_id) is not None:
                    self._validate_typed_value(kind, source[attribute_id])
