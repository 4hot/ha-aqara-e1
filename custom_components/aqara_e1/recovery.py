"""Recover per-device E1 settings from confirmed reports, never from their names."""

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_CLIMATE,
    CONF_NUMBER,
    CONF_SCHEDULE,
    CONF_SELECT,
    CONF_WINDOWS,
    DOMAIN,
)
from .discovery import mqtt_sibling
from .guard import ValveGuard, calibration_state
from .mqtt_status import mqtt_connected
from .protection import member_policy, protection_options
from .schedule import PendingSchedule, ValveSchedule, native_state
from .switch_targets import async_targeted_switches, switch_command
from .temperature import PendingSelection, ProbeDelay, TemperatureFeed
from .window_detection import FIELD, PendingOff, WindowOverride
from .windows import PendingChoice, Ventilation

_LOGGER = logging.getLogger(__name__)
_SWITCHES = ("child_lock", "window_detection", "valve_detection", "schedule")


@dataclass(frozen=True)
class _Confirmation:
    """Only an expectation, never an instruction to send a switch command."""

    value: str
    until: datetime
    recipient: tuple[str, str, str, str]


type _Pending = dict[str, _Confirmation]


@dataclass(frozen=True)
class _Reload:
    """Keep automatic detector requests separate from manual switch changes."""

    manual: _Pending
    detector: PendingOff | None
    selection: PendingSelection | None
    probe: ProbeDelay | None
    schedule: PendingSchedule | None
    choice: PendingChoice | None


_RELOAD = HassKey[dict[str, dict[str, _Reload]]](f"{DOMAIN}.switch_confirmations")


def take_confirmations(hass: HomeAssistant, entry_id: str) -> dict[str, _Reload]:
    """Consume once, discarding entries for removed E1s on reload or removal."""
    return hass.data.get(_RELOAD, {}).pop(entry_id, {})


def save_confirmations(
    hass: HomeAssistant,
    entry_id: str,
    valves: Iterable[tuple["ValveRecovery", ValveSchedule, Ventilation]],
) -> None:
    """Retain only live expectations across a room reload in this HA process."""
    now = dt_util.utcnow()
    pending = {}
    for valve, schedule, windows in valves:
        requests = {
            field: request
            for field, request in valve._requests.items()
            if request.until >= now
        }
        detector = valve.detector.pending_off
        if detector and detector[1] < now:
            detector = None
        selection = valve.feed.pending
        probe = valve.feed.probe if valve.feed.cooling_down(now) else None
        replies = schedule.pending_replies(now)
        choice = windows.pending_choice(valve.detector.uid)
        if requests or detector or selection or probe or replies or choice:
            pending[valve.detector.key] = _Reload(
                requests, detector, selection, probe, replies, choice
            )
    if pending:
        hass.data.setdefault(_RELOAD, {})[entry_id] = pending


def recovery_store(hass: HomeAssistant, key: str) -> Store:
    """Use the same stable, non-user-controlled member key as schedule storage."""
    return Store(hass, 1, f"{DOMAIN}.recovery.{key}", atomic_writes=True)


class ValveRecovery:
    """One bounded repair cycle, serialized under this E1's existing command lock."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        key: str,
        uid: str | None,
        climate: str,
        feed: TemperatureFeed,
        online: Callable[[], bool],
    ) -> None:
        self.hass = hass
        self.climate = climate
        self.feed = feed
        self._entry = entry
        self._uid = uid
        self._online = online
        self._store = recovery_store(hass, key)
        self.detector = WindowOverride(hass, key, uid, entry)
        self._id = f"{DOMAIN}_recovery_{key}"
        self._options = protection_options(entry.options)
        self._enabled = self._options["enabled"]
        self.policy = member_policy(entry.options, uid)
        if self._enabled:
            self.feed.policy = self.policy["sensor"]
        self._delay = timedelta(seconds=self._options["delay"])
        self._guard: ValveGuard | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self._controls: dict[str, str] = {}
        self._calibration_sensor: str | None = None
        self._calibration_due: datetime | None = None
        self._memory: dict[str, str] = {}
        self._edits: dict[str, tuple[str, datetime]] = {}
        self._requests: _Pending = {}
        self._renamed: dict[str, State] = {}
        self._issued: set[str] = set()
        self._due: datetime | None = None
        self._attempts: dict[str, int] = {}
        self._retry_at: dict[str, datetime] = {}
        self._failed: set[str] = set()
        self._incident = False
        self._available = False
        self._notice: str | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def guard_settling(self) -> bool:
        """Only expose the existing motor cooldown, without processing events."""
        return bool(
            self._guard and self._guard.until and dt_util.utcnow() < self._guard.until
        )

    async def async_load(self) -> None:
        """A renamed member keeps its own settings. A replacement inherits none."""
        if not self._enabled:
            return
        await self.detector.async_load()
        data = await self._store.async_load()
        if isinstance(data, dict) and self._uid and data.get("uid") == self._uid:
            self._memory = {
                k: data[k] for k in _SWITCHES if data.get(k) in ("on", "off")
            }

    def watch_requests(self, pending: _Reload | None) -> Callable[[], None]:
        """Watch once per valve, including the time spent loading snapshots."""
        if pending:
            self.feed.resume_selection(pending.selection, pending.probe)
            self._requests = pending.manual
            if self.detector.active:
                self.detector.pending_off = pending.detector
        return self.hass.bus.async_listen(
            EVENT_CALL_SERVICE, self._requested, event_filter=switch_command
        )

    def start(self, guard: ValveGuard, wake: Callable[[], None]) -> Callable[[], None]:
        """Resolve optional MQTT siblings on startup and after discovery or renames."""
        self._guard = guard
        self._wake = wake
        self._available = self._live()
        pending, self._requests = self._requests, {}
        self._bind()
        # Initial binding resets a switch's previous requests. Restore only
        # those for the very same controls, keeping the original deadline.
        if pending and self._available:
            now = dt_util.utcnow()
            for field, request in pending.items():
                if (
                    request.until >= now
                    and (name := self._controls.get(field))
                    and self.policy[field] == "remember"
                    and not (field == "schedule" and self._owns_schedule())
                    and self._read(name) in ("on", "off")
                    and self._recipient(name) == request.recipient
                ):
                    self._requests[field] = request
        cancel = self.hass.bus.async_listen(
            er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_changed
        )

        @callback
        def stop() -> None:
            cancel()
            if self._unsubscribe:
                self._unsubscribe()
            if self._notice:
                persistent_notification.async_dismiss(self.hass, self._id)

        return stop

    def _switch(self, field: str) -> str | None:
        registry = self.feed.identity.registry
        return mqtt_sibling(
            registry, registry.async_get(self.climate), "switch", f"switch_{field}"
        )

    @callback
    def _registry_changed(self, event) -> None:
        if event.data["entity_id"].startswith(
            ("switch.", "binary_sensor.")
        ) and self._bind(event.data.get("old_entity_id")):
            self._wake()

    def _resolve(self) -> dict[str, str]:
        return {
            field: entity_id
            for field in _SWITCHES
            if self._enabled
            and self.policy[field] != "ignore"
            and (entity_id := self._switch(field))
        }

    def _bind(self, renamed_from: str | None = None) -> bool:
        controls = self._resolve()
        registry = self.feed.identity.registry
        sensor = (
            mqtt_sibling(
                registry,
                registry.async_get(self.climate),
                "binary_sensor",
                "calibrated",
            )
            if self._options["calibration_alerts"]
            else None
        )
        if controls == self._controls and sensor == self._calibration_sensor:
            return False
        if sensor != self._calibration_sensor:
            self._calibration_due = None
            self._calibration_sensor = sensor
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        for field in _SWITCHES:
            name = controls.get(field)
            old = self._controls.get(field)
            if name == old:
                continue
            if (
                field == FIELD
                and name
                and old == renamed_from
                and self.detector.expecting_off(name)
                and (state := self.hass.states.get(name))
                and self._read(name) in ("on", "off")
            ):
                # The same E1 may have answered during the room reload.
                if old:
                    self._renamed[field] = state
                self.detector.observe(name, report=True)
                continue
            if (
                name
                and old
                and old == renamed_from
                and (request := self._requests.get(field))
                and request.until >= dt_util.utcnow()
                and self._recipient(name) == request.recipient
                and (state := self.hass.states.get(name))
                and self._read(name) in ("on", "off")
            ):
                # HA publishes the current state under the new name with
                # old_state=None. Exempt only that exact rename event.
                self._renamed[field] = state
                continue
            self._switch_reset(field, name)
        self._controls = controls
        watched = list(controls.values())
        if sensor:
            watched.append(sensor)
        if watched:
            self._unsubscribe = async_track_state_change_event(
                self.hass, watched, self._reported
            )
        return True

    def _switch_reset(self, field: str, name: str | None) -> None:
        """A single rediscovery cannot invalidate a sibling's pending command."""
        self._renamed.pop(field, None)
        self._requests.pop(field, None)
        self._edits.pop(field, None)
        if field == FIELD:
            self.detector.cancel()
        if name and field in self._memory and self._read(name) != self._memory[field]:
            # Use this switch's own retry window. Only a valve-wide incident
            # (guard or connection) should restart every field's recovery.
            self._attempts[field] = 0
            self._retry_at[field] = dt_util.utcnow() + self._delay
            self._failed.discard(field)

    def _recipient(self, name: str) -> tuple[str, str, str, str] | None:
        """Bind a pending confirmation to a valve and switch, not their names."""
        registry = self.feed.identity.registry
        climate = registry.async_get(self.climate)
        switch = registry.async_get(name)
        if (
            not climate
            or not climate.device_id
            or climate.unique_id != self._uid
            or not switch
            or switch.device_id != climate.device_id
        ):
            return None
        return climate.id, climate.unique_id, climate.device_id, switch.id

    async def _requested(self, event) -> None:
        """Track HA's selected switches. Remember a change only on MQTT confirmation."""
        loading = self._guard is None
        if loading and not event.context.user_id:
            return
        controls = self._resolve() if loading else self._controls
        if not controls:
            return
        # A permission lookup may yield while an entity_id is being reused.
        recipients = {
            name: recipient
            for name in controls.values()
            if (recipient := self._recipient(name))
        }
        before = {name: self._read(name) for name in recipients}
        until = dt_util.utcnow() + timedelta(seconds=30)
        names = await async_targeted_switches(self.hass, event, set(recipients))
        names = {name for name in names if self._recipient(name) == recipients[name]}
        if not names:
            return
        if not loading and self.detector.active and controls.get(FIELD) in names:
            self.detector.edited(event.context)
            self._wake()

        # A settings save stops the old controller before the last snapshot
        # flush. Keep observing authenticated changes until HA detaches us.
        observing = (
            event.context.user_id is not None
            and self._entry.state is ConfigEntryState.UNLOAD_IN_PROGRESS
            and self._entry.disabled_by is None
        )
        if (
            (self._incident and not event.context.user_id)
            or not self._enabled
            or not self._live(observing=observing)
            or (self._guard and self._guard.active)
        ):
            return
        for field, name in controls.items():
            if (
                name not in names
                or self._switch(field) != name
                or self.policy[field] != "remember"
                or (field == "schedule" and self._owns_schedule())
                or (field in self._attempts and not event.context.user_id)
            ):
                continue
            service = event.data["service"]
            current = before[name]
            target = {"turn_on": "on", "turn_off": "off"}.get(service)
            if service == "toggle" and current in ("on", "off"):
                target = "off" if current == "on" else "on"
            self._requests.pop(field, None)
            if target and target != current and current in ("on", "off"):
                self._requests[field] = _Confirmation(target, until, recipients[name])

    @callback
    def _reported(self, event) -> None:
        if event.data["entity_id"] == self._calibration_sensor:
            # A missing report needs a timer but must not reset restoration
            # attempts or manufacture a new motor fault.
            if calibration_state(self.hass, self.climate) in ("on", "off"):
                self._calibration_due = None
            self._wake()
            return
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        if self._controls.get(FIELD) == event.data["entity_id"]:
            self.detector.observe(event.data["entity_id"], report=True)
        # Rediscovery may replay firmware defaults, even if the climate
        # never reported unavailable. Keep the last known good memory.
        if (
            not old
            or old.state not in ("on", "off")
            or not new
            or new.state not in ("on", "off")
        ):
            for field, name in self._controls.items():
                if name == event.data["entity_id"]:
                    if (
                        old is None
                        and new is not None
                        and self._renamed.pop(field, None) is new
                    ):
                        break
                    self._switch_reset(field, name)
                    break
        self._wake()

    def _live(self, *, observing: bool = False) -> bool:
        state = self.hass.states.get(self.climate)
        return bool(
            (
                mqtt_connected(self.hass)
                if observing or self._guard is None
                else self._online()
            )
            and self.feed.identity.matches()
            and state
            and state.state in ("heat", "off")
            and not state.attributes.get("restored")
        )

    def arm(self) -> None:
        """Discard tentative edits as soon as a reset is detected."""
        self.detector.cancel()
        if self._enabled:
            self._edits.clear()
            self._requests.clear()
            self._renamed.clear()
            self._issued.clear()
            self._due = dt_util.utcnow() + self._delay
            self._attempts.clear()
            self._retry_at.clear()
            self._failed.clear()
            self._incident = True

    def availability_changed(self) -> None:
        """Remember a short outage even if both events precede our next task."""
        available = self._live()
        if self._available != available:
            if (
                not available
                and self._online()
                and (self._requests or self.detector.pending_off)
            ):
                # The old entity can disappear before the registry rename
                # triggers the room reload. A verified move of this same E1
                # does not invalidate its switch replies. Never use these
                # resolved names to issue commands from the old controller.
                moved = self.feed.identity.resolved()
                if (
                    moved[CONF_CLIMATE] != self.climate
                    or moved[CONF_SELECT] != self.feed.select
                    or moved[CONF_NUMBER] != self.feed.number
                ) and self._read(moved[CONF_CLIMATE]) in ("heat", "off"):
                    return
            self._available = available
            self._calibration_due = None
            self.arm()

    @property
    def deadline(self) -> datetime | None:
        deadlines = [due for _, due in self._edits.values()]
        deadlines.extend(self._retry_at.values())
        if self._due:
            deadlines.append(self._due)
        if self._calibration_due and self._calibration_due > dt_util.utcnow():
            deadlines.append(self._calibration_due)
        return min(deadlines, default=None)

    def _problem(self) -> str | None:
        """Muting calibration never clears the guard, an alarm or setup mode."""
        fault = self._guard.fault if self._guard else None
        if fault in ("valve_alarm", "setup"):
            return fault
        if not self._options["calibration_alerts"]:
            return None
        state = calibration_state(self.hass, self.climate)
        if state == "off":
            return "uncalibrated"
        if state in ("unknown", "unavailable") and (
            fault
            or (self._calibration_due and dt_util.utcnow() >= self._calibration_due)
        ):
            return "calibration_unknown"
        return None

    def diagnostics(self) -> dict[str, str]:
        """Do not perform I/O or process diagnostic events when rendering sensors."""
        if not self._live():
            return {"status": "unavailable", "reason": "offline"}
        if reason := self._problem():
            return {"status": "attention", "reason": reason}
        if self._failed or self._external_unavailable():
            return {"status": "attention", "reason": "failed"}
        if self._calibration_due:
            return {"status": "recovering", "reason": "calibration_unknown"}
        if self._guard and self._guard.fault == "uncalibrated":
            return {"status": "recovering", "reason": "uncalibrated"}
        if self._due or self._retry_at or (self._guard and self._guard.active):
            return {"status": "recovering", "reason": "recovering"}
        return {"status": "ok", "reason": "ok"}

    def _external_unavailable(self) -> bool:
        return self.feed.policy == "external" and (
            self.feed.room.mean is None or self.feed.usable_input() is None
        )

    def _read(self, name: str) -> str | None:
        state = self.hass.states.get(name)
        if (
            not state
            or state.attributes.get("restored")
            or state.attributes.get("assumed_state")
            or state.state in ("unknown", "unavailable")
        ):
            return None
        return state.state

    def _owns_schedule(self) -> bool:
        return bool(
            self._enabled
            and self.policy["schedule"] != "ignore"
            and self._entry.options.get(CONF_SCHEDULE, {}).get("enabled")
        )

    def awaiting_native_off(self) -> bool:
        """A temporary firmware reset must not discard the HA schedule baseline."""
        # Unknown availability remains a normal interruption. It is not
        # evidence of a firmware reset or a reason to clear the gap marker.
        return self._owns_schedule() and native_state(self.hass, self.climate) is True

    def _desired(self, field: str) -> str | None:
        policy = self.policy[field]
        if field == "schedule" and self._owns_schedule():
            return "off"
        if policy == "auto":
            if field == "window_detection" and self._entry.options[CONF_WINDOWS]:
                return "off"
            return None
        if policy == "remember":
            return self._memory.get(field)
        return policy if policy in ("on", "off") else None

    async def _learn(self, now: datetime) -> None:
        """Stage edits before committing them, since diagnostics may arrive last."""
        edits = {}
        changed = {}
        for field, name in self._controls.items():
            if self.policy[field] != "remember" or (
                field == "schedule" and self._owns_schedule()
            ):
                continue
            value = self._read(name)
            if value not in ("on", "off") or self._switch(field) != name:
                continue
            if value == self._memory.get(field):
                continue
            request = self._requests.get(field)
            confirmed = (
                request
                and request.value == value
                and now <= request.until
                and self._recipient(name) == request.recipient
            )
            if (self._incident or field in self._attempts) and not confirmed:
                continue
            if field in self._memory and not confirmed:
                before, due = self._edits.get(field, (value, now + self._delay))
                if before != value:
                    due = now + self._delay
                if due > now:
                    edits[field] = (value, due)
                    continue
            self._requests.pop(field, None)
            changed[field] = value
        self._edits = edits
        if changed:
            snapshot = {**self._memory, **changed}
            await self._store.async_save({"uid": self._uid, **snapshot})
            self._memory = snapshot

    def _pending(self) -> dict[str, tuple[str, str]]:
        pending = {}
        for field, name in self._controls.items():
            target = self._desired(field)
            if not target or self._switch(field) != name:
                continue
            if (
                self.policy[field] == "remember"
                and not (self._incident or field in self._attempts)
                and not (field == "schedule" and self._owns_schedule())
            ):
                continue
            if self._read(name) != target:
                pending[field] = (name, target)
        # The existing feed owns ordinary external selection, outage fallback
        # and health probes. During repair, wait for a fresh selector report.
        select = self.feed.select
        now = dt_util.utcnow()
        deadline = self.feed.fallback_at
        # The protection retry budget must not mask the feed's original
        # fallback deadline. Expiry hands the outstanding request back to
        # the feed, even if a protection retry is due on this same tick.
        repair_auto = (
            self.feed.policy == "auto"
            and (
                "sensor" in self._attempts or (self._incident and not self.feed.pending)
            )
            and (deadline is None or now < deadline)
            and ("sensor" not in self._failed or self.feed.pending is not None)
        )
        if self.feed.policy == "internal" and (
            self.feed.pending or self._read(select) != "internal"
        ):
            pending["sensor"] = (select, "internal")
        elif (
            (self.feed.policy == "external" or repair_auto)
            and not self.feed.cooling_down(now)
            and self.feed.room.mean is not None
            and self.feed.usable_input() is not None
            and (self.feed.pending or self._read(select) != "external")
        ):
            pending["sensor"] = (select, "external")
        return pending

    async def _send(self, pending: dict[str, tuple[str, str]]) -> None:
        for field, (name, target) in pending.items():
            if not self._live() or self._guard.blocked():
                return
            if self._pending().get(field) != (name, target):
                continue
            value = self._read(name)
            if field == "sensor":
                if value not in (
                    "internal",
                    "external",
                ) or not self.feed.identity.writable(name):
                    continue
                # The recovery budget owns retries. The feed owns confirmation
                # even if a room save changes the policy before the reply.
                self.feed.reset()
                if not self.feed.begin_selection(target, dt_util.utcnow()):
                    continue
                domain, service, data = "select", "select_option", {"option": target}
            else:
                if value not in ("on", "off"):
                    continue
                domain, service, data = "switch", f"turn_{target}", {}
            self._issued.add(field)
            context = (
                self.detector.request(name)
                if field == FIELD and self.detector.active
                else None
            )
            try:
                await self.hass.services.async_call(
                    domain,
                    service,
                    data,
                    target={"entity_id": name},
                    blocking=True,
                    context=context,
                )
            except (HomeAssistantError, TimeoutError) as err:
                if field == FIELD:
                    self.detector.cancel()
                _LOGGER.warning(
                    "E1 recovery of %s failed (%s)", field, type(err).__name__
                )

    async def _notify(self, reason: str | None) -> None:
        original = reason
        if reason == "ok" and not self._options["notify_success"]:
            reason = None
        if reason and reason != "ok":
            if not self._options["notify_error"]:
                reason = None
            elif reason in ("uncalibrated", "setup", "calibration_unknown"):
                policy = self.policy["calibration"]
                if policy == "indicator":
                    reason = None
                elif policy == "prompt" and reason != "calibration_unknown":
                    reason = "prompt"
        if reason == self._notice:
            return
        if not reason:
            self._notice = None
            persistent_notification.async_dismiss(self.hass, self._id)
            return
        texts = await async_get_translations(
            self.hass, self.hass.config.language, "issues", [DOMAIN]
        )
        # A live MQTT report may arrive while translations are being loaded.
        if not self._live() or self._problem() != (
            None if original in ("failed", "ok") else original
        ):
            return
        self._notice = reason
        key = f"component.{DOMAIN}.issues.recovery_{reason}"
        title = texts.get(f"{key}.title", "Aqara E1")
        body = texts.get(f"{key}.description", "{climate} · " + reason)
        persistent_notification.async_create(
            self.hass,
            body.format(climate=self.climate),
            title.format(climate=self.climate),
            self._id,
        )

    async def async_update(self, now: datetime) -> bool:
        """Return whether the ordinary temperature feed can run on this tick."""
        self.feed.check_recipient()
        self.availability_changed()
        if (
            self._available
            and self._calibration_sensor
            and calibration_state(self.hass, self.climate) in ("unknown", "unavailable")
        ):
            self._calibration_due = self._calibration_due or now + self._delay
        else:
            self._calibration_due = None
        problem = self._problem() if self._available else None
        if problem:
            await self._notify(problem)
        elif self._available and (
            self._notice in ("calibration_unknown", "uncalibrated", "setup", "prompt")
            or (not self._enabled and self._notice == "valve_alarm")
        ):
            # With automatic recovery off there is no final success step
            # to dismiss a valve alert. Loss of connectivity is not a clear.
            await self._notify(None)
        if not self._enabled:
            return True
        if name := self._controls.get(FIELD):
            self.detector.observe(name)
        await self.detector.async_flush()
        if not self._available:
            # Fresh discovery may expose a verified selector and number before
            # the climate gets its first report. Preserve normal feed startup.
            return self.feed.policy == "auto" and self.hass.states.is_state(
                self.climate, "unknown"
            )
        if self._guard.blocked():
            return False
        if not self._incident or self._requests:
            await self._learn(now)
        if self._due and self._due > now:
            return "sensor" not in self._pending()
        if not self._live() or self._guard.blocked():
            return False
        pending = self._pending()
        # Losing an entity after publishing is not an acknowledgement.
        outstanding = set(pending) | self._issued.difference(self._controls, {"sensor"})
        recovered = bool(self._issued or self._notice)
        for field in self._attempts.keys() - outstanding:
            self._attempts.pop(field)
            self._retry_at.pop(field, None)
            self._failed.discard(field)
            self._issued.discard(field)

        # Each setting gets its own bounded retry budget. A stalled lock
        # must neither starve a later schedule reset nor restart its own retries.
        ready = {}
        for field in [*pending, *(outstanding - pending.keys())]:
            count = self._attempts.setdefault(field, 0)
            if field in self._failed:
                continue
            due = self._retry_at.setdefault(
                field, now if self._incident else now + self._delay
            )
            if now < due:
                continue
            if count > self._options["retries"]:
                self._failed.add(field)
                self._retry_at.pop(field)
                continue
            self._attempts[field] = count + 1
            self._retry_at[field] = now + timedelta(
                seconds=self._options["retry_delay"]
            )
            if field in pending:
                ready[field] = pending[field]

        completed = self._incident
        self._incident = False
        self._due = None
        if ready:
            await self._send(ready)
        # Never replace a live warning with a successful settings recovery.
        if not self._problem():
            if self._failed or self._external_unavailable():
                await self._notify("failed")
            elif not outstanding and recovered and not self.feed.pending:
                # Yielding to automatic fallback does not confirm the selector.
                await self._notify("ok")
        if not outstanding and completed and self._live() and not self._guard.blocked():
            await self._learn(now)
        return "sensor" not in pending
