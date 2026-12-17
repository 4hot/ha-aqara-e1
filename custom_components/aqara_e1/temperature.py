"""Feed the E1 through the MQTT entities discovered by Zigbee2MQTT."""

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from statistics import fmean

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_FALLBACK_DELAY,
    CONF_NUMBER,
    CONF_SELECT,
    CONF_TEMPERATURES,
    DEFAULT_FALLBACK_DELAY,
)

CELSIUS = UnitOfTemperature.CELSIUS
MIN_INTERVAL = timedelta(minutes=1)
REFRESH_INTERVAL = timedelta(minutes=5)


def average(states: Iterable[State | None]) -> tuple[float | None, int]:
    """Average actual, in-range readings, rounding only the final value."""
    readings = []
    for state in states:
        if state is None or state.attributes.get("restored"):
            continue
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if unit not in TemperatureConverter.VALID_UNITS:
            continue
        try:
            value = float(state.state)
        except ValueError:
            continue
        value = TemperatureConverter.converter_factory(unit, CELSIUS)(value)
        if 0 <= value <= 55:
            readings.append(value)
    if not readings:
        return None, 0
    return round(fmean(readings), 1), len(readings)


class RoomTemperature:
    """Track one continuous outage for all the radiators in the room."""

    def __init__(self, entry: ConfigEntry) -> None:
        self.sources = entry.options[CONF_TEMPERATURES]
        self.delay = timedelta(
            minutes=entry.options.get(CONF_FALLBACK_DELAY, DEFAULT_FALLBACK_DELAY)
        )
        self.mean: float | None = None
        self.count = 0
        self.fallback_at: datetime | None = None
        self._states: dict[str, State | None] = {}

    def start(self, hass: HomeAssistant, now: datetime) -> None:
        self._states = {s: hass.states.get(s) for s in self.sources}
        self._calculate(now)

    def observe(self, entity_id: str, state: State | None, now: datetime) -> None:
        """Handle even short recoveries between two successive state changes."""
        self._states[entity_id] = state
        self._calculate(now)

    def _calculate(self, now: datetime) -> None:
        self.mean, self.count = average(self._states.values())
        if self.mean is not None:
            self.fallback_at = None
        elif self.fallback_at is None:
            self.fallback_at = now + self.delay


class TemperatureFeed:
    """Select the temperature source and publish readings for one radiator."""

    def __init__(
        self, hass: HomeAssistant, controls: Mapping[str, str], room: RoomTemperature
    ) -> None:
        self.hass = hass
        self.room = room
        self.select = controls[CONF_SELECT]
        self.number = controls[CONF_NUMBER]
        self._requested: str | None = None
        self._retry_at: datetime | None = None
        self._sent_at: datetime | None = None
        self._sent: float | None = None

    def reset(self) -> None:
        """Re-evaluate immediately when the broker or selector becomes available."""
        self._requested = self._retry_at = self._sent_at = None

    def acknowledge(self, state: State | None) -> bool:
        """Only a report after the command can acknowledge a pending selection."""
        if self._requested and state and state.state == self._requested:
            self._requested = None
            return True
        return False

    async def _select_mode(self, mode: str, now: datetime) -> None:
        # Retry an unconfirmed command at most once a minute. A change of
        # direction (in particular, recovery) always takes effect immediately.
        if self._requested == mode and self._retry_at and now < self._retry_at:
            return
        self._requested = mode
        self._retry_at = now + MIN_INTERVAL
        await self.hass.services.async_call(
            "select",
            "select_option",
            {"option": mode},
            target={"entity_id": self.select},
            blocking=True,
        )

    async def async_update(self, now: datetime) -> None:
        """Use the internal probe after a sustained outage and recover on one reading."""
        source = self.hass.states.get(self.select)
        if (
            not source
            or source.state == STATE_UNAVAILABLE
            or source.attributes.get("restored")
        ):
            self.reset()
            return

        mean = self.room.mean
        if mean is None:
            self._sent_at = None
            if self.room.fallback_at is None or now < self.room.fallback_at:
                return
            # The write-only external number may itself be unavailable.
            if source.state != "internal":
                await self._select_mode("internal", now)
            else:
                self._requested = None
            return

        if source.state != "external" or self._requested is not None:
            # If internal is still in flight, supersede it even when HA still
            # displays external. Never combine selection and an external reading.
            self._sent_at = None
            await self._select_mode("external", now)
            return
        # Z2M's write-only number often stays 'unknown' even after a successful write.
        number = self.hass.states.get(self.number)
        if (
            not number
            or number.state == STATE_UNAVAILABLE
            or number.attributes.get("restored")
        ):
            self._sent_at = None
            return
        if self._sent_at is not None:
            interval = MIN_INTERVAL if mean != self._sent else REFRESH_INTERVAL
            if now - self._sent_at < interval:
                return

        # HA converts this displayed unit back to the native MQTT unit (°C).
        unit = number.attributes.get(ATTR_UNIT_OF_MEASUREMENT, CELSIUS)
        value = TemperatureConverter.converter_factory(CELSIUS, unit)(mean)
        await self.hass.services.async_call(
            "number",
            "set_value",
            {"value": value},
            target={"entity_id": self.number},
            blocking=True,
        )
        self._sent, self._sent_at = mean, now
