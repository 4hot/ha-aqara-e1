"""Isolate one radiator while its E1 is resetting or reporting a valve fault."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .discovery import mqtt_sibling

_SETTLE = timedelta(seconds=30)
_SETTLING = HassKey[dict[str, datetime]](f"{DOMAIN}.settling")
_FAULT = {"setup": "on", "calibrated": "off", "valve_alarm": "on"}
_SIGNALS = {
    **dict.fromkeys(_FAULT, "binary_sensor"),
    "power_outage_count": "sensor",
    "calibrate": "button",
    "button_calibrate": "button",
}


def calibration_state(hass: HomeAssistant, climate: str) -> str:
    """Distinguish an optional, absent sensor from a lost calibration report."""
    registry = er.async_get(hass)
    name = mqtt_sibling(
        registry, registry.async_get(climate), "binary_sensor", "calibrated"
    )
    if not name:
        return "missing"
    state = hass.states.get(name)
    if not state or state.state == "unavailable":
        return "unavailable"
    if state.attributes.get("restored") or state.attributes.get("assumed_state"):
        return "unknown"
    return state.state if state.state in ("on", "off") else "unknown"


def ready_for_handoff(hass: HomeAssistant, climate: str) -> bool:
    """Recheck optional E1 signals even after the room's guard has unloaded."""
    registry = er.async_get(hass)
    item = registry.async_get(climate)
    if (
        item
        and (until := hass.data.get(_SETTLING, {}).get(item.id))
        and dt_util.utcnow() < until
    ):
        return False
    for key, fault in _FAULT.items():
        name = mqtt_sibling(registry, item, "binary_sensor", key)
        if not name:
            continue
        # A registered diagnostic that went offline cannot clear a fault.
        state = hass.states.get(name)
        if (
            not state
            or state.attributes.get("restored")
            or state.attributes.get("assumed_state")
            or state.state not in ("on", "off")
            or state.state == fault
        ):
            return False
    return True


@dataclass(frozen=True)
class GuardPause:
    """Diagnostic evidence only. A reload must not restart a settling timer."""

    faults: frozenset[str]
    until: datetime | None


class ValveGuard:
    """Track optional diagnostics by MQTT identity, even after late discovery."""

    def __init__(self, hass: HomeAssistant, climate: str) -> None:
        self.hass = hass
        self.climate = climate
        self._registry = er.async_get(hass)
        self._watch: dict[str, str] = {}
        self._unsubscribe: Callable[[], None] | None = None
        self._faults: set[str] = set()
        self._counter: int | None = None
        self.until: datetime | None = None

    def snapshot(self) -> GuardPause | None:
        if self.active:
            return GuardPause(frozenset(self._faults), self.until)
        return None

    def start(
        self, changed: Callable[[str], None], pause: GuardPause | None = None
    ) -> Callable[[], None]:
        self._changed = changed
        if pause:
            self._faults.update(pause.faults)
            self.until = pause.until
            if self.active:
                changed(self.climate)
        self._bind()
        cancel = self.hass.bus.async_listen(
            er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_changed
        )

        @callback
        def stop() -> None:
            cancel()
            if self._unsubscribe:
                self._unsubscribe()
            # A known fault can clear between unload and the first probe
            # request. Even an immediate clear needs a full settling period.
            if self._faults:
                now = dt_util.utcnow()
                self._remember_deadline(now, now + _SETTLE)

        return stop

    @callback
    def _registry_changed(self, event) -> None:
        data = event.data
        name = data["entity_id"]
        if name not in self._watch and data.get("old_entity_id") not in self._watch:
            item = self._registry.async_get(name)
            climate = self._registry.async_get(self.climate)
            if not item or not climate or item.device_id != climate.device_id:
                return
        self._bind()

    def _bind(self) -> None:
        climate = self._registry.async_get(self.climate)
        watch = {
            name: key
            for key, domain in _SIGNALS.items()
            if (name := mqtt_sibling(self._registry, climate, domain, key))
        }
        if self._watch == watch and not self._faults.difference(watch.values()):
            return
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        self._watch = watch
        if watch:
            self._unsubscribe = async_track_state_change_event(
                self.hass, list(watch), self._reported
            )
        # An explicitly removed/disabled diagnostic can no longer clear itself.
        if self._faults.difference(watch.values()):
            self._faults.intersection_update(watch.values())
            self.hold()
        self._read()

    @callback
    def _reported(self, event) -> None:
        name = event.data["entity_id"]
        if key := self._watch.get(name):
            self._sample(name, key, event.data.get("new_state"))

    def _read(self) -> None:
        for name, key in self._watch.items():
            self._sample(name, key, self.hass.states.get(name))

    def _sample(self, name: str, key: str, state: State | None) -> None:
        if not state or state.attributes.get("restored"):
            return
        climate = self._registry.async_get(self.climate)
        if mqtt_sibling(self._registry, climate, _SIGNALS[key], key) != name:
            return
        value = state.state
        if key in _FAULT:
            # Unknown or unavailable is not evidence that an alarm has cleared.
            if value not in ("on", "off"):
                return
            if value == _FAULT[key]:
                if key not in self._faults:
                    self._faults.add(key)
                    self._changed(self.climate)
            elif key in self._faults and not state.attributes.get("assumed_state"):
                self._faults.remove(key)
                self.hold()
        elif key == "power_outage_count":
            try:
                count = int(value)
            except ValueError:
                return
            if count < 0:
                return
            previous, self._counter = self._counter, count
            if previous is not None and count != previous:
                self.hold()
        else:
            # A button restores its last press on HA startup. Use the actual
            # timestamp, never the time at which HA restored the entity.
            try:
                pressed = dt_util.parse_datetime(value)
            except ValueError:
                return
            if pressed and pressed.tzinfo and pressed <= dt_util.utcnow():
                self.hold(pressed)

    def hold(self, start: datetime | None = None) -> None:
        now = dt_util.utcnow()
        until = (start or now) + _SETTLE
        if until > now and (self.until is None or until > self.until):
            self.until = until
            self._remember_deadline(now, until)
            self._changed(self.climate)

    def _remember_deadline(self, now: datetime, until: datetime) -> None:
        """Carry the deadline across unload without retaining listeners or guards."""
        if item := self._registry.async_get(self.climate):
            current = self.hass.data.get(_SETTLING, {})
            self.hass.data[_SETTLING] = {
                key: end for key, end in current.items() if end > now
            }
            self.hass.data[_SETTLING][item.id] = max(current.get(item.id, until), until)

    def can_restore(self) -> bool:
        """A missing or stale registered diagnostic must not authorize heating."""
        return not self.blocked() and ready_for_handoff(self.hass, self.climate)

    def blocked(self) -> bool:
        """Check live states too: a command can run before a queued callback."""
        self._read()
        return self.active

    @property
    def fault(self) -> str | None:
        """Expose the highest-priority *confirmed* diagnostic without polling."""
        for key in ("valve_alarm", "setup", "calibrated"):
            if key in self._faults:
                return "uncalibrated" if key == "calibrated" else key
        return None

    @property
    def active(self) -> bool:
        """Report the current pause without processing events from the UI."""
        return bool(self._faults or (self.until and dt_util.utcnow() < self.until))
