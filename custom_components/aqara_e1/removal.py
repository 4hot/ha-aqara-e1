"""One bounded handoff per removed or deliberately disabled E1."""

import asyncio
import logging
from collections.abc import Iterable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, field, replace
from math import isfinite

from homeassistant.components import mqtt
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryDisabler,
    ConfigEntryState,
)
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_CLIMATE,
    CONF_INPUT_BINDINGS,
    CONF_SELECT,
    CONF_UNIQUE_ID,
    CONF_WINDOWS,
    DOMAIN,
)
from .discovery import mqtt_sibling, trusted_input
from .guard import ValveGuard
from .mqtt_status import mqtt_connected
from .recovery import recovery_store
from .restore_choice import RestoreChoice
from .schedule import TemporaryTarget, manual_target, native_state, schedule_store
from .setpoints import matches_target, reported_target, within_limits
from .temperature import PendingSelection
from .window_detection import async_release_detector, valve_owners
from .windows import Snapshot, Ventilation, confirmed_closed, snapshot_store

_LOGGER = logging.getLogger(__name__)
_CONFIRM_SECONDS = 12


def _live(
    hass: HomeAssistant, name: str, *, allow_assumed: bool = False
) -> State | None:
    state = hass.states.get(name)
    if (
        not state
        or state.attributes.get("restored")
        or (not allow_assumed and state.attributes.get("assumed_state"))
    ):
        return None
    return state


@contextmanager
def track_release_diagnostics(
    hass: HomeAssistant, uids: Iterable[str | None]
) -> Iterator[None]:
    """Replace the unloaded room's guards before any removal work can yield."""
    registry = er.async_get(hass)
    with ExitStack() as listeners:
        for uid in uids:
            if uid and (
                climate := registry.async_get_entity_id("climate", "mqtt", uid)
            ):
                # The per-valve probe guard checks these shared settling deadlines.
                # No controller should be dispatched while the room is closing.
                guard = ValveGuard(hass, climate)
                listeners.callback(guard.start(lambda _: None))
        yield


def _devices(
    hass: HomeAssistant, uid: str | None, disabling: ConfigEntry | None
) -> tuple[str, str] | None:
    """Never send commands to a replacement or to another room's thermostat."""
    if not uid or (
        disabling is not None and disabling.disabled_by is not ConfigEntryDisabler.USER
    ):
        return None
    owners = valve_owners(hass, uid)
    # Disabling leaves the owning entry in the registry. Deletion removes it.
    if owners != ([disabling] if disabling is not None else []):
        return None
    registry = er.async_get(hass)
    climate = registry.async_get_entity_id("climate", "mqtt", uid)
    if not climate or not (item := registry.async_get(climate)) or item.disabled:
        return None
    source = mqtt_sibling(registry, item, "select", "sensor")
    if not source:
        return None
    return climate, source


def _scheduled(hass: HomeAssistant, record: TemporaryTarget, current: State) -> bool:
    """A later dial edit takes precedence over an old manual baseline."""
    if record.overridden or not isinstance(record.period, str):
        return False
    return matches_target(manual_target(current), record.scheduled_value(hass))


def _registry_id(hass: HomeAssistant, source: str) -> tuple[str, str, str] | None:
    """Match the registry identity recorded before the controller stopped."""
    item = er.async_get(hass).async_get(source)
    if not item or item.disabled or not item.device_id:
        return None
    return item.id, item.unique_id, item.device_id


def _reported(state: State | None, mode: str) -> bool:
    return bool(
        state
        and state.state == mode
        and not state.attributes.get("restored")
        and not state.attributes.get("assumed_state")
    )


@dataclass(slots=True)
class _Probe:
    """Track sensor confirmation separately from restoring the heating target."""

    recipient: tuple[str, str, str] | None
    require_report: bool
    confirmed: bool = False

    @classmethod
    def from_disabled(cls, memory: object) -> "_Probe":
        """Old or incomplete records cannot certify a cached internal mode."""
        receipt = memory.get("handoff") if isinstance(memory, dict) else None
        ids = receipt.get("recipient") if isinstance(receipt, dict) else None
        if (
            not isinstance(ids, list)
            or len(ids) != 3
            or not all(isinstance(item, str) and item for item in ids)
        ):
            return cls(None, True)
        return cls((ids[0], ids[1], ids[2]), receipt.get("confirmed") is not True)


@dataclass(slots=True)
class _ReleaseLink:
    """One uninterrupted exchange for this E1, including detector restoration."""

    climate_id: tuple[str, str, str] | None = None
    selector_id: tuple[str, str, str] | None = None
    interrupted: bool = False
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    choice: RestoreChoice = field(default_factory=RestoreChoice)

    def matches(self, hass: HomeAssistant, climate: str, source: str) -> bool:
        return bool(
            self.climate_id
            and self.selector_id
            and self.climate_id == _registry_id(hass, climate)
            and self.selector_id == _registry_id(hass, source)
        )

    @callback
    def connection(self, online: bool) -> None:
        if not online:
            self.interrupted = True
            self.changed.set()

    @callback
    def report(self, event) -> None:
        # Either MQTT entity can replay old values on the next online event
        # without the broker connection itself ever dropping.
        state = event.data.get("new_state")
        if not state or state.state == STATE_UNAVAILABLE:
            self.connection(False)

    @contextmanager
    def watch(self, hass: HomeAssistant, climate: str, source: str) -> Iterator[None]:
        """Start before the first storage operation. Never re-arm on reconnect."""
        with ExitStack() as listeners:
            listeners.callback(self.choice.watch(hass, climate))
            listeners.callback(
                mqtt.async_subscribe_connection_status(hass, self.connection)
            )
            listeners.callback(
                async_track_state_change_event(hass, [climate, source], self.report)
            )
            if not mqtt_connected(hass) or any(
                not (state := _live(hass, name, allow_assumed=True))
                or state.state == STATE_UNAVAILABLE
                for name in (climate, source)
            ):
                self.connection(False)
            yield


type ReleaseLinks = dict[str | None, _ReleaseLink]
_UNLOADED = HassKey[dict[str, ReleaseLinks]](f"{DOMAIN}.release_links")


def take_release_links(hass: HomeAssistant, entry_id: str) -> ReleaseLinks:
    """Only removal consumes an interrupted exchange. Reload starts fresh."""
    return hass.data.get(_UNLOADED, {}).pop(entry_id, {})


def watch_release_links(
    hass: HomeAssistant,
    listeners: ExitStack,
    uids: Iterable[str | None],
    previous: ReleaseLinks | None = None,
) -> ReleaseLinks:
    """Observe all members before unload or any per-valve task can yield."""
    registry = er.async_get(hass)
    links: ReleaseLinks = {}
    for uid in uids:
        climate = uid and registry.async_get_entity_id("climate", "mqtt", uid)
        source = climate and mqtt_sibling(
            registry, registry.async_get(climate), "select", "sensor"
        )
        if not climate or not source:
            links[uid] = _ReleaseLink(interrupted=True)
            continue
        link = previous.get(uid) if previous else None
        if link is None:
            link = _ReleaseLink(_registry_id(hass, climate), _registry_id(hass, source))
        if not link.matches(hass, climate, source):
            link.connection(False)
        links[uid] = link
        listeners.enter_context(link.watch(hass, climate, source))
    return links


@callback
def watch_pending_unload(
    hass: HomeAssistant, entry: ConfigEntry, listeners: ExitStack, links: ReleaseLinks
) -> None:
    """Cover HA's wait for pending tasks after the regular listeners stop."""
    if entry.state is not ConfigEntryState.UNLOAD_IN_PROGRESS:
        return
    listeners.enter_context(track_release_diagnostics(hass, links))
    # HA discards runtime_data before async_remove_entry. Carry only the
    # per-E1 link state, never a controller, through the pending-task wait.
    hass.data.setdefault(_UNLOADED, {})[entry.entry_id] = links
    pending = listeners.pop_all()
    # HA finishes unloading before starting removal. A reload or a plain
    # unload also reaches this transition, so neither leaves a listener.
    pending.callback(entry.async_on_state_change(pending.close))
    if task := asyncio.current_task():
        # A cancelled unload may never reach the next entry state.
        def finish(_) -> None:
            pending.close()

        task.add_done_callback(finish)
        pending.callback(task.remove_done_callback, finish)


async def _handoff(
    hass: HomeAssistant,
    uid: str | None,
    climate: str,
    source: str,
    contacts: list[str],
    saved: Snapshot | None,
    record: TemporaryTarget | None,
    target: float | None,
    disabling: ConfigEntry | None,
    bindings: Mapping | None,
    probe: _Probe,
    link: _ReleaseLink,
) -> bool:
    """Switch probes, then undo only a recognizable temporary intervention."""
    guard = ValveGuard(hass, climate)
    unit = hass.config.units.temperature_unit
    recipient = _registry_id(hass, source)
    if not recipient or (probe.recipient and probe.recipient != recipient):
        return False
    probe.recipient = recipient

    def available() -> bool:
        return (
            not link.interrupted
            and mqtt_connected(hass)
            and _devices(hass, uid, disabling) == (climate, source)
            and link.matches(hass, climate, source)
        )

    def internal() -> bool:
        return probe.confirmed and _reported(hass.states.get(source), "internal")

    def safe() -> bool:
        return (
            available()
            and hass.config.units.temperature_unit == unit
            and guard.can_restore()
            and internal()
            and all(
                trusted_input(hass, bindings or {}, name)
                and confirmed_closed(hass.states.get(name))
                for name in contacts
            )
            and (not record or native_state(hass, climate) is False)
        )

    # Even an optimistic external selection warrants requesting internal.
    # Its local echo cannot confirm the handoff or authorize heating.
    if not available() or not (state := _live(hass, source, allow_assumed=True)):
        return False
    if state.state not in ("internal", "external"):
        return False
    # AUTO may already have superseded external with an unconfirmed internal
    # request. Neither that reversal nor a second release proves delivery.
    switching = state.state == "external" or probe.require_report
    probe.confirmed = not switching and _reported(state, "internal")
    changed = link.changed

    @callback
    def report(event) -> None:
        if event.data["entity_id"] == source:
            if not _reported(event.data.get("new_state"), "internal"):
                probe.confirmed = False
            elif _reported(event.data.get("old_state"), "external") and available():
                probe.confirmed = True
        changed.set()

    # The room's own guard may have stopped. Observe the full probe exchange
    # so even a fault that clears in the same reply starts a settling period.
    with ExitStack() as listeners:
        listeners.callback(guard.start(lambda _: changed.set()))
        listeners.callback(
            async_track_state_change_event(hass, [source, climate, *contacts], report)
        )
        if switching:
            await hass.services.async_call(
                "select",
                "select_option",
                {"option": "internal"},
                target={"entity_id": source},
                blocking=True,
            )
        while not internal():
            if not available():
                return False
            await changed.wait()
            changed.clear()
        if not available():
            return False
        if target is None:
            return not saved and not record

        state = _live(hass, climate)
        if (
            not state
            or state.state not in ("heat", "off")
            or type(target) not in (int, float)
            or not isfinite(target)
            or (
                saved
                and (
                    saved.mode != "heat"
                    or saved.preset not in ("manual", "auto", "away")
                )
            )
        ):
            return False
        attrs = state.attributes
        if not within_limits(state.attributes, target):
            return False
        preset = saved.preset if saved else "manual"

        def restored() -> bool:
            if link.choice.target is not None:
                return link.choice.confirmed(_live(hass, climate))
            return bool(
                (current := _live(hass, climate))
                and current.state == "heat"
                and current.attributes.get("preset_mode") == preset
                and matches_target(reported_target(current.attributes), target)
            )

        if (
            saved
            and saved.deferred
            and (not saved.pause_confirmed or not saved.matches_pause(state))
        ):
            return False
        if restored():
            return True
        commands = []
        if saved and saved.action == "off" and state.state == "off":
            if attrs.get("preset_mode") != preset or not matches_target(
                reported_target(attrs), saved.temperature
            ):
                return False
            commands.append(("set_hvac_mode", {"hvac_mode": "heat"}))
            commands.append(("set_preset_mode", {"preset_mode": preset}))
        elif (
            saved
            and saved.action == "away"
            and state.state == "heat"
            and attrs.get("preset_mode") == "away"
        ):
            commands.append(("set_preset_mode", {"preset_mode": preset}))
        elif not record or not _scheduled(hass, record, state):
            return False

        commands.append(("set_temperature", {"temperature": target}))
        for service, data in commands:
            if link.choice.target is not None:
                # A newer request owns this E1. Keep the same bounded wait
                # for its report, even when HEAT still shows the old target.
                break
            if not safe():
                return False
            await hass.services.async_call(
                "climate", service, data, target={"entity_id": climate}, blocking=True
            )
        while not restored():
            if not safe():
                return False
            await changed.wait()
            changed.clear()
        return safe()


@callback
def async_clear_disabled_issue(hass: HomeAssistant, key: str) -> None:
    """A reloaded or permanently removed room no longer needs this warning."""
    ir.async_delete_issue(hass, DOMAIN, f"disable_recovery_{key}")


async def async_disable_room(
    hass: HomeAssistant,
    entry: ConfigEntry,
    members: Iterable[tuple[str, Mapping[str, str]]],
    edited: set[str],
    links: ReleaseLinks,
) -> None:
    """Wait for each stopped controller's last write before releasing its valve."""
    controllers = {v.key: v for v in entry.runtime_data.controllers.values()}

    async def disable(key: str, controls: Mapping[str, str]) -> None:
        async with controllers[key]._lock:
            await async_release(
                hass,
                key,
                controls,
                controls.get(CONF_UNIQUE_ID, entry.unique_id),
                entry.options[CONF_WINDOWS],
                disabling=entry,
                links=links,
                edited=edited,
                selection=controllers[key].feed.pending,
                ventilation=controllers[key].windows,
                bindings=entry.options.get(CONF_INPUT_BINDINGS),
            )

    await asyncio.gather(
        *(disable(key, controls) for key, controls in members if key in controllers)
    )


async def async_release(
    hass: HomeAssistant,
    key: str,
    controls: Mapping[str, str],
    uid: str | None,
    contacts: list[str],
    *,
    edited: set[str],
    links: ReleaseLinks,
    selection: PendingSelection | None,
    disabling: ConfigEntry | None = None,
    was_disabled: bool = False,
    ventilation: Ventilation | None = None,
    bindings: Mapping | None = None,
) -> None:
    """Restore one E1 under its existing unload or removal monitor."""
    windows, schedule = snapshot_store(hass, key), schedule_store(hass, key)
    climate, source = controls[CONF_CLIMATE], controls[CONF_SELECT]
    if devices := _devices(hass, uid, disabling):
        climate, source = devices
    # Keep the original selector identity even if the exchange is interrupted
    # before _handoff starts, including Disable followed by removal.
    memory = recovery_store(hass, key)
    # The room monitor has been watching since before the controller stopped.
    # A cached internal report is not evidence of an uninterrupted handoff.
    link = links.get(uid)
    if link is None:
        link = _ReleaseLink(interrupted=True)
    elif not link.matches(hass, climate, source):
        link.connection(False)
    if ventilation is not None:
        await ventilation.async_record_pause()
    if was_disabled and selection is None:
        # Read the previous handoff before deleting the E1's recovery data.
        probe = _Probe.from_disabled(await memory.async_load())
    else:
        probe = _Probe(
            selection.recipient if selection else link.selector_id,
            selection is not None,
        )
    if disabling is None:
        await memory.async_remove()
    await async_release_detector(
        hass,
        key,
        uid,
        climate,
        # Recheck ownership after renames. The handoff independently requires
        # the very same climate, device and switch registry IDs.
        lambda: _devices(hass, uid, disabling) is not None,
        edited=edited,
    )
    saved = record = target = None
    confirmed = False
    try:
        if data := await windows.async_load():
            saved = Snapshot.from_store(hass, key, data)
        if data := await schedule.async_load():
            record = TemporaryTarget(**data)
        if saved:
            target = saved.temperature_for(hass)
        if record and (not saved or saved.preset == "manual"):
            target = record.manual_for(hass)
        if not link.interrupted and _devices(hass, uid, disabling) == (
            climate,
            source,
        ):
            async with asyncio.timeout(_CONFIRM_SECONDS):
                confirmed = await _handoff(
                    hass,
                    uid,
                    climate,
                    source,
                    contacts,
                    saved,
                    record,
                    target,
                    disabling,
                    bindings,
                    probe,
                    link,
                )
    except (TimeoutError, HomeAssistantError, KeyError, ValueError, TypeError):
        # Service exception text may itself contain room identifiers and setpoints.
        confirmed = False

    if disabling is not None:
        previous = await memory.async_load()
        data = dict(previous) if isinstance(previous, dict) else {}
        data["handoff"] = {
            "recipient": list(probe.recipient) if probe.recipient else None,
            "confirmed": probe.confirmed and not link.interrupted,
        }
        await memory.async_save(data)

    if disabling is None or confirmed:
        async_clear_disabled_issue(hass, key)
    if not confirmed:
        details = {
            "climate": climate,
            "sensor": source,
            "mode": saved.mode if saved else "—",
            "preset": saved.preset if saved else "—",
            "temperature": f"{target:g} {hass.config.units.temperature_unit}"
            if type(target) in (int, float) and isfinite(target)
            else "—",
        }
        _LOGGER.warning("Aqara E1 handoff incomplete. See Home Assistant Repairs")
        # HA hides issues tied to disabled entries and deletes them on removal.
        issue = "disable_recovery" if disabling is not None else "removal_recovery"
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"{issue}_{key}",
            is_fixable=False,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key=issue,
            translation_placeholders=details,
        )
        if disabling is not None:
            # Preserve a previous acknowledgment even if the E1 went offline.
            # Never grant ownership to an unconfirmed pause on a second Disable.
            if saved and not saved.deferred:
                live_pause = (
                    mqtt_connected(hass)
                    and _devices(hass, uid, disabling) == (climate, source)
                    and saved.matches_pause(_live(hass, climate))
                )
                saved = replace(
                    saved,
                    deferred=True,
                    pause_confirmed=saved.pause_confirmed or live_pause,
                )
                await windows.async_save(asdict(saved))
            return
    # Never replay a stale cycle if this member is added again later.
    await windows.async_remove()
    await schedule.async_remove()
