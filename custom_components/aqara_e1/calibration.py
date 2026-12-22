"""A guarded, explicitly confirmed, one-valve calibration request from the card."""

from datetime import timedelta
from hashlib import sha256

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .discovery import mqtt_sibling


@callback
def register_calibration(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, _calibrate)


def _target(valve) -> tuple[str, str] | None:
    """Re-resolve the button and bind confirmation to this device and incident."""
    hass = valve.hass
    registry = er.async_get(hass)
    item = registry.async_get(valve.windows.climate)
    if (
        not item
        or not valve.identity.matches()
        or valve.recovery.policy["calibration"] != "prompt"
    ):
        return None
    reason = valve.recovery.diagnostics()["reason"]
    if reason not in ("setup", "uncalibrated"):
        return None
    key, expected = ("setup", "on") if reason == "setup" else ("calibrated", "off")
    diagnostic = mqtt_sibling(registry, item, "binary_sensor", key)
    state = hass.states.get(diagnostic) if diagnostic else None
    if not state or state.state != expected or state.attributes.get("restored"):
        return None
    alarm = mqtt_sibling(registry, item, "binary_sensor", "valve_alarm")
    if alarm and not hass.states.is_state(alarm, "off"):
        return None
    for feature in ("calibrate", "button_calibrate"):
        button = mqtt_sibling(registry, item, "button", feature)
        if not button or not (action := hass.states.get(button)):
            continue
        if action.state == "unavailable" or action.attributes.get("restored"):
            continue
        try:
            pressed = dt_util.parse_datetime(action.state)
        except ValueError:
            continue
        if (
            pressed
            and pressed.tzinfo
            and pressed + timedelta(seconds=30) > dt_util.utcnow()
        ):
            return None
        identity = f"{item.id}:{item.unique_id}:{button}:{action.state}:{key}:{state.last_changed.isoformat()}"
        return button, sha256(identity.encode()).hexdigest()
    return None


def card_health(valve) -> dict[str, str]:
    """Expose the condition and an opaque revision, never an arbitrary service."""
    health = valve.recovery.diagnostics()
    result = {"health": health["status"], "health_reason": health["reason"]}
    if valve.recovery.enabled:
        for field in ("child_lock", "valve_detection"):
            if valve.recovery.policy[field] in ("on", "off"):
                result[f"{field}_policy"] = valve.recovery.policy[field]
    if health["reason"] in ("setup", "uncalibrated") and (target := _target(valve)):
        result["calibration_revision"] = target[1]
    return result


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/calibrate",
        probatio.Required("entry_id"): str,
        probatio.Required("climate"): str,
        probatio.Required("revision"): str,
        probatio.Required("mounted"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _calibrate(hass, connection, msg) -> None:
    """No retry and no automation path. A service ACK does not imply calibration."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    name = msg["climate"]
    if (
        msg["mounted"] is not True
        or not entry
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
        or not (room := entry.runtime_data).online()
        or not (valve := room.controllers.get(name))
        or not (target := _target(valve))
        or target[1] != msg["revision"]
    ):
        connection.send_error(
            msg["id"], "unavailable", "Check the valve and its status"
        )
        return
    guard = room.sync.guard(name)
    guard.blocked()
    if guard.fault == "valve_alarm" or (guard.until and dt_util.utcnow() < guard.until):
        connection.send_error(msg["id"], "busy", "Wait for the E1 to settle")
        return
    guard.hold()
    try:
        await hass.services.async_call(
            "button",
            "press",
            {},
            target={"entity_id": target[0]},
            blocking=True,
            context=connection.context(msg),
        )
    except (HomeAssistantError, TimeoutError):
        connection.send_error(msg["id"], "unavailable", "Calibration request failed")
        return
    connection.send_result(msg["id"])
