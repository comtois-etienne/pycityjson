import copy
import math
import re
from collections.abc import Callable
from typing import Any

from pycityjson.io import CitySerializer
from pycityjson.model import City, CityGeometry, GeometryPrimitive

from .error import TypedCityError
from .keys import (
    ATTRIBUTE_TYPES_METADATA_KEY,
    INSTANCE_ATTRIBUTES_KEY,
    PROJECT_TYPE,
    UNIT_SETTINGS_METADATA_KEY,
    attributes_metadata_key,
)
from .units import DISPLAY_DIGITS, NUMERIC_TYPES, UNIT_OPTIONS

# Values and their attribute types by attribute ID.
ComputedValues = dict[str, tuple[Any, str]]


def _clean(value: Any) -> Any:
    """
    Remove the keys starting with `+` and refuse embedded images.

    :param value: Any, JSON value.
    :return: Any, copy of the value.
    """
    if isinstance(value, str) and re.search(r'data:image/[^;,\s]+(?:;[^,\s]*)?,', value, re.IGNORECASE):
        raise TypedCityError('The project contains an embedded image outside an image attribute.')
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items() if not key.startswith('+')}
    return value


def _unit_setting(kind: str, settings: dict[str, Any]) -> dict[str, Any]:
    """
    Get the unit used to write the values of an attribute type.

    :param kind: string, attribute type.
    :param settings: dict[str, Any], unit settings of the city by attribute type.
    :return: dict[str, Any], setting with its `system`, `unit` and `currency`.
    """
    systems = UNIT_OPTIONS.get(kind, {})
    system = next(iter(systems), '')
    units = systems.get(system, {})
    unit = 'mm' if kind == 'Length' and 'mm' in units else next(iter(units), '')
    setting = settings.get(kind, {'system': system, 'unit': unit, 'currency': '$' if kind == 'Currency' else ''})
    if kind == 'Cost per Area':
        return {**setting, 'currency': _unit_setting('Currency', settings)['currency']}
    return setting


def _format_value(value: Any, kind: str, settings: dict[str, Any]) -> Any:
    """
    Write a measurement or an amount with its unit. Other values are unchanged.

    :param value: Any, value in base units.
    :param kind: string, attribute type.
    :param settings: dict[str, Any], unit settings of the city by attribute type.
    :return: Any, text such as `1200 mm`, or the value.
    """
    if kind not in NUMERIC_TYPES or (kind not in UNIT_OPTIONS and kind != 'Currency') or value in ('', None):
        return value
    setting = _unit_setting(kind, settings)
    factor = UNIT_OPTIONS[kind][setting['system']][setting['unit']] if kind in UNIT_OPTIONS else 1
    number = float(value) / factor
    if not math.isfinite(number):
        raise TypedCityError(f'Cannot export non-finite {kind} value.')
    if factor != 1:
        number = float(f'{number:.{DISPLAY_DIGITS}g}')
    text = str(number).removesuffix('.0')
    suffix = setting['currency'] if kind == 'Currency' else setting['unit']
    if kind == 'Cost per Area':
        suffix = f"{setting['currency']}{setting['unit'].replace('²', '2')}"
    return f'{text} {suffix}' if suffix else text


def _attributes(
    source: dict[str, Any], definitions: dict[str, str], types: dict[str, str], settings: dict[str, Any],
    computed: ComputedValues,
) -> dict[str, Any]:
    """
    Convert typed attributes to regular attributes.

    :param source: dict[str, Any], values in base units by attribute ID.
    :param definitions: dict[str, str], attribute names by attribute ID.
    :param types: dict[str, str], attribute types by attribute ID.
    :param settings: dict[str, Any], unit settings of the city by attribute type.
    :param computed: ComputedValues, values and types that replace the stored ones.
    :return: dict[str, Any], values with their unit by `name (ID)`.
    """
    result: dict[str, Any] = {}
    for attribute_id, value in source.items():
        if attribute_id.startswith('+') or types.get(attribute_id) == 'Image':
            continue
        name = definitions.get(attribute_id)
        if name is not None and (not isinstance(name, str) or name.startswith('+')):
            raise TypedCityError(f'Invalid raw attribute name for {attribute_id}.')
        key = f'{name} ({attribute_id})' if name is not None else attribute_id
        if key in result:
            raise TypedCityError(f'Raw attribute name collision: {key}')
        value, kind = computed.get(attribute_id, (value, types.get(attribute_id, 'Text')))
        result[key] = _format_value(value, kind, settings)
    return result


def _remove_images(city: City, skip_geometry: Callable[[CityGeometry], bool] | None) -> None:
    """
    Remove the textures of a city, and the geometries that must not be converted.

    :param city: City, city to change.
    :param skip_geometry: Callable | None, returns True for a geometry to leave out.
    :return: None.
    """
    for cityobject in city.cityobjects:
        geometries = []
        for geometry in cityobject.geometries:
            if skip_geometry is not None and skip_geometry(geometry):
                continue
            if isinstance(geometry, GeometryPrimitive):
                geometry.texture = None
            geometries.append(geometry)
        cityobject.geometries = geometries
    for geometry in city.geometry_templates.geometries:
        geometry.texture = None
    city.textures = []
    city.texture_vertices = []
    city.default_theme_texture = None


def create_untyped_cityjson(
    city: City,
    computed_values: dict[str | None, ComputedValues] | None = None,
    skip_geometry: Callable[[CityGeometry], bool] | None = None,
) -> dict[str, Any]:
    """
    Convert a typed city to a regular CityJSON document.
    Attributes are named `name (ID)` and measurements are written with their unit.
    Image attributes, textures and every member starting with `+` are left out.

    :param city: City, typed city, which is not modified.
    :param computed_values: dict | None, values and types that replace the stored ones,
        by object GUID (None for the city) and attribute ID.
    :param skip_geometry: Callable | None, returns True for a geometry to leave out.
    :return: dict[str, Any], regular CityJSON document.
    """
    raw = copy.deepcopy(city)
    metadata = raw.metadata
    types = metadata.get(ATTRIBUTE_TYPES_METADATA_KEY, {})
    settings = metadata.get(UNIT_SETTINGS_METADATA_KEY, {})
    computed_values = computed_values or {}
    for cityobject in raw.cityobjects:
        if cityobject.uuid().startswith('+'):
            raise TypedCityError(f'Cannot export CityObject ID beginning with +: {cityobject.uuid()}')
        definitions = {
            **metadata.get(attributes_metadata_key(cityobject.type), {}),
            **cityobject.attributes.get(INSTANCE_ATTRIBUTES_KEY, {}),
        }
        computed = computed_values.get(cityobject.uuid(), {})
        cityobject.attributes = _attributes(cityobject.attributes, definitions, types, settings, computed)
    definitions = metadata.get(attributes_metadata_key(PROJECT_TYPE), {})
    raw.metadata = _attributes(metadata, definitions, types, settings, computed_values.get(None, {}))
    _remove_images(raw, skip_geometry)
    return _clean(CitySerializer(raw).serialize(purge_vertices=False))
