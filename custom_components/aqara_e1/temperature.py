"""Feed the E1 through the MQTT entities discovered by Zigbee2MQTT."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import fmean

from homeassistant.components.number import NumberDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_FALLBACK_DELAY,
    CONF_INPUT_BINDINGS,
    CONF_NUMBER,
    CONF_SELECT,
    CONF_TEMPERATURE_MODE,
    CONF_TEMPERATURES,
    DEFAULT_FALLBACK_DELAY,
)
from .discovery import ValveIdentity, trusted_input

CELSIUS = UnitOfTemperature.CELSIUS
MIN_INTERVAL = timedelta(minutes=1)
REFRESH_INTERVAL = timedelta(minutes=5)


def _readings(states: Iterable[State | None]) -> Iterable[tuple[str, float]]:
    """Keep the configured order, skipping unusable or restored values."""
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
            yield state.entity_id, value


def average(states: Iterable[State | None]) -> tuple[float | None, int]:
    """Average actual, in-range readings, rounding only the final value."""
    readings = [value for _, value in _readings(states)]
    if not readings:
        return None, 0
    return round(fmean(readings), 1), len(readings)


class RoomTemperature:
    """Track one continuous outage for all the radiators in the room."""

    def __init__(self, entry: ConfigEntry) -> None:
        self.sources = entry.options[CONF_TEMPERATURES]
        self._bindings = entry.options.get(CONF_INPUT_BINDINGS, {})
        self.mode = entry.options.get(CONF_TEMPERATURE_MODE, "average")
        self.active_source: str | None = None
        self.delay = timedelta(
            minutes=entry.options.get(CONF_FALLBACK_DELAY, DEFAULT_FALLBACK_DELAY)
        )
        self.mean: float | None = None
        self.count = 0
        self.fallback_at: datetime | None = None
        self._states: dict[str, State | None] = {}

    def start(self, hass: HomeAssistant, now: datetime) -> None:
        self._states = {
            s: hass.states.get(s) if trusted_input(hass, self._bindings, s) else None
            for s in self.sources
        }
        self._calculate(now)

    def observe(self, entity_id: str, state: State | None, now: datetime) -> None:
        """Handle even short recoveries between two successive state changes."""
        self._states[entity_id] = state
        self._calculate(now)

    def _calculate(self, now: datetime) -> None:
        if self.mode == "priority":
            # Updating an existing dict key does not change the setup order.
            readings = list(_readings(self._states.values()))
            self.count = len(readings)
            self.active_source = readings[0][0] if readings else None
            self.mean = round(readings[0][1], 1) if readings else None
        else:
            self.mean, self.count = average(self._states.values())
        if self.mean is not None:
            self.fallback_at = None
        elif self.fallback_at is None:
            self.fallback_at = now + self.delay


@dataclass(frozen=True)
class PendingSelection:
    """One E1's unconfirmed sensor request. Keep the original retry windows."""

    recipient: tuple[str, str, str]
    mode: str
    retry_at: datetime
    deadline: datetime | None
    started_unknown: bool


@dataclass(frozen=True)
class ProbeDelay:
    """An acknowledged return to internal does not cancel the probe delay."""

    recipient: tuple[str, str, str]
    until: datetime
    reason: str


class TemperatureFeed:
    """Select the temperature source and publish readings for one radiator."""

    def __init__(
        self,
        hass: HomeAssistant,
        controls: Mapping[str, str],
        room: RoomTemperature,
        identity: ValveIdentity,
    ) -> None:
        self.hass = hass
        self.room = room
        self.identity = identity
        self.policy = "auto"
        self.select = controls[CONF_SELECT]
        self.number = controls[CONF_NUMBER]
        self.pending: PendingSelection | None = None
        self._sent_at: datetime | None = None
        self._sent: float | None = None
        self._sent_source: str | None = None
        self._input_deadline: datetime | None = None
        self._retry_write_at: datetime | None = None
        self.probe: ProbeDelay | None = None
        self._session = 0
        self.status = "disconnected"

    @property
    def fallback_at(self) -> datetime | None:
        """A continuous outage may start with lost readings or a broken input."""
        if self.policy != "auto":
            return None
        return self._input_deadline or self.room.fallback_at

    def _recipient(self) -> tuple[str, str, str] | None:
        item = self.identity.registry.async_get(self.select)
        if item and item.device_id and self.identity.writable(self.select):
            return item.id, item.unique_id, item.device_id
        return None

    @property
    def _requested(self) -> str | None:
        return self.pending.mode if self.pending else None

    @property
    def probe_at(self) -> datetime | None:
        return self.probe.until if self.probe else None

    def cooling_down(self, now: datetime) -> bool:
        return self.probe is not None and now < self.probe.until

    def check_recipient(self) -> None:
        """A renamed selector may inherit its requests. A replacement must not."""
        if not (self.pending or self.probe) or not (recipient := self._recipient()):
            return
        if self.pending and self.pending.recipient != recipient:
            self.pending = None
            self._input_deadline = None
        if self.probe and self.probe.recipient != recipient:
            self.probe = None
            self._input_deadline = None

    def resume_selection(
        self, pending: PendingSelection | None, probe: ProbeDelay | None
    ) -> None:
        """A policy change cannot cancel a command already sent to this E1."""
        recipient = self._recipient()
        if pending and pending.recipient == recipient:
            self.pending = pending
        if probe and probe.recipient == recipient:
            self.probe = probe
        if self.pending:
            self._input_deadline = self.pending.deadline
            if self.pending.mode == "external":
                self.status = "selecting_external"
        elif self.probe:
            self._input_deadline = self.probe.until - REFRESH_INTERVAL

    def reset(self) -> None:
        """Re-send a confirmed reading, but never trust a cached pending selection."""
        self._session += 1
        self._sent_at = self._retry_write_at = None
        # A broker reconnect cannot revoke an in-flight internal request
        # or shorten a failed probe's original five-minute delay.
        self.status = "disconnected"

    def acknowledge(self, old: State | None, state: State | None) -> None:
        """Acknowledge a mode change, never a rename, refresh or availability replay."""
        if (
            self.pending
            and old
            and (
                old.state in ("internal", "external")
                or (old.state == STATE_UNKNOWN and self.pending.started_unknown)
            )
            and not old.attributes.get("restored")
            and not old.attributes.get("assumed_state")
            and state
            and old.state != state.state
            and state.state == self.pending.mode
            and not state.attributes.get("restored")
            and not state.attributes.get("assumed_state")
            and self._recipient() == self.pending.recipient
        ):
            self.pending = None

    def begin_selection(self, mode: str, now: datetime) -> bool:
        """Track feed and protection commands before the service can reply."""
        if not (recipient := self._recipient()):
            return False
        if mode == "external":
            # A select service returning does not prove a new device report.
            if self._requested != mode and self._retry_write_at is None:
                self._input_deadline = now + self.room.delay
            self.status = "selecting_external"
        # Fresh discovery may have no mode yet. A retry or reversal must
        # never turn a known, cached selection into a first report.
        started_unknown = (
            self.pending.started_unknown and self.pending.mode == mode
            if self.pending
            else self.hass.states.is_state(self.select, STATE_UNKNOWN)
        )
        self.pending = PendingSelection(
            recipient,
            mode,
            now + MIN_INTERVAL,
            self._input_deadline,
            started_unknown,
        )
        return True

    async def _select_mode(self, mode: str, now: datetime) -> None:
        # Retry an unconfirmed command at most once a minute. A change of
        # direction (in particular, recovery) always takes effect immediately.
        if self.pending and self.pending.mode == mode and now < self.pending.retry_at:
            if mode == "external" and self.status != "selector_error":
                self.status = "selecting_external"
            return
        if not self.begin_selection(mode, now):
            return
        session = self._session
        try:
            await self.hass.services.async_call(
                "select",
                "select_option",
                {"option": mode},
                target={"entity_id": self.select},
                blocking=True,
            )
        except (HomeAssistantError, TimeoutError):
            if session == self._session:
                self.status = "selector_error"
            raise

    def _input_failed(self, now: datetime, reason: str) -> None:
        self.status = reason
        self._sent_at = None
        self._input_deadline = self.fallback_at or now + self.room.delay

    async def _fallback(self, source: State, now: datetime) -> None:
        self._sent_at = None
        if self.policy == "external":
            # An explicitly pinned external source must not silently change.
            return
        if self.fallback_at is None or now < self.fallback_at:
            return
        if (
            source.state != "internal"
            or self._requested == "external"
            or source.attributes.get("assumed_state")
        ):
            await self._select_mode("internal", now)

    async def _cool_down(self, source: State, now: datetime) -> None:
        """Switch back and wait before another external probe after a failure."""
        if not (recipient := self._recipient()):
            return
        self.probe = ProbeDelay(recipient, now + REFRESH_INTERVAL, self.status)
        self._retry_write_at = None
        await self._fallback(source, now)

    def usable_input(self) -> State | None:
        """Share the exact input validation with per-head selector recovery."""
        # Z2M's write-only number often stays 'unknown' after a successful write.
        # Check it before requesting external, including when a source recovers.
        number = self.hass.states.get(self.number)
        if (
            not self.identity.writable(self.number)
            or not number
            or number.state == STATE_UNAVAILABLE
            or number.attributes.get("restored")
            or number.attributes.get(ATTR_UNIT_OF_MEASUREMENT, CELSIUS)
            not in TemperatureConverter.VALID_UNITS
        ):
            return None
        return number

    async def async_update(self, now: datetime) -> None:
        """A healthy room reading alone does not make this valve writable."""
        if self.policy in ("ignore", "internal"):
            # A fixed internal selector is verified by the settings controller.
            self.status = "ignored" if self.policy == "ignore" else "internal"
            return
        source = self.hass.states.get(self.select)
        if (
            not self.identity.writable(self.select)
            or not source
            or source.state == STATE_UNAVAILABLE
            or source.attributes.get("restored")
        ):
            self.reset()
            self._input_failed(now, "selector_unavailable")
            return

        number = self.usable_input()
        if not number:
            self._retry_write_at = None
            self._input_failed(now, "input_unavailable")
            await self._fallback(source, now)
            return

        mean = self.room.mean
        if mean is None:
            if self.probe is None and self._retry_write_at is None:
                self.status = "no_reading"
            await self._fallback(source, now)
            return

        # Service failures and missing acknowledgments lack a reliable recovery
        # event. Probe periodically instead of flipping modes every minute.
        if self.probe and self.cooling_down(now):
            self.status = self.probe.reason
            await self._fallback(source, now)
            return
        if self._retry_write_at or self._requested == "external":
            if self._input_deadline and now >= self._input_deadline:
                if self._requested == "external" and self.status != "selector_error":
                    self.status = "selector_unconfirmed"
                await self._cool_down(source, now)
                return
            if self._retry_write_at and now < self._retry_write_at:
                return
        else:
            self._input_deadline = None

        if (
            source.state != "external"
            or source.attributes.get("assumed_state")
            or self.pending
        ):
            # If internal is still in flight, supersede it even when HA still
            # displays external. Never combine selection and an external reading.
            self._sent_at = None
            await self._select_mode("external", now)
            return

        active = self.room.active_source
        if self._sent_at is not None and active == self._sent_source:
            interval = MIN_INTERVAL if mean != self._sent else REFRESH_INTERVAL
            if now - self._sent_at < interval:
                return

        # A write-only MQTT number can retain its previous display unit
        # indefinitely. HA interprets temperature commands in the *current*
        # system unit unless the user pinned an entity-specific unit.
        unit = number.attributes.get(ATTR_UNIT_OF_MEASUREMENT, CELSIUS)
        if number.attributes.get(
            ATTR_DEVICE_CLASS
        ) == NumberDeviceClass.TEMPERATURE and unit in (
            CELSIUS,
            UnitOfTemperature.FAHRENHEIT,
        ):
            item = self.identity.registry.async_get(self.number)
            override = (
                item.options.get("number", {}).get(CONF_UNIT_OF_MEASUREMENT)
                if item
                else None
            )
            unit = (
                override
                if override in TemperatureConverter.VALID_UNITS
                else self.hass.config.units.temperature_unit
            )
        value = TemperatureConverter.converter_factory(CELSIUS, unit)(mean)
        session = self._session
        try:
            await self.hass.services.async_call(
                "number",
                "set_value",
                {"value": value},
                target={"entity_id": self.number},
                blocking=True,
            )
        except (HomeAssistantError, TimeoutError):
            if session != self._session:
                raise
            self._input_failed(now, "write_error")
            self._retry_write_at = now + MIN_INTERVAL
            if self.probe is not None:
                self._input_deadline = now
                await self._cool_down(source, now)
            raise
        # A late result from an old broker connection cannot suppress a resend.
        if session != self._session:
            return
        # The service accepted the write. A Zigbee delivery ACK isn't exposed.
        self.status = "sent"
        self._input_deadline = self._retry_write_at = self.probe = None
        self._sent, self._sent_at, self._sent_source = mean, now, active
