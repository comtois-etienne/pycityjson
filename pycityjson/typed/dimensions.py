from typing import Any

from .units import DISPLAY_DIGITS, NUMERIC_TYPES, UNIT_OPTIONS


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


def _unit_factor(kind: str, settings: dict[str, Any]) -> float:
    """
    Get the factor that converts a value in the unit of the project to base units.

    :param kind: string, attribute type.
    :param settings: dict[str, Any], unit settings of the city by attribute type.
    :return: float, factor, or 1 for a type without units.
    """
    if kind not in NUMERIC_TYPES or kind not in UNIT_OPTIONS:
        return 1
    setting = _unit_setting(kind, settings)
    return UNIT_OPTIONS[kind][setting['system']][setting['unit']]


def _to_unit(number: float, kind: str, settings: dict[str, Any]) -> float:
    """
    Convert a stored measurement to the unit of the project.

    :param number: float, measurement in base units.
    :param kind: string, attribute type.
    :param settings: dict[str, Any], unit settings of the city by attribute type.
    :return: float, measurement in the unit of the project, without floating-point noise.
    """
    factor = _unit_factor(kind, settings)
    return number if factor == 1 else float(f'{number / factor:.{DISPLAY_DIGITS}g}')
