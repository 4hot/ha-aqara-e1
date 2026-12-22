"""One-shot handoff of the built-in detector temporarily suppressed by contacts."""

import asyncio
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta

from homeassistant.components import mqtt, persistent_notification
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import CONF_WINDOWS, DOMAIN
from .discovery import mqtt_sibling
from .protection import CONF_PROTECTION, member_policy, protection_options

FIELD = "window_detection"
_CONFIRM_SECONDS = 5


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


class WindowOverride:
    """Only an observed ON → our OFF command → fresh OFF report grants ownership."""

    def __init__(self, hass, key, uid, entry):
        self.hass = hass
        self.key = key
        self.uid = uid
        self.active = automatic(entry.options, uid)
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

    changed = asyncio.Event()

    @callback
    def report(event):
        changed.set()

    issue = f"detector_recovery_{key}"
    if valid() and _live(hass, name) == "off":
        unsubscribe = async_track_state_change_event(hass, [name], report)
        try:
            async with asyncio.timeout(_CONFIRM_SECONDS):
                await hass.services.async_call(
                    "switch", "turn_on", {}, target={"entity_id": name}, blocking=True
                )
                while valid() and _live(hass, name) == "off":
                    await changed.wait()
                    changed.clear()
        except (HomeAssistantError, TimeoutError):
            pass
        finally:
            unsubscribe()
    if valid() and _live(hass, name) == "on":
        ir.async_delete_issue(hass, DOMAIN, issue)
        return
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
