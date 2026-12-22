"""One-shot handoff of the built-in detector temporarily suppressed by contacts."""

import asyncio
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import mqtt, persistent_notification
from homeassistant.const import (
    ENTITY_MATCH_ALL,
    EVENT_CALL_SERVICE,
    EVENT_HOMEASSISTANT_STOP,
    STATE_UNAVAILABLE,
)
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import target
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import CONF_WINDOWS, DOMAIN
from .discovery import mqtt_sibling
from .protection import CONF_PROTECTION, member_policy, protection_options

FIELD = "window_detection"
_SEND_SECONDS = 5
_CONFIRM_SECONDS = 15
_LATE_SECONDS = 60
_PENDING = HassKey[dict[str, Callable[[], None]]](f"{DOMAIN}.detector_returns")


@callback
def switch_command(data: Mapping) -> bool:
    """Generic homeassistant actions also dispatch the concrete switch service."""
    return data["domain"] == "switch" and data["service"] in (
        "turn_on",
        "turn_off",
        "toggle",
    )


async def async_targets_detector(hass: HomeAssistant, event: Event, name: str) -> bool:
    """Match the switch service's selection even for an OFF with no state change."""
    state = hass.states.get(name)
    if (
        not state
        or state.state == STATE_UNAVAILABLE
        or state.attributes.get("restored")
    ):
        return False

    # CALL_SERVICE carries the original data, before HA normalized the targets.
    data = cv.BASE_ENTITY_SCHEMA(dict(event.data["service_data"]))
    selection = target.TargetSelection(data)
    if data.get("entity_id") == ENTITY_MATCH_ALL:
        # Core 2026.10 does not support exclude. Later versions apply it to all.
        if "exclude" in data and name in target.async_extract_excluded_entity_ids(
            hass, selection
        ):
            return False
        # An all call is filtered per entity, unlike an explicit selection.
        required = {name}
    else:
        selected = target.async_extract_referenced_entity_ids(hass, selection)
        required = selected.referenced | selected.indirectly_referenced
        if name not in required:
            return False

    # The event precedes the service's permission check. A rejected request
    # must not cancel an otherwise valid handoff.
    if user_id := event.context.user_id:
        user = await hass.auth.async_get_user(user_id)
        if user is None:
            return False
        if not user.is_admin:
            return all(
                user.permissions.check_entity(key, POLICY_CONTROL) for key in required
            )
    return True


def _store(hass: HomeAssistant, key: str) -> Store:
    return Store(hass, 1, f"{DOMAIN}.detector.{key}", atomic_writes=True)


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
        self._pending: tuple[dict, datetime] | None = None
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
            self._pending = (identity, dt_util.utcnow() + timedelta(seconds=30))
        return self._context

    def cancel(self):
        self._pending = None

    def edited(self, context: Context):
        # Even another turn_off while already off expresses independent intent.
        if self.active and (not self._context or context.id != self._context.id):
            self._pending = None
            self._record = {"skip": True}

    def observe(self, name: str, *, report: bool = False):
        if not self.active:
            return
        value = _live(self.hass, name)
        if value == "off" and self._record is None:
            if self._pending:
                identity, until = self._pending
                if not report:
                    return
                if dt_util.utcnow() <= until and identity == _identity(
                    self.hass, self.uid, name
                ):
                    self._record = identity
            self._pending = None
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
    context: Context,
    valid: Callable[[], bool],
) -> Callable[[], None]:
    """Observe one command beyond room reload. Never retry a device write."""
    pending = hass.data.setdefault(_PENDING, {})
    registry = ir.async_get(hass)
    expected = registry.async_get_issue(DOMAIN, issue)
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
        if valid() and _live(hass, name) == "on":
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
        if await async_targets_detector(hass, event, name):
            stop()

    # Keep both deadlines relative to dispatch. No wait inside the room's
    # unload lock, and no config-entry listener left after the grace period.
    pending[issue] = stop
    cancel.extend(
        (
            async_track_state_change_event(hass, [name], check),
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
    name = mqtt_sibling(
        registry, registry.async_get(climate), "switch", "switch_window_detection"
    )

    def valid():
        return bool(
            name
            and mqtt.is_connected(hass)
            and owns()
            and _live(hass, climate) in ("heat", "off")
            and _identity(hass, uid, name) == data
        )

    if not valid() or _live(hass, name) not in ("on", "off"):
        _warn(hass, issue, climate)
        return
    if _live(hass, name) == "on":
        ir.async_delete_issue(hass, DOMAIN, issue)
        return

    context = Context()
    stop = _watch_return(hass, issue, climate, name, context, valid)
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
