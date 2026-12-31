import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pycityjson.guid import is_guid
from pycityjson.model import City
from pycityjson.model.semantic import CITY_OBJECT_TYPES

from .error import TypedCityError
from .keys import (
    ATTRIBUTE_TYPES_KEY,
    ATTRIBUTES_KEY,
    INSTANCE_ATTRIBUTES_KEY,
    OBJECT_TYPES_KEY,
    PROJECT_TYPE,
    PROJECT_VALUES_KEY,
    TYPING_KEY,
    UNIT_SETTINGS_KEY,
    typed_attributes,
)
from .units import ATTRIBUTE_TYPES, STORED_DECIMALS, UNIT_OPTIONS
from .untyped import _unit_setting

_KEY = re.compile(r'(.*\S) \(([^()\s]+)\)', re.DOTALL)
_MEASUREMENT = re.compile(r'(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?) (\S+)')
_MEASUREMENT_TYPES = (*(kind for kind in UNIT_OPTIONS if kind != 'Date'), 'Currency')


@dataclass
class _Attribute:
    """An attribute found in a regular city, with the dictionaries that hold its value."""

    name: str
    owner: str
    key: str
    sources: list[dict[str, Any]] = field(default_factory=list)

    def values(self) -> list[Any]:
        """
        List the values that are not empty.

        :return: list[Any], values of the attribute.
        """
        return [source[self.key] for source in self.sources if source[self.key] not in ('', None)]


def _split_key(key: str, known_ids: tuple[str, ...]) -> tuple[str, str] | None:
    """
    Read the name and the ID of an attribute written `name (ID)`.

    :param key: string, key of the attribute.
    :param known_ids: tuple[str, ...], accepted IDs that are not GUIDs.
    :return: tuple[str, str] | None, name and ID, or None for another format.
    """
    match = _KEY.fullmatch(key)
    if match is None or key.startswith('+'):
        return None
    name, attribute_id = match.groups()
    is_id = attribute_id in known_ids or (len(attribute_id) in (22, 36) and is_guid(attribute_id))
    return (name, attribute_id) if is_id else None


def _find_attributes(city: City, known_ids: tuple[str, ...]) -> dict[str, _Attribute]:
    """
    Find the attributes written `name (ID)` in the objects and the metadata.

    :param city: City, regular city.
    :param known_ids: tuple[str, ...], accepted IDs that are not GUIDs.
    :return: dict[str, _Attribute], attributes by ID.
    """
    sources = [(PROJECT_TYPE, city.metadata), *((obj.type, obj.attributes) for obj in city.cityobjects)]
    attributes: dict[str, _Attribute] = {}
    for owner, source in sources:
        for key in source if owner in (PROJECT_TYPE, *CITY_OBJECT_TYPES) else ():
            if (parts := _split_key(key, known_ids)) is None:
                continue
            name, attribute_id = parts
            attribute = attributes.setdefault(attribute_id, _Attribute(name, owner, key))
            if (attribute.name, attribute.owner) != (name, owner):
                raise TypedCityError(f'Attribute ID {attribute_id} has several names or object types')
            if attribute_id in source:
                raise TypedCityError(f'Conflicting values for attribute {key}')
            attribute.sources.append(source)
    return attributes


def _read_unit(suffix: str, kind: str) -> dict[str, str] | None:
    """
    Read the unit written after a value.

    :param suffix: string, text after the number, such as `mm` or `$/m2`.
    :param kind: string, attribute type of the value.
    :return: dict[str, str] | None, `system`, `unit` and `currency`, or None when the type does not use this unit.
    """
    if kind == 'Currency':
        is_label = len(suffix) <= 3 and (
            any(unicodedata.category(character) == 'Sc' for character in suffix) or re.fullmatch('[A-Z]{3}', suffix)
        )
        return {'system': '', 'unit': '', 'currency': suffix} if is_label else None
    for system, units in UNIT_OPTIONS.get(kind, {}).items():
        for unit in units:
            written = unit.replace('²', '2') if kind == 'Cost per Area' else unit
            currency = suffix.removesuffix(written) if kind == 'Cost per Area' else ''
            if suffix.endswith(written) and f'{currency}{written}' == suffix and len(currency) <= 3:
                return {'system': system, 'unit': unit, 'currency': currency}
    return None


def _measurement_type(suffix: str, used_units: dict[str, str]) -> str | None:
    """
    Find the attribute type of a unit. Length and Distance share units: the type written with this unit by default
    is preferred, then the first one that the city does not already write with another unit.

    :param suffix: string, text after the number.
    :param used_units: dict[str, str], units already read, by attribute type.
    :return: str | None, attribute type, or None for an unknown unit.
    """
    kinds = [kind for kind in _MEASUREMENT_TYPES if _read_unit(suffix, kind) is not None]
    kinds.sort(key=lambda kind: _unit_setting(kind, {})['unit'] != suffix)
    return next((kind for kind in kinds if used_units.get(kind, suffix) == suffix), next(iter(kinds), None))


def _is_date(value: Any) -> bool:
    """
    Check whether a value is a date in YYYY-MM-DD format.

    :param value: Any, value to check.
    :return: bool, True for a valid date.
    """
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_number(value: Any, pattern: str) -> bool:
    """
    Check whether a value is a number. Texts such as `007` are not.

    :param value: Any, value to check.
    :param pattern: string, regular expression of the number.
    :return: bool, True for a number.
    """
    return not isinstance(value, bool) and re.fullmatch(pattern, str(value)) is not None


def _infer_type(values: list[Any], object_ids: set[str], used_units: dict[str, str]) -> str:
    """
    Find the attribute type that fits every value.

    :param values: list[Any], values that are not empty.
    :param object_ids: set[str], GUIDs of the objects of the city.
    :param used_units: dict[str, str], units already read, by attribute type.
    :return: str, attribute type, `Text` when no other type fits.
    """
    if not values:
        return 'Text'
    matches = [_MEASUREMENT.fullmatch(value) if isinstance(value, str) else None for value in values]
    suffixes = {match[2] if match else None for match in matches}
    if len(suffixes) == 1 and None not in suffixes:
        return _measurement_type(suffixes.pop(), used_units) or 'Text'
    integer = r'-?(?:0|[1-9]\d*)'
    tests = {
        'Boolean': lambda value: isinstance(value, bool) or value in ('Yes', 'No'),
        'Integer': lambda value: _is_number(value, integer),
        'Number': lambda value: _is_number(value, rf'{integer}(?:\.\d+)?(?:e[+-]?\d+)?'),
        'Date': _is_date,
        'Object Reference': lambda value: isinstance(value, str) and value in object_ids,
        'URL': lambda value: isinstance(value, str) and re.fullmatch(r'https?://\S+', value) is not None,
    }
    for kind, test in tests.items():
        if all(test(value) for value in values):
            return kind
    return 'Multiline Text' if any(isinstance(value, str) and '\n' in value for value in values) else 'Text'


def _restore_value(value: Any, kind: str) -> Any:
    """
    Convert a value written with its unit to base units.

    :param value: Any, value of the regular city.
    :param kind: string, attribute type.
    :return: Any, value to store.
    """
    match = _MEASUREMENT.fullmatch(value) if isinstance(value, str) and kind in _MEASUREMENT_TYPES else None
    unit = _read_unit(match[2], kind) if match else None
    if unit is None:
        return value
    factor = UNIT_OPTIONS[kind][unit['system']][unit['unit']] if kind in UNIT_OPTIONS else 1
    return round(float(match[1]) * factor, STORED_DECIMALS) + 0.0


def _restore_settings(settings: dict[str, Any], kind: str, suffix: str) -> None:
    """
    Keep the unit and the currency of the file when they are not the default ones.

    :param settings: dict[str, Any], unit settings by attribute type, completed.
    :param kind: string, attribute type.
    :param suffix: string, text after the number.
    :return: None.
    """
    if (unit := _read_unit(suffix, kind)) is None:
        return
    if kind == 'Cost per Area':
        currency, unit = unit['currency'], {**unit, 'currency': ''}
        if currency:
            _restore_settings(settings, 'Currency', currency)
    default = {**_unit_setting(kind, {}), 'currency': '$' if kind == 'Currency' else ''}
    if unit != default:
        settings.setdefault(kind, {**unit, 'decimalPlaces': 2, 'fullPrecision': True})


def _choose_types(
    attributes: dict[str, _Attribute], object_ids: set[str], chosen: dict[str, str],
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    Find the type of every attribute and the unit settings of the city.

    :param attributes: dict[str, _Attribute], attributes by ID.
    :param object_ids: set[str], GUIDs of the objects of the city.
    :param chosen: dict[str, str], types given by the caller, by attribute ID.
    :return: tuple[dict[str, str], dict[str, Any]], types by attribute ID, and settings by type.
    """
    types: dict[str, str] = {}
    settings: dict[str, Any] = {}
    used_units: dict[str, str] = {}
    # The chosen types come first, so that the inferred ones take their units into account.
    for attribute_id in sorted(attributes, key=lambda item: item not in chosen):
        values = attributes[attribute_id].values()
        kind = chosen.get(attribute_id) or _infer_type(values, object_ids, used_units)
        types[attribute_id] = kind
        match = _MEASUREMENT.fullmatch(str(values[0])) if values and kind in _MEASUREMENT_TYPES else None
        if match:
            used_units.setdefault(kind, match[2])
            _restore_settings(settings, kind, match[2])
    return types, settings


def _declare(city: City, attribute_id: str, attribute: _Attribute, object_count: int) -> None:
    """
    Declare an attribute. One that only one of several objects has is an instance attribute.

    :param city: City, city to change.
    :param attribute_id: string, ID of the attribute.
    :param attribute: _Attribute, attribute to declare.
    :param object_count: integer, number of objects of the type that has the attribute.
    :return: None.
    """
    if attribute.owner != PROJECT_TYPE and len(attribute.sources) == 1 < object_count:
        definitions = attribute.sources[0].setdefault(INSTANCE_ATTRIBUTES_KEY, {})
    else:
        definitions = typed_attributes(city, attribute.owner)
        for cityobject in city.cityobjects:
            if cityobject.type == attribute.owner and attribute.key not in cityobject.attributes:
                cityobject.attributes[attribute_id] = ''
    definitions[attribute_id] = attribute.name


def _object_types(city: City) -> list[str]:
    """
    List the standard types of the objects of a city.

    :param city: City, city to read.
    :return: list[str], CityObject types.
    """
    used: Iterable[str] = {cityobject.type for cityobject in city.cityobjects}
    return [kind for kind in CITY_OBJECT_TYPES if kind in used]


def restore_types(city: City, known_ids: tuple[str, ...] = (), attribute_types: dict[str, str] | None = None) -> None:
    """
    Convert in place a regular city written by `create_untyped_cityjson` to a typed city.
    Nothing is changed when the city does not have the expected format.

    :param city: City, regular city whose attributes are named `name (ID)`.
    :param known_ids: tuple[str, ...], accepted attribute IDs that are not GUIDs.
    :param attribute_types: dict[str, str] | None, types by attribute ID, instead of those read from the values.
    :return: None.
    """
    chosen = attribute_types or {}
    attributes = _find_attributes(city, known_ids)
    if not attributes:
        raise TypedCityError('The city has no attribute named `name (ID)`')
    if not set(chosen) <= set(attributes) or not set(chosen.values()) <= set(ATTRIBUTE_TYPES):
        raise TypedCityError('Invalid attribute type')
    types, settings = _choose_types(attributes, {obj.uuid() for obj in city.cityobjects}, chosen)
    object_types = _object_types(city)
    counts = {kind: sum(obj.type == kind for obj in city.cityobjects) for kind in object_types}
    project_values: dict[str, Any] = {}
    city.extra_root_properties[TYPING_KEY] = {
        OBJECT_TYPES_KEY: object_types,
        ATTRIBUTES_KEY: {kind: {} for kind in (PROJECT_TYPE, *object_types)},
        ATTRIBUTE_TYPES_KEY: types,
        UNIT_SETTINGS_KEY: settings,
        PROJECT_VALUES_KEY: project_values,
    }
    for attribute_id, attribute in attributes.items():
        _declare(city, attribute_id, attribute, counts.get(attribute.owner, 0))
        for source in attribute.sources:
            target = project_values if attribute.owner == PROJECT_TYPE else source
            target[attribute_id] = _restore_value(source.pop(attribute.key), types[attribute_id])
