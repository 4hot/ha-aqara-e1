"""Distinguish a real dial edit from split E1 Away reports."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .discovery import mqtt_sibling

_REPORT_GAP = timedelta(seconds=5)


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


@dataclass
class AwayTransition:
    """One valve's original target and at most one pending report deadline."""

    before: float | None = None
    deadline: datetime | None = None
    dial_from: State | None = None
    early_target: float | None = None

    def reset(self) -> None:
        self.before = self.deadline = self.dial_from = self.early_target = None

    def observe(
        self, hass: HomeAssistant, old: State, new: State, *, expected: bool
    ) -> None:
        """A target can arrive before the preset on entry or after it on exit."""
        preset = new.attributes.get("preset_mode")
        previous = old.attributes.get("temperature")
        target = new.attributes.get("temperature")
        if (
            new.state != "heat"
            or old.state != "heat"
            or preset not in ("manual", "auto", "away")
            or not isinstance(previous, (int, float))
            or not isfinite(previous)
            or not isinstance(target, (int, float))
            or not isfinite(target)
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
            return

        if was_away:
            if (
                self.before is not None
                and target != self.before
                and (target == previous or target == _away_value(hass, new))
            ):
                # Wait for the second half of a split restore. An actual edit
                # or late self-recovery cancels this timer.
                self.deadline = dt_util.utcnow() + _REPORT_GAP
            else:
                self.reset()
            return
        if target == previous:
            return
        self.reset()
        if not expected and target in (
            new.attributes.get("min_temp"),
            _away_value(hass, new),
        ):
            # A reset can report the minimum even if Away is configured higher.
            # Release as an edit only if neither Away nor a reset follows.
            self.before = previous
            self.dial_from = old
            self.deadline = dt_util.utcnow() + _REPORT_GAP
