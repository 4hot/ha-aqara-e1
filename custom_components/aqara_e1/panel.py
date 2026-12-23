"""Administrative room and schedule editors for Home Assistant."""

import asyncio
from hashlib import sha256
from pathlib import Path
from weakref import WeakValueDictionary

import probatio
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.websocket_api.messages import error_message
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.json import json_bytes
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_when_setup
from homeassistant.util.hass_dict import HassKey

from . import room_api
from .card_resource import async_register_card
from .const import CONF_SCHEDULE, DOMAIN, PANEL_PATH
from .schedule import empty_schedule, validate_schedule

_EDITOR_URL = f"/{DOMAIN}_static/editor.js"
_SAVE_LOCKS: HassKey[WeakValueDictionary[str, asyncio.Lock]] = HassKey(
    f"{DOMAIN}.schedule_locks"
)
_ROOM_LOCK: HassKey[asyncio.Lock] = HassKey(f"{DOMAIN}.room_lock")


async def async_setup_panel(hass: HomeAssistant) -> None:
    """Register once per integration, even if several rooms are configured."""
    if _SAVE_LOCKS in hass.data:
        return
    hass.data[_SAVE_LOCKS] = WeakValueDictionary()
    hass.data[_ROOM_LOCK] = asyncio.Lock()
    websocket_api.async_register_command(hass, _get)
    websocket_api.async_register_command(hass, _save)
    websocket_api.async_register_command(hass, _get_room)
    websocket_api.async_register_command(hass, _save_room)
    # Headless installations still run the schedule and can use the API.
    async_when_setup(hass, "frontend", _register_editor)


async def _register_editor(hass: HomeAssistant, component: str) -> None:
    """Serve the editor and its icon. All room data requires authenticated WS."""
    version = (await async_get_integration(hass, DOMAIN)).version
    await async_register_card(hass, version)
    root = Path(__file__).parent
    # A plain browser <img> cannot add the authorization header needed by
    # /api/brands. Expose only the public PNG shipped with the editor.
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                _EDITOR_URL, str(root / "frontend/editor.js"), cache_headers=False
            ),
            StaticPathConfig(
                f"/{DOMAIN}_static/icon.png",
                str(root / "brand/icon.png"),
                cache_headers=False,
            ),
        ]
    )
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name=PANEL_PATH,
        module_url=f"{_EDITOR_URL}?v={version}",
        require_admin=True,
    )


def _version(entry: ConfigEntry) -> str:
    """Cover group membership and all options, even for same-timestamp writes."""
    return sha256(json_bytes(entry.as_dict())).hexdigest()


def _loaded_entry(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> ConfigEntry | None:
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if not entry or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Room not found")
        return None
    if entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], "unavailable", "Room is not loaded")
        return None
    return entry


def _payload(entry: ConfigEntry) -> dict:
    room = entry.runtime_data
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "version": _version(entry),
        "schedule": entry.options.get(CONF_SCHEDULE, empty_schedule()),
        "members": room.schedule_members(),
        "can_enable": room.can_enable_schedule(),
        "mqtt_connected": room.connected,
    }


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/schedule/get", probatio.Required("entry_id"): str}
)
@websocket_api.require_admin
@callback
def _get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Return settings for the requested E1 group only."""
    if entry := _loaded_entry(hass, connection, msg):
        connection.send_result(msg["id"], _payload(entry))


@websocket_api.websocket_command(
    {"type": f"{DOMAIN}/room/get", probatio.Required("entry_id"): str}
)
@websocket_api.require_admin
@callback
def _get_room(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Return one complete draft, or a fresh draft for initial setup."""
    entry = None
    if msg["entry_id"] != "new" and not (entry := _loaded_entry(hass, connection, msg)):
        return
    connection.send_result(msg["id"], room_api.snapshot(hass, entry))


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/room/save",
        probatio.Required("entry_id"): str,
        probatio.Required("version"): str,
        probatio.Required("settings"): object,
        probatio.Required("schedule"): object,
        probatio.Optional("confirm"): [str],
        probatio.Optional("candidate_versions"): {str: str},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _save_room(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Serialize claims across rooms and share the single-room schedule lock."""
    locks = hass.data[_SAVE_LOCKS]
    key = msg["entry_id"]
    async with (
        hass.data[_ROOM_LOCK],
        locks.setdefault(key, asyncio.Lock()),
    ):
        entry = None
        if key != "new" and not (entry := _loaded_entry(hass, connection, msg)):
            return
        try:
            result = await room_api.save(hass, entry, msg)
        except room_api.RoomError as exc:
            reply = error_message(msg["id"], exc.code, str(exc))
            reply["error"].update(exc.details)
            connection.send_message(reply)
            return
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        "type": f"{DOMAIN}/schedule/save",
        probatio.Required("entry_id"): str,
        probatio.Required("version"): str,
        probatio.Required("schedule"): object,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _save(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Check editor revision before device commands and again before committing."""
    lock = hass.data[_SAVE_LOCKS].setdefault(msg["entry_id"], asyncio.Lock())
    async with lock:
        if not (entry := _loaded_entry(hass, connection, msg)):
            return
        if _version(entry) != msg["version"]:
            connection.send_error(msg["id"], "conflict", "Room settings have changed")
            return
        try:
            schedule = validate_schedule(msg["schedule"])
        except ValueError:
            connection.send_error(msg["id"], "invalid_schedule", "Invalid schedule")
            return

        # Disabling the plan must remain possible when a valve is offline.
        if schedule["enabled"]:
            room = entry.runtime_data
            outcomes: dict[str, str] = {}

            def valid() -> bool:
                return (
                    hass.config_entries.async_get_entry(entry.entry_id) is entry
                    and entry.state is ConfigEntryState.LOADED
                    and entry.runtime_data is room
                    and _version(entry) == msg["version"]
                )

            def reject(code: str, message: str) -> None:
                # The editor localizes these machine-readable results by member.
                reply = error_message(msg["id"], code, message)
                reply["error"]["members"] = outcomes
                connection.send_message(reply)

            try:
                if not room.can_enable_schedule():
                    for member in room.schedule_members():
                        if not room.connected or member["native"] is None:
                            outcomes[member["entity_id"]] = "unavailable"
                    reject("unavailable", "Check MQTT switches")
                    return
                confirmed = await room.async_disable_native(
                    valid=valid, outcomes=outcomes
                )
            except (HomeAssistantError, TimeoutError):
                reject("unavailable", "Thermostat unavailable")
                return

            if not valid():
                reject("conflict", "Room changed during save")
                return
            if not confirmed:
                reject("native_active", "Could not disable all built-in schedules")
                return

        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_SCHEDULE: schedule}
        )
        connection.send_result(msg["id"], _payload(entry))
