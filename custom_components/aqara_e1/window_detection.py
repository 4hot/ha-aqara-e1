"""One-shot handoff of the built-in detector temporarily suppressed by contacts."""

import asyncio
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler
from homeassistant.const import (
    EVENT_CALL_SERVICE,
    EVENT_HOMEASSISTANT_STOP,
)
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_entity_registry_updated_event,
    async_track_state_change_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import CONF_EXTRA_THERMOSTATS, CONF_UNIQUE_ID, CONF_WINDOWS, DOMAIN
from .discovery import mqtt_sibling
from .mqtt_status import mqtt_connected
from .protection import CONF_PROTECTION, member_policy, protection_options
from .switch_targets import async_targeted_switches, switch_command

FIELD = "window_detection"
_SEND_SECONDS = 5
_CONFIRM_SECONDS = 15
_LATE_SECONDS = 60
_PENDING = HassKey[dict[str, Callable[[], None]]](f"{DOMAIN}.detector_returns")
type PendingOff = tuple[dict[str, str], datetime]


@contextmanager
def track_detector_edits(
    hass: HomeAssistant, uids: set[str | None]
) -> Iterator[set[str]]:
    """Keep watching while snapshots are loaded, flushed or removed."""
    registry = er.async_get(hass)
    edited: set[str] = set()

    async def command(event: Event) -> None:
        # A rename may occur while the room is unloading. Match the registry
        # identity stored in the snapshot, not an old or reused entity_id.
        candidates = {}
        for uid in uids:
            if not uid or not (
                climate := registry.async_get_entity_id("climate", "mqtt", uid)
            ):
                continue
            name = mqtt_sibling(
                registry,
                registry.async_get(climate),
                "switch",
                "switch_window_detection",
            )
            if name and (switch := registry.async_get(name)):
                candidates[name] = switch.id
        selected = await async_targeted_switches(hass, event, set(candidates))
        edited.update(candidates[name] for name in selected)

    unsubscribe = hass.bus.async_listen(
        EVENT_CALL_SERVICE, command, event_filter=switch_command
    )
    try:
        yield edited
    finally:
        unsubscribe()


def _store(hass: HomeAssistant, key: str) -> Store:
    return Store(hass, 1, f"{DOMAIN}.detector.{key}", atomic_writes=True)


async def async_keep_detector_edits(
    detectors: list["WindowOverride"], edited: set[str]
) -> None:
    """Persist all edits, including those arriving while a peer snapshot saves."""
    handled = set()
    while changes := edited - handled:
        handled.update(changes)
        for detector in detectors:
            await detector.async_keep_edits(changes)


def valve_owners(hass: HomeAssistant, uid: str) -> list[ConfigEntry]:
    """Find both primary and paired claims, including disabled rooms."""
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.unique_id == uid
        or any(
            member.get(CONF_UNIQUE_ID) == uid
            for member in entry.options.get(CONF_EXTRA_THERMOSTATS, [])
        )
    ]


def _identity(hass, uid, name):
    """Names may be reused. Require both registry entries and the same device."""
    registry = er.async_get(hass)
    climate = registry.async_get_entity_id("climate", "mqtt", uid) if uid else None
    item = registry.async_get(climate) if climate else None
    switch = registry.async_get(name) if name else None
    if (
        not item
        or item.disabled
        or not switch
        or mqtt_sibling(registry, item, "switch", "switch_window_detection") != name
    ):
        return None
    return {
        "uid": uid,
        "climate": item.id,
        "device": item.device_id,
        "switch": switch.id,
    }


def _live(hass, name):
    state = hass.states.get(name)
    if (
        state
        and not state.attributes.get("restored")
        and not state.attributes.get("assumed_state")
    ):
        return state.state
    return None


def automatic(options: Mapping, uid: str | None) -> bool:
    return bool(
        options.get(CONF_WINDOWS)
        and protection_options(options)["enabled"]
        and member_policy(options, uid)[FIELD] == "auto"
    )


def controls_detector(options: Mapping, uid: str | None) -> bool:
    """An explicit rule or active contact automation supersedes a return."""
    if not protection_options(options)["enabled"]:
        return False
    policy = member_policy(options, uid)[FIELD]
    return bool(options.get(CONF_WINDOWS)) if policy == "auto" else policy != "ignore"


class WindowOverride:
    """Only an observed ON → our OFF command → fresh OFF report grants ownership."""

    def __init__(self, hass, key, uid, entry):
        self.hass = hass
        self.key = key
        self.uid = uid
        self.active = automatic(entry.options, uid)
        if controls_detector(entry.options, uid):
            # A new policy can supersede an in-flight return without sending
            # any command, for example when the switch is already OFF.
            _cancel_return(hass, key)
        self._legacy = CONF_PROTECTION not in entry.options
        self._store = _store(hass, key)
        self._saved = self._record = None
        self.pending_off: PendingOff | None = None
        self._context: Context | None = None

    async def async_load(self):
        if self.active:
            data = await self._store.async_load()
            if isinstance(data, dict):
                self._saved = self._record = data

    def request(self, name: str) -> Context:
        """Called synchronously just before sending turn_off to a live ON switch."""
        self._context = Context()
        if self._record is None and (identity := _identity(self.hass, self.uid, name)):
            self.pending_off = (identity, dt_util.utcnow() + timedelta(seconds=30))
        return self._context

    def cancel(self):
        self.pending_off = None

    def expecting_off(self, name: str) -> bool:
        """A renamed control may acknowledge the same, still-live OFF request."""
        if not self.active or not self.pending_off:
            return False
        identity, until = self.pending_off
        return (
            self._record is None
            and dt_util.utcnow() <= until
            and identity == _identity(self.hass, self.uid, name)
        )

    def edited(self, context: Context):
        # Even another turn_off while already off expresses independent intent.
        if self.active and (not self._context or context.id != self._context.id):
            self.cancel()
            self._record = {"skip": True}

    async def async_keep_edits(self, switches: set[str]) -> None:
        """Veto a later return if the user intervened during snapshot I/O."""
        original = self._saved or (self.pending_off[0] if self.pending_off else None)
        switch = original.get("switch") if original else None
        if isinstance(switch, str) and switch in switches:
            self.cancel()
            self._record = {"skip": True}
            await self.async_flush()

    def observe(self, name: str, *, report: bool = False):
        if not self.active:
            return
        value = _live(self.hass, name)
        if value == "off" and self._record is None:
            if self.pending_off:
                if not report:
                    return
                if self.expecting_off(name):
                    self._record = self.pending_off[0]
            self.cancel()
            # This includes installations already OFF before upgrading.
            if self._record is None:
                self._record = {"skip": True}
        elif value == "on" and self._record:
            # A later independent change ends our right to restore the baseline.
            self._record = {"skip": True}
        elif value not in ("on", "off"):
            self.cancel()

    async def async_flush(self):
        while self._saved != self._record:
            record = self._record
            await self._store.async_save(record)
            self._saved = record
            if self._legacy and record.get("uid") and record == self._record:
                texts = await async_get_translations(
                    self.hass, self.hass.config.language, "issues", [DOMAIN]
                )
                key = f"component.{DOMAIN}.issues.detector_auto"
                climate = er.async_get(self.hass).async_get_entity_id(
                    "climate", "mqtt", self.uid
                )
                if climate and record == self._record:
                    persistent_notification.async_create(
                        self.hass,
                        texts[f"{key}.description"].format(climate=climate),
                        texts[f"{key}.title"],
                        f"{DOMAIN}_detector_{self.key}",
                    )


def _cancel_return(hass: HomeAssistant, key: str) -> None:
    if previous := hass.data.get(_PENDING, {}).get(f"detector_recovery_{key}"):
        previous()


def _warn(hass: HomeAssistant, issue: str, climate: str) -> None:
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue,
        is_fixable=False,
        is_persistent=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="detector_recovery",
        translation_placeholders={"climate": climate},
    )


def _watch_return(
    hass: HomeAssistant,
    issue: str,
    climate: str,
    name: str,
    climate_id: str,
    switch_id: str,
    context: Context,
    valid: Callable[[str], bool],
) -> Callable[[], None]:
    """Observe one command beyond room reload. Never retry a device write."""
    pending = hass.data.setdefault(_PENDING, {})
    registry = ir.async_get(hass)
    expected = registry.async_get_issue(DOMAIN, issue)
    entities = er.async_get(hass)
    cancel: list[Callable[[], None]] = []

    @callback
    def stop(*_) -> None:
        if pending.get(issue) is stop:
            del pending[issue]
        while cancel:
            cancel.pop()()

    @callback
    def check(event=None) -> bool:
        if pending.get(issue) is not stop:
            return True
        if registry.async_get_issue(DOMAIN, issue) is not expected:
            stop()
            return True
        if valid(name) and _live(hass, name) == "on":
            stop()
            ir.async_delete_issue(hass, DOMAIN, issue)
            return True
        return False

    @callback
    def timeout(now) -> None:
        nonlocal expected
        if not check():
            _warn(hass, issue, climate)
            expected = registry.async_get_issue(DOMAIN, issue)

    async def edited(event: Event) -> None:
        # A second OFF can express intent without changing the HA state.
        if event.context.id == context.id:
            return
        switch = entities.async_get(switch_id)
        if switch and await async_targeted_switches(hass, event, {switch.entity_id}):
            stop()

    @callback
    def renamed(event: Event) -> None:
        """Move just the listeners. Never renew a deadline or resend the command."""
        nonlocal climate, name, unwatch
        if pending.get(issue) is not stop or not event.data.get("old_entity_id"):
            return
        valve = entities.async_get(climate_id)
        switch = entities.async_get(switch_id)
        if valve and switch and (valve.entity_id, switch.entity_id) != (climate, name):
            unwatch()
            climate, name = valve.entity_id, switch.entity_id
            unwatch = watch()
            # The first live report under the new name may already be available.
            check()

    def watch() -> Callable[[], None]:
        # The detector can acknowledge On before the E1 is online. Recheck
        # identity, owner and live states when either entity comes back.
        pair = (climate, name)
        state = async_track_state_change_event(hass, pair, check)
        changes = async_track_entity_registry_updated_event(hass, pair, renamed)

        def detach() -> None:
            state()
            changes()

        return detach

    # Keep both deadlines relative to dispatch. No wait inside the room's
    # unload lock, and no config-entry listener left after the grace period.
    pending[issue] = stop
    unwatch = watch()
    cancel.extend(
        (
            lambda: unwatch(),
            hass.bus.async_listen(
                EVENT_CALL_SERVICE, edited, event_filter=switch_command
            ),
            hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, stop),
            async_call_later(hass, _CONFIRM_SECONDS, timeout),
            async_call_later(hass, _CONFIRM_SECONDS + _LATE_SECONDS, stop),
        )
    )
    return stop


async def async_release_detector(
    hass: HomeAssistant,
    key: str,
    uid: str | None,
    climate: str,
    owns: Callable[[], bool],
    *,
    edited: set[str],
    discard: bool = False,
) -> None:
    """Consume before writing. An offline valve or missing ACK requires manual review."""
    store = _store(hass, key)
    data = await store.async_load()
    if data is None:
        return
    issue = f"detector_recovery_{key}"
    _cancel_return(hass, key)
    await store.async_remove()
    persistent_notification.async_dismiss(hass, f"{DOMAIN}_detector_{key}")
    if discard or not isinstance(data, dict) or data.get("skip"):
        return

    registry = er.async_get(hass)
    if uid:
        # Storage I/O above can span a rename. Resolve again, then check the
        # original registry IDs both before dispatch and on the live reply.
        climate = registry.async_get_entity_id("climate", "mqtt", uid) or climate
    name = mqtt_sibling(
        registry, registry.async_get(climate), "switch", "switch_window_detection"
    )

    def same_valve(candidate: str) -> bool:
        return bool(
            mqtt_connected(hass)
            and _identity(hass, uid, candidate) == data
            and (current := registry.async_get(data["climate"]))
            and _live(hass, current.entity_id) in ("heat", "off")
        )

    if (
        not uid
        or not name
        or not owns()
        or not same_valve(name)
        or _live(hass, name) not in ("on", "off")
    ):
        _warn(hass, issue, climate)
        return
    # An authorized OFF may leave the state unchanged while storage is busy.
    # No await between this check and installing the acknowledgement listener.
    if data["switch"] in edited:
        return
    if _live(hass, name) == "on":
        ir.async_delete_issue(hass, DOMAIN, issue)
        return

    owners = valve_owners(hass, uid)
    if len(owners) > 1:
        _warn(hass, issue, climate)
        return
    original = owners[0] if owners else None

    def accept_reply(candidate: str) -> bool:
        # A disable or removal can end write authority during the grace period.
        # Only a reply from this detector without a new owner can resolve it.
        if not same_valve(candidate):
            return False
        current = valve_owners(hass, uid)
        return not current or (
            len(current) == 1
            and current[0] is original
            and (original.disabled_by is ConfigEntryDisabler.USER or owns())
        )

    context = Context()
    stop = _watch_return(
        hass,
        issue,
        climate,
        name,
        data["climate"],
        data["switch"],
        context,
        accept_reply,
    )
    try:
        async with asyncio.timeout(_SEND_SECONDS):
            await hass.services.async_call(
                "switch",
                "turn_on",
                {},
                target={"entity_id": name},
                blocking=True,
                context=context,
            )
    except (HomeAssistantError, TimeoutError):
        # A timed-out service may already have published to MQTT.
        pass
    except BaseException:
        stop()
        raise
