"""A guarded, explicitly confirmed, one-valve calibration request from the card."""

from datetime import timedelta
from hashlib import sha256

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .discovery import mqtt_sibling
from .guard import calibration_state


@callback
def register_calibration(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, _calibrate)


def _reported(hass: HomeAssistant, name: str | None) -> State | None:
    """A state restored from disk or inferred from a command is not a report."""
    state = hass.states.get(name) if name else None
    if (
        not state
        or state.attributes.get("restored")
        or state.attributes.get("assumed_state")
    ):
        return None
    return state


def _revision(valve, item: er.RegistryEntry, button: str, reason: str) -> str | None:
    """Bind the confirmation to this E1, button and set of live reports."""
    hass = valve.hass
    registry = er.async_get(hass)
    if (
        valve.recovery.policy["calibration"] != "prompt"
        or valve.recovery.guard_settling
        or reason not in ("ok", "setup", "uncalibrated")
        or not (action := _reported(hass, button))
    ):
        return None

    # HA buttons report the previous press time, or unknown before the first
    # press. Neither value tells us whether calibration completed.
    if action.state != "unknown":
        try:
            pressed = dt_util.parse_datetime(action.state)
        except ValueError:
            return None
        if (
            not pressed
            or not pressed.tzinfo
            or pressed + timedelta(seconds=30) > dt_util.utcnow()
        ):
            return None

    reports = {}
    identity = [item.id, item.unique_id, button, registry.async_get(button).id]
    for key in ("calibrated", "setup", "valve_alarm"):
        name = mqtt_sibling(registry, item, "binary_sensor", key)
        report = _reported(hass, name)
        if not report or report.state not in ("on", "off"):
            return None
        reports[key] = report.state
        identity.extend(
            (registry.async_get(name).id, report.state, report.last_changed.isoformat())
        )
    if reports["valve_alarm"] != "off":
        return None
    # A healthy E1 can be recalibrated by hand. Do not start a fresh cycle
    # during recovery, or when setup contradicts the calibrated report.
    if reports["calibrated"] == "on" and (reports["setup"] != "off" or reason != "ok"):
        return None
    identity.extend((action.state, action.last_changed.isoformat()))
    return sha256(":".join(identity).encode()).hexdigest()


def card_health(valve) -> dict[str, str]:
    """Expose the condition and an opaque revision, never an arbitrary service."""
    health = valve.recovery.diagnostics()
    result = {"health": health["status"], "health_reason": health["reason"]}
    if valve.recovery.enabled:
        for field in ("child_lock", "valve_detection"):
            if valve.recovery.policy[field] in ("on", "off"):
                result[f"{field}_policy"] = valve.recovery.policy[field]
    climate = valve.windows.climate
    result["calibration_state"] = calibration_state(valve.hass, climate)
    registry = er.async_get(valve.hass)
    if (item := registry.async_get(climate)) and valve.identity.matches():
        for feature in ("calibrate", "button_calibrate"):
            if button := mqtt_sibling(registry, item, "button", feature):
                result["calibration_button"] = button
                if revision := _revision(valve, item, button, health["reason"]):
                    result["calibration_revision"] = revision
                break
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
        or (target := card_health(valve)).get("calibration_revision") != msg["revision"]
    ):
        connection.send_error(
            msg["id"], "unavailable", "Check the valve and its status"
        )
        return
    guard = room.sync.guard(name)
    guard.blocked()
    if guard.fault == "valve_alarm" or valve.recovery.guard_settling:
        connection.send_error(msg["id"], "busy", "Wait for the E1 to settle")
        return
    guard.hold()
    try:
        await hass.services.async_call(
            "button",
            "press",
            {},
            target={"entity_id": target["calibration_button"]},
            blocking=True,
            context=connection.context(msg),
        )
    except (HomeAssistantError, TimeoutError):
        connection.send_error(msg["id"], "unavailable", "Calibration request failed")
        return
    connection.send_result(msg["id"])
