"""Distinguish a real dial edit from split E1 Away reports."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .discovery import mqtt_sibling
from .setpoints import matches_target, reported_target, same_target

_REPORT_GAP = timedelta(seconds=5)
# Setup and valve alarms can trail the first frost report by well over 5 s.
MINIMUM_GAP = timedelta(seconds=30)


def _away_value(hass: HomeAssistant, climate: State) -> float | None:
    """Use this E1's preset, falling back to its minimum if discovery is missing."""
    registry = er.async_get(hass)
    entity_id = mqtt_sibling(
        registry,
        registry.async_get(climate.entity_id),
        "number",
        "away_preset_temperature",
    )
    state = hass.states.get(entity_id) if entity_id else None
    if state and not state.attributes.get("restored"):
        try:
            value = float(state.state)
            if isfinite(value):
                return value
        except ValueError:
            pass
    return climate.attributes.get("min_temp")


def _at_away(hass: HomeAssistant, climate: State, target: float) -> bool:
    """A climate may round the precise Away number to whole °F."""
    away = _away_value(hass, climate)
    return away is not None and matches_target(target, away)


@dataclass
class AwayTransition:
    """One valve's original target and at most one pending report deadline."""

    before: float | None = None
    deadline: datetime | None = None
    dial_from: State | None = None
    local_dial: bool = False
    early_target: float | None = None

    def reset(self) -> None:
        self.before = self.deadline = self.dial_from = self.early_target = None
        self.local_dial = False

    def observe(
        self, hass: HomeAssistant, old: State, new: State, *, expected: bool
    ) -> None:
        """A target can arrive before the preset on entry or after it on exit."""
        preset = new.attributes.get("preset_mode")
        previous = reported_target(old.attributes)
        target = reported_target(new.attributes)
        minimum = same_target(target, new.attributes.get("min_temp"))
        # While already Off, keep a sudden minimum only as evidence for
        # a delayed alarm. An Off edit must never turn into a live dial edit.
        if old.state != new.state:
            self.reset()
        if (
            (
                (old.state != "heat" or new.state != "heat")
                and not (old.state == "off" and minimum and preset != "away")
            )
            or preset not in ("manual", "auto", "away")
            or previous is None
            or target is None
        ):
            self.reset()
            return

        was_away = old.attributes.get("preset_mode") == "away"
        if preset == "away":
            # Keep the original value across a quick return to Away.
            if not was_away:
                self.early_target = None
                if self.before is None:
                    self.before = previous
            self.deadline = self.dial_from = None
            self.local_dial = False
            return

        if was_away and (not minimum or self.before is not None):
            if (
                self.before is not None
                and not same_target(target, self.before)
                and (
                    minimum
                    or same_target(target, previous)
                    or _at_away(hass, new, target)
                )
            ):
                # Wait for the second half of a split restore. An actual edit
                # or late self-recovery cancels this timer.
                self.deadline = dt_util.utcnow() + _REPORT_GAP
            else:
                self.reset()
            return
        if same_target(target, previous):
            return
        self.reset()
        if not expected and (minimum or _at_away(hass, new, target)):
            # A reset can report the minimum even if Away is configured higher.
            # Release as an edit only if neither Away nor a reset follows.
            self.before = previous
            self.dial_from = old
            self.deadline = dt_util.utcnow() + (MINIMUM_GAP if minimum else _REPORT_GAP)
