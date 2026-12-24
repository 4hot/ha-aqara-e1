"""Shared room settings and independent Zigbee2MQTT Aqara E1 controllers."""

import asyncio
import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack
from datetime import datetime, timedelta
from hashlib import sha256

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_entity_registry_updated_event,
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .calibration import register_calibration
from .const import (
    CONF_CLIMATE,
    CONF_EXTRA_THERMOSTATS,
    CONF_INPUT_BINDINGS,
    CONF_NUMBER,
    CONF_SCHEDULE,
    CONF_SELECT,
    CONF_UNIQUE_ID,
    CONF_WINDOWS,
    DOMAIN,
)
from .discovery import ValveIdentity, bind_inputs, trusted_input
from .mqtt_status import mqtt_connected
from .panel import async_setup_panel
from .recovery import (
    ValveRecovery,
    save_confirmations,
    take_confirmations,
)
from .removal import (
    ReleaseLinks,
    async_clear_disabled_issue,
    async_disable_room,
    async_release,
    take_release_links,
    track_release_diagnostics,
    watch_pending_unload,
    watch_release_links,
)
from .schedule import (
    ValveSchedule,
    async_disable_programs,
    empty_schedule,
    manual_target,
    native_state,
    native_switch,
    next_boundary,
)
from .sync import RoomSync, forget_pauses
from .temperature import RoomTemperature, TemperatureFeed
from .window_detection import (
    async_keep_detector_edits,
    async_release_detector,
    automatic,
    controls_detector,
    track_detector_edits,
)
from .windows import Ventilation

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Expose the editor and authenticated API once for all rooms."""
    register_calibration(hass)
    await async_setup_panel(hass)
    return True


def _members(entry: ConfigEntry) -> Iterator[tuple[str, Mapping[str, str]]]:
    """Preserve the original 0.1.0 primary sensor IDs and ventilation snapshot."""
    yield entry.entry_id, entry.data
    for extra in entry.options.get(CONF_EXTRA_THERMOSTATS, []):
        # The MQTT ID survives an entity rename and reordering. Never use raw
        # discovery strings as storage paths.
        identifier = sha256(extra[CONF_UNIQUE_ID].encode()).hexdigest()[:24]
        yield f"{entry.entry_id}_{identifier}", extra


class E1Controller(DataUpdateCoordinator):
    """Serialize commands and track acknowledgments separately for each valve."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        key: str,
        controls: Mapping[str, str],
        temperature: RoomTemperature,
        online: Callable[[], bool],
    ) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry)
        self.key = key
        self.identity = ValveIdentity(
            hass, controls, controls.get(CONF_UNIQUE_ID, entry.unique_id)
        )
        self._blocked = False
        self.feed = TemperatureFeed(hass, controls, temperature, self.identity)
        self.recovery = ValveRecovery(
            hass,
            entry,
            key,
            controls.get(CONF_UNIQUE_ID, entry.unique_id),
            controls[CONF_CLIMATE],
            self.feed,
            online,
        )
        self.windows = Ventilation(
            hass,
            entry,
            controls[CONF_CLIMATE],
            key,
            lambda: online() and self.identity.matches(),
        )
        self.schedule = ValveSchedule(
            hass,
            controls[CONF_CLIMATE],
            key,
            entry.options.get(CONF_SCHEDULE, empty_schedule()),
        )
        self._lock = asyncio.Lock()

    @callback
    def clear_identity_issue(self) -> None:
        if self._blocked:
            ir.async_delete_issue(self.hass, DOMAIN, f"identity_{self.key}")
            self._blocked = False

    @callback
    def verify_identity(self, room: "Room") -> bool:
        """Quarantine only the mismatched valve. Discard in-flight sync state."""
        blocked = not self.identity.matches()
        if self._blocked != blocked:
            self.feed.reset()
            self.recovery.availability_changed()
            self.windows.reset_attempts()
            # Renaming a control can briefly break this binding. The next
            # room checks the full E1 identity before reusing a filter.
            room.sync.reset(keep_confirmations=True)
            if not blocked:
                self.clear_identity_issue()
            else:
                self._blocked = True
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    f"identity_{self.key}",
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="identity",
                    translation_placeholders={"climate": self.windows.climate},
                )
            self.async_update_listeners()
        return not blocked

    async def async_reconcile(self, room: "Room") -> None:
        """A missing or sleeping E1 must not block other radiators."""
        async with self._lock:
            if room.stopped or not self.verify_identity(room):
                return
            if room.connected:
                try:
                    now = dt_util.utcnow()
                    await self.windows.async_record_pause()
                    if not room.online() or not self.verify_identity(room):
                        return
                    state = self.hass.states.get(self.windows.climate)
                    plan = self.schedule.plan
                    boundary = next_boundary(now) if plan["enabled"] else None
                    guard = room.sync.guard(self.windows.climate)

                    def can_intervene() -> bool:
                        return (
                            self.schedule.plan is plan
                            and (boundary is None or dt_util.utcnow() < boundary)
                            and guard.can_restore()
                        )

                    # Check before computing a new schedule interval, then again
                    # after each await. Never consume a retry during isolation.
                    held = bool(
                        self.windows.saved
                        and self.windows.open is False
                        and not can_intervene()
                    )
                    if not held and self.windows.manually_resumed(state):
                        self.schedule.accept_override(now, manual_target(state))
                        await self.windows.async_finish()
                    held = held or self.windows.recovery_blocked(state)
                    saved = self.windows.saved
                    restore_target = None
                    if (
                        saved
                        and not held
                        and saved.preset == "manual"
                        and self.windows.open is False
                        and (
                            self.windows.deadline is None
                            or now >= self.windows.deadline
                        )
                        and (self.schedule.plan["enabled"] or self.schedule.active)
                    ):
                        # Resolve the current interval before restoring, even when
                        # several scheduled transitions happened with the window open.
                        restore_target = await self.schedule.async_target(
                            now, saved.temperature_for(self.hass)
                        )
                        if (
                            self.schedule.plan is not plan
                            or self.hass.states.get(self.windows.climate) is not state
                        ):
                            # A new reconciliation was queued during storage I/O.
                            return
                    if not room.online() or not self.verify_identity(room):
                        return
                    if not held:
                        await self.windows.async_update(
                            now, restore_target, can_intervene, room.sync.can_capture
                        )
                except (HomeAssistantError, TimeoutError) as err:
                    _LOGGER.warning("Window control failed (%s)", type(err).__name__)
                if not room.online() or not self.verify_identity(room):
                    return
                if self.recovery.awaiting_native_off():
                    self.schedule.preserve_manual()
                    baseline = None
                else:
                    baseline = room.sync.restore(self.windows.climate, dt_util.utcnow())
                await room.sync.async_apply(self.windows.climate)

                def blocked() -> bool:
                    return (
                        not room.online()
                        or not self.identity.matches()
                        or self.windows.open is not False
                        or self.windows.saved is not None
                        or self.recovery.awaiting_native_off()
                        or room.sync.isolated(self.windows.climate)
                        or room.sync.waiting(self.windows.climate)
                        or room.sync.awaiting_override(self.windows.climate)
                    )

                if room.online() and self.verify_identity(room):
                    try:
                        await self.schedule.async_update(
                            dt_util.utcnow(), blocked, baseline
                        )
                    except (HomeAssistantError, TimeoutError) as err:
                        _LOGGER.warning(
                            "Schedule update failed (%s)", type(err).__name__
                        )
                if room.online() and self.verify_identity(room):
                    try:
                        if (
                            await self.recovery.async_update(dt_util.utcnow())
                            and room.online()
                            and self.verify_identity(room)
                        ):
                            await self.feed.async_update(dt_util.utcnow())
                    except (HomeAssistantError, TimeoutError) as err:
                        _LOGGER.warning(
                            "E1 settings or temperature feed failed (%s)",
                            type(err).__name__,
                        )
                    finally:
                        if not room.stopped:
                            room._schedule_deadline()
            self.async_update_listeners()


class Room:
    """Listen once to room inputs, and dispatch commands to the relevant E1s."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self._entry = entry
        # The entry object is modified in place. Keep the last applied values
        # to distinguish an editor save from a change of sensors or members.
        self._setup_data = entry.data
        self._setup_title = entry.title
        self._applied_options = entry.options
        self.temperature = RoomTemperature(entry)
        self._contacts = entry.options[CONF_WINDOWS]
        self._bindings = entry.options.get(CONF_INPUT_BINDINGS, {})
        self.controllers = {
            controls[CONF_CLIMATE]: E1Controller(
                hass, entry, key, controls, self.temperature, self.online
            )
            for key, controls in _members(entry)
        }
        self.sync = RoomSync(
            hass,
            entry.options,
            {name: v.schedule for name, v in self.controllers.items()},
            self._sync_paused,
            self.trusted,
        )
        self._by_control = {
            entity_id: controller
            for controller in self.controllers.values()
            for entity_id in (
                controller.windows.climate,
                controller.feed.select,
                controller.feed.number,
                native_switch(hass, controller.windows.climate),
            )
            if entity_id
        }
        self._renamed_controls: set[str] = set()
        self._cancel_deadline: Callable[[], None] | None = None
        self._wake_at: datetime | None = None
        self.stopped = False
        self.connected = False

    def online(self) -> bool:
        return not self.stopped and self.connected

    def trusted(self, climate: str) -> bool:
        return self.controllers[climate].identity.matches()

    @callback
    def apply_schedule_change(self) -> bool:
        """Switch plans in place without losing setpoints, MQTT state or window timers."""
        entry = self._entry
        previous = self._applied_options
        current = entry.options
        if (
            self.stopped
            or entry.title != self._setup_title
            or entry.data != self._setup_data
            or current.get(CONF_SCHEDULE) == previous.get(CONF_SCHEDULE)
            or {k: v for k, v in current.items() if k != CONF_SCHEDULE}
            != {k: v for k, v in previous.items() if k != CONF_SCHEDULE}
        ):
            return False
        self._applied_options = current
        plan = current.get(CONF_SCHEDULE, empty_schedule())
        for valve in self.controllers.values():
            valve.schedule.plan = plan
        self._schedule_deadline()
        self._wake()
        return True

    def schedule_members(self) -> list[dict]:
        """Provide the real manual setpoint for each thermostat to the editor."""
        members = []
        for entity_id, valve in self.controllers.items():
            trusted = self.trusted(entity_id)
            state = self.hass.states.get(entity_id) if trusted else None
            saved = valve.windows.saved
            fallback = (
                saved.temperature_for(self.hass)
                if saved and saved.preset == "manual"
                else None
            )
            members.append(
                {
                    "name": state.name if state else entity_id,
                    "entity_id": entity_id,
                    "manual": valve.schedule.manual_celsius(fallback)
                    if trusted
                    else None,
                    "native": native_state(self.hass, entity_id) if trusted else None,
                    "native_entity_id": native_switch(self.hass, entity_id)
                    if trusted
                    else None,
                }
            )
        return members

    def can_enable_schedule(self) -> bool:
        return self.online() and all(
            self.trusted(name) and native_state(self.hass, name) is not None
            for name in self.controllers
        )

    async def async_disable_native(
        self,
        *,
        valid: Callable[[], bool] = lambda: True,
        outcomes: dict[str, str] | None = None,
    ) -> bool:
        return self.can_enable_schedule() and await async_disable_programs(
            self.hass,
            list(self.controllers),
            owns=lambda name: self.online() and self.trusted(name),
            valid=valid,
            outcomes=outcomes,
        )

    def _sync_paused(self) -> bool:
        """Prevent interventions and the original settings from spreading to peers."""
        return (
            self.stopped
            or not self.connected
            or any(
                valve.windows.saved is not None or valve.windows.awaiting_close
                for valve in self.controllers.values()
                if not valve._blocked
            )
        )

    @callback
    def _guard_changed(self, climate: str) -> None:
        valve = self.controllers[climate]
        valve.recovery.arm()
        self._schedule_deadline()
        valve.async_update_listeners()
        if self.online():
            self._dispatch(valve)

    async def async_start(self) -> None:
        """Load each snapshot before taking an initial reading of all room inputs."""
        valves = self.controllers.values()
        pending = take_confirmations(self.hass, self._entry.entry_id)
        # A rename may arrive while the snapshots are being loaded.
        watch = [*self._by_control, *self.temperature.sources, *self._contacts]
        self._entry.async_on_unload(
            async_track_entity_registry_updated_event(self.hass, watch, self._renamed)
        )
        # A manual switch command and its reply can both arrive during the
        # first storage read. Listen now, before starting reconciliation.
        for valve in valves:
            self._entry.async_on_unload(
                valve.recovery.watch_requests(pending.get(valve.key))
            )
        # A repeated OFF produces no state change. Keep observing commands
        # until the regular per-valve listeners can take over synchronously.
        detectors = [v.recovery.detector for v in valves if v.recovery.detector.active]
        with track_detector_edits(self.hass, {d.uid for d in detectors}) as edited:
            await asyncio.gather(
                *(
                    load()
                    for valve in valves
                    for load in (
                        valve.windows.async_load,
                        valve.schedule.async_load,
                        valve.recovery.async_load,
                    )
                )
            )
            await async_keep_detector_edits(detectors, edited)
        self.connected = mqtt_connected(self.hass)
        self.temperature.start(self.hass, dt_util.utcnow())
        awaiting_close = self.sync.awaiting_close(self._entry.entry_id)
        for valve in valves:
            valve.windows.start(awaiting_close=awaiting_close)
            if (saved := pending.get(valve.key)) and valve.identity.matches():
                valve.schedule.resume_replies(saved.schedule)
                valve.windows.resume_choice(valve.recovery.detector.uid, saved.choice)
            self._entry.async_on_unload(
                valve.recovery.start(
                    self.sync.guard(valve.windows.climate),
                    lambda v=valve: self._dispatch(v),
                )
            )
        for unsubscribe in (
            *self.sync.start(self._guard_changed, self._entry.entry_id),
            async_track_state_change_event(self.hass, watch, self._changed),
            async_track_time_interval(self.hass, self._wake, timedelta(minutes=1)),
            mqtt.async_subscribe_connection_status(self.hass, self._connection),
            self._stop,
        ):
            self._entry.async_on_unload(unsubscribe)
        self._schedule_deadline()
        await asyncio.gather(*(v.async_reconcile(self) for v in valves))

    @callback
    def _stop(self) -> None:
        if not self.stopped and self._entry.disabled_by is None:
            self.sync.save_pauses(
                self._entry.entry_id,
                awaiting_close=any(
                    v.windows.awaiting_close for v in self.controllers.values()
                ),
            )
        self.stopped = True
        for valve in self.controllers.values():
            valve.clear_identity_issue()
            valve.windows.clear_review()
        if self._cancel_deadline:
            self._cancel_deadline()
            self._cancel_deadline = None

    async def async_release_removed(
        self, edited: set[str], links: ReleaseLinks
    ) -> None:
        """Only release dropped members. Renaming or reordering keeps ownership."""
        members = {
            extra[CONF_UNIQUE_ID]
            for extra in self._entry.options.get(CONF_EXTRA_THERMOSTATS, [])
        }
        retained = []

        async def finish(valve):
            async with valve._lock:
                detector = valve.recovery.detector
                await detector.async_flush()
                uid = detector.uid
                options = self._entry.options
                if not detector.active or uid not in members | {self._entry.unique_id}:
                    return
                if automatic(options, uid):
                    retained.append(detector)
                    return

                # The room still owns this thermostat, but no longer overrides
                # its detector. An explicit new rule supersedes the old baseline.
                def still_owned() -> bool:
                    # An unrelated schedule edit replaces the options object.
                    entry = self.hass.config_entries.async_get_entry(
                        self._entry.entry_id
                    )
                    return (
                        entry is self._entry
                        and entry.disabled_by is None
                        and ValveIdentity(
                            self.hass, valve.identity.resolved(), uid
                        ).matches()
                        and not controls_detector(entry.options, uid)
                        and any(
                            key == valve.key
                            and controls.get(CONF_UNIQUE_ID, entry.unique_id) == uid
                            for key, controls in _members(entry)
                        )
                    )

                await async_release_detector(
                    self.hass,
                    valve.key,
                    uid,
                    valve.windows.climate,
                    still_owned,
                    edited=edited,
                    discard=controls_detector(options, uid),
                )

        await asyncio.gather(*(finish(v) for v in self.controllers.values()))

        async def release(extra):
            valve = self.controllers[extra[CONF_CLIMATE]]
            async with valve._lock:
                await async_release(
                    self.hass,
                    valve.key,
                    extra,
                    extra[CONF_UNIQUE_ID],
                    self._contacts,
                    edited=edited,
                    links=links,
                    selection=valve.feed.pending,
                    bindings=self._bindings,
                )

        await asyncio.gather(
            *(
                release(extra)
                for extra in self._applied_options.get(CONF_EXTRA_THERMOSTATS, [])
                if extra[CONF_UNIQUE_ID] not in members
            )
        )

        await async_keep_detector_edits(retained, edited)

    @callback
    def _connection(self, connected: bool) -> None:
        self.sync.reset(keep_confirmations=True)
        if connected and not self.connected:
            self.sync.broker_reconnected()
        self.connected = connected
        for valve in self.controllers.values():
            valve.feed.reset()
            valve.recovery.availability_changed()
            valve.windows.reset_attempts(keep_choice=True)
            valve.schedule.interrupted()
        self._wake()

    @callback
    def _renamed(self, event) -> None:
        """Follow both primary and additional MQTT controls and shared inputs."""
        if self.stopped:
            return
        new = event.data["entity_id"]
        old = event.data.get("old_entity_id")
        if valve := self._by_control.get(old or new):
            if old:
                # HA may emit one event per entity in a device rename. Resolve
                # the final registry once and trigger at most one room reload.
                if not self._renamed_controls:
                    self.hass.loop.call_soon(self._apply_renames)
                self._renamed_controls.add(old)
            elif valve.verify_identity(self):
                self._dispatch(valve)
            return
        if not _recover_bindings(self.hass, self._entry):
            name = old or new
            if name in self._contacts or name in self.temperature.sources:
                self._input_changed(name, self.hass.states.get(name))

    @callback
    def _apply_renames(self) -> None:
        renamed, self._renamed_controls = self._renamed_controls, set()
        if self.stopped or _recover_bindings(self.hass, self._entry):
            return
        # Native schedule switches are discovered dynamically at setup.
        if any(name.startswith("switch.") for name in renamed):
            self.hass.config_entries.async_schedule_reload(self._entry.entry_id)
            return
        for valve in {self._by_control[name] for name in renamed}:
            if valve.verify_identity(self):
                self._dispatch(valve)

    @callback
    def _changed(self, event) -> None:
        if self.stopped:
            return
        entity_id = event.data["entity_id"]
        if valve := self._by_control.get(entity_id):
            if not valve.verify_identity(self):
                return
            if entity_id == valve.feed.select and self.online():
                valve.feed.acknowledge(
                    event.data.get("old_state"), event.data.get("new_state")
                )
            elif entity_id == valve.windows.climate:
                valve.recovery.availability_changed()
                old, new = event.data.get("old_state"), event.data.get("new_state")
                if self.connected:
                    valve.windows.observe_pause(new)
                peers = self.sync.observe(
                    entity_id,
                    old,
                    new,
                    ventilating=valve.windows.saved is not None,
                    opening_delay=(
                        self.online() and valve.windows.phase == "waiting_open"
                    ),
                )
                for peer in peers:
                    self._dispatch(self.controllers[peer])
                if self.sync.waiting(entity_id):
                    self._schedule_deadline()
            self._dispatch(valve)
            return
        self._input_changed(entity_id, event.data.get("new_state"))

    def _input_changed(self, entity_id: str, state: State | None) -> None:
        if not trusted_input(self.hass, self._bindings, entity_id):
            state = None
        if entity_id in self._contacts:
            for valve in self.controllers.values():
                valve.windows.observe(entity_id, state)
            if self._sync_paused():
                if any(v.windows.saved is not None for v in self.controllers.values()):
                    # A real intervention has its own restoration snapshot.
                    self.sync.reset()
                else:
                    self.sync.pause_for_contact()
        else:
            self.temperature.observe(entity_id, state, dt_util.utcnow())
        self._schedule_deadline()
        self._wake()

    @callback
    def _schedule_deadline(self) -> None:
        """Wake for split reports, windows, sensors and schedule boundaries."""
        now = dt_util.utcnow()
        deadlines = [
            self.temperature.fallback_at,
            *(v.feed.fallback_at for v in self.controllers.values()),
            *(v.feed.probe_at for v in self.controllers.values()),
            *(v.schedule.resume_at for v in self.controllers.values()),
            *(v.recovery.deadline for v in self.controllers.values()),
            next_boundary(now)
            if self._entry.options.get(CONF_SCHEDULE, {}).get("enabled")
            else None,
            *(v.windows.deadline for v in self.controllers.values()),
            *self.sync.deadlines,
        ]
        nearest = min((d for d in deadlines if d and d > now), default=None)
        # A climate update on a second E1 must not cancel an already due
        # callback for the first one. An early wake rechecks all deadlines.
        if self._cancel_deadline:
            if self._wake_at is not None and (not nearest or self._wake_at <= nearest):
                return
            self._cancel_deadline()
            self._cancel_deadline = None
        self._wake_at = nearest
        if nearest:
            self._cancel_deadline = async_track_point_in_utc_time(
                self.hass, self._deadline_reached, nearest
            )

    @callback
    def _deadline_reached(self, now: datetime) -> None:
        self._cancel_deadline = None
        if not self.stopped:
            self._wake()
            self._schedule_deadline()

    @callback
    def _dispatch(self, valve: E1Controller) -> None:
        self._entry.async_create_task(
            self.hass, valve.async_reconcile(self), "Update radiator"
        )

    @callback
    def _wake(self, now: datetime | None = None) -> None:
        if not self.stopped:
            # Late MQTT discovery under a new ID emits no event for the old
            # name. Recheck on the existing minute tick, not each state change.
            if now is not None and _recover_bindings(self.hass, self._entry):
                return
            self.sync.release_dials(dt_util.utcnow())
            for valve in self.controllers.values():
                self._dispatch(valve)


type E1Entry = ConfigEntry[Room]


@callback
def _recover_bindings(hass: HomeAssistant, entry: E1Entry) -> bool:
    """Persist all verified renames together, retaining room settings and UIDs."""
    members = [
        ValveIdentity(
            hass, controls, controls.get(CONF_UNIQUE_ID, entry.unique_id)
        ).resolved()
        for _, controls in _members(entry)
    ]
    # A missing peer may still own a saved name. Never collapse controllers
    # or route state events to the wrong member while discovery is incomplete.
    if any(
        len({member[key] for member in members}) != len(members)
        for key in (CONF_CLIMATE, CONF_SELECT, CONF_NUMBER)
    ):
        return False
    primary, *extras = members
    options = dict(entry.options)
    bind_inputs(hass, options)
    if extras:
        options[CONF_EXTRA_THERMOSTATS] = extras
    if primary == entry.data and options == entry.options:
        return False
    return hass.config_entries.async_update_entry(entry, data=primary, options=options)


async def async_setup_entry(hass: HomeAssistant, entry: E1Entry) -> bool:
    """Start one entry per room, including existing single-radiator entries."""
    take_release_links(hass, entry.entry_id)
    if not await mqtt.async_wait_for_mqtt_client(hass):
        raise ConfigEntryNotReady("MQTT is not ready")
    from .config_flow import group_title

    # The room may have been disabled while the MQTT entities were renamed.
    _recover_bindings(hass, entry)
    # Upgrade legacy titles such as "t2" even if the user never reopens Options.
    # Preserve a custom room label as a prefix and track our generated suffix.
    previous = entry.data.get("member_title")
    primary = group_title(hass, entry.data, {})
    group = group_title(hass, entry.data, entry.options)
    if previous or entry.options.get(CONF_EXTRA_THERMOSTATS):
        custom = entry.title.removesuffix(f" · {previous}") if previous else entry.title
        if custom in (primary, group, previous, entry.data[CONF_CLIMATE]):
            custom = ""
        title = (
            f"{custom} · {group}" if custom and group != primary else custom or group
        )
        if previous != group or title != entry.title:
            hass.config_entries.async_update_entry(
                entry, title=title, data={**entry.data, "member_title": group}
            )
    entry.runtime_data = Room(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_reload))
    await entry.runtime_data.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for valve in entry.runtime_data.controllers.values():
        async_clear_disabled_issue(hass, valve.key)
    return True


async def _reload(hass: HomeAssistant, entry: E1Entry) -> None:
    if not entry.runtime_data.apply_schedule_change():
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: E1Entry) -> bool:
    """Cancel listeners and timers while retaining active ventilation cycles."""
    room = entry.runtime_data
    uids = {valve.recovery.detector.uid for valve in room.controllers.values()}
    with ExitStack() as listeners, track_detector_edits(hass, uids) as edited:
        links = watch_release_links(hass, listeners, uids)
        if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
            return False
        room._stop()
        await room.async_release_removed(edited, links)
        if entry.disabled_by is ConfigEntryDisabler.USER:
            await async_disable_room(hass, entry, _members(entry), edited, links)
        elif entry.disabled_by is None:
            save_confirmations(
                hass,
                entry.entry_id,
                (
                    (v.recovery, v.schedule, v.windows)
                    for v in room.controllers.values()
                ),
            )
            watch_pending_unload(hass, entry, listeners, links)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: E1Entry) -> None:
    """HA already unloaded the room and discarded its runtime data."""
    forget_pauses(hass, entry.entry_id)
    pending = take_confirmations(hass, entry.entry_id)
    uids = {
        member.get(CONF_UNIQUE_ID, entry.unique_id) for _, member in _members(entry)
    }
    with (
        ExitStack() as listeners,
        track_release_diagnostics(hass, uids),
        track_detector_edits(hass, uids) as edited,
    ):
        links = watch_release_links(
            hass, listeners, uids, take_release_links(hass, entry.entry_id)
        )
        await asyncio.gather(
            *(
                async_release(
                    hass,
                    key,
                    controls,
                    controls.get(CONF_UNIQUE_ID, entry.unique_id),
                    entry.options.get(CONF_WINDOWS, []),
                    edited=edited,
                    links=links,
                    selection=pending[key].selection if key in pending else None,
                    was_disabled=entry.disabled_by is not None,
                    bindings=entry.options.get(CONF_INPUT_BINDINGS),
                )
                for key, controls in _members(entry)
            ),
        )
