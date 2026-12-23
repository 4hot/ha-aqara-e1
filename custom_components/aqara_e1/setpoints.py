"""Translate E1 setpoints between HA display units without a broad tolerance."""

from collections.abc import Mapping
from math import isfinite

from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureConverter

_C = UnitOfTemperature.CELSIUS
_F = UnitOfTemperature.FAHRENHEIT


def target_unit(value: float) -> str:
    """E1 targets occupy disjoint ranges, including older unlabelled snapshots."""
    return _F if 41 <= value <= 86 else _C


def convert_target(value: float, to_unit: str, unit: str | None = None) -> float:
    """Recover a setpoint on the native half-degree grid when returning to °C."""
    source = unit or target_unit(value)
    if source == to_unit:
        return value
    converted = TemperatureConverter.converter_factory(source, to_unit)(value)
    return round(converted * 2) / 2 if to_unit == _C else round(converted, 1)


def matches_target(reported: object, requested: float) -> bool:
    """Recognize HA's rounded climate report, including a cached pre-switch state."""
    if type(reported) not in (int, float) or not isfinite(reported):
        return False
    unit = target_unit(reported)
    target = convert_target(requested, unit)
    if reported == target:
        return True
    if unit != _F:
        return False
    # HA display_temp returns int for whole degrees and float for halves.
    # A fractional precision must not mask a neighbouring manual setpoint.
    if type(reported) is int:
        return reported == round(target)
    return reported == round(target * 2) / 2


def restored_target(value: float, to_unit: str) -> float:
    """Return a saved E1 target in the units expected by climate.set_temperature."""
    if to_unit == _F and target_unit(value) == _F:
        # HA converts a service argument to Celsius without snapping to the
        # E1 step. Sending a rounded 70 °F directly would request 21.111… °C.
        # Choose the nearest half degree when two steps display identically.
        # Leave other manual edits alone unless HA could report this value
        # for that step. This also preserves precise values such as 72.5 °F.
        native = convert_target(value, _C)
        if matches_target(value, native):
            return convert_target(native, _F)
    return convert_target(value, to_unit)


def within_limits(attrs: Mapping, target: float) -> bool:
    """Compare in the scale of the climate capabilities, which HA may cache."""
    low = attrs.get("min_temp", -float("inf"))
    high = attrs.get("max_temp", float("inf"))
    # E1 min and max can still be in the old units after a live HA change.
    # Convert the bounds, not the command. Do not widen a customized range.
    if 5 <= low <= high <= 30 or 41 <= low <= high <= 86:
        unit = target_unit(low)
        if unit != target_unit(target):
            convert = TemperatureConverter.converter_factory(unit, target_unit(target))
            low, high = round(convert(low), 1), round(convert(high), 1)
    return low <= target <= high
