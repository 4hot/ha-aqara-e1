"""Authenticated room editor. Resolve every device again before committing."""

import asyncio
from hashlib import sha256

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.json import json_bytes

from . import config_flow as flow
from .const import (
    CONF_ACTION,
    CONF_CLIMATE,
    CONF_CLOSE_DELAY,
    CONF_EXTRA_THERMOSTATS,
    CONF_FALLBACK_DELAY,
    CONF_INPUT_BINDINGS,
    CONF_OPEN_DELAY,
    CONF_SCHEDULE,
    CONF_SYNC_MODE,
    CONF_SYNC_TEMPERATURE,
    CONF_TEMPERATURE_MODE,
    CONF_TEMPERATURES,
    CONF_UNIQUE_ID,
    CONF_WINDOWS,
    DEFAULT_FALLBACK_DELAY,
    DOMAIN,
)
from .discovery import bind_inputs, input_identity, trusted_input
from .mqtt_status import mqtt_connected
from .protection import (
    CONF_PROTECTION,
    member_policy,
    protection_options,
    validate_protection,
)
from .schedule import (
    async_disable_programs,
    empty_schedule,
    native_state,
    native_switch,
    validate_schedule,
)

_HEADS = "thermostats"
_DEFAULTS = {
    CONF_SYNC_TEMPERATURE: False,
    CONF_SYNC_MODE: False,
    CONF_TEMPERATURE_MODE: "average",
    CONF_FALLBACK_DELAY: DEFAULT_FALLBACK_DELAY,
    CONF_ACTION: "away",
    CONF_OPEN_DELAY: 3,
    CONF_CLOSE_DELAY: 20,
}
_INPUTS = {CONF_TEMPERATURES: "sensor", CONF_WINDOWS: "binary_sensor"}


class RoomError(Exception):
    """Machine-readable errors for the localized editor."""

    def __init__(self, code: str, **details) -> None:
        super().__init__(code)
        self.code = code
        self.details = details


def _members(entry: ConfigEntry | None) -> dict:
    if entry is None or CONF_CLIMATE not in entry.data:
        return {}
    return {
        entry.data[CONF_CLIMATE]: entry.unique_id,
        **{
            v[CONF_CLIMATE]: v[CONF_UNIQUE_ID]
            for v in entry.options.get(CONF_EXTRA_THERMOSTATS, [])
        },
    }


def _name(hass, entity_id):
    state = hass.states.get(entity_id)
    return state.name if state else entity_id


def snapshot(hass: HomeAssistant, entry: ConfigEntry | None) -> dict:
    """Track the room separately from devices that the user could add."""
    registry = er.async_get(hass)
    thermostats = flow._thermostats(hass)
    selected = _members(entry)
    options = entry.options if entry else {}
    used = {}
    for other in hass.config_entries.async_entries(DOMAIN):
        if other is not entry:
            used.update(_members(other))
    choices = dict(selected)
    for name, valve in thermostats.items():
        if (
            name not in used
            and valve.unique_id not in used.values()
            and flow._controls(hass, valve)
        ):
            choices.setdefault(name, valve.unique_id)
    identities = []
    candidates = {_HEADS: []}
    for name, uid in sorted(choices.items()):
        valve = thermostats.get(name)
        valid = valve is not None and valve.unique_id == uid
        identities.append(
            (
                name,
                input_identity(valve) if valve else None,
                flow._controls(hass, valve) if valid else None,
            )
        )
        candidates[_HEADS].append(
            {
                "entity_id": name,
                "unique_id": uid,
                "name": _name(hass, name) if valid else name,
                "native": native_state(hass, name) if valid else None,
                "native_entity_id": native_switch(hass, name) if valid else None,
            }
        )
    settings = {k: options.get(k, default) for k, default in _DEFAULTS.items()}
    settings[_HEADS] = list(selected)
    policy = protection_options(options)
    policy["members"] = {
        uid: member_policy(options, uid) for uid in selected.values() if uid
    }
    settings[CONF_PROTECTION] = policy
    excluded = {item.device_id for item in thermostats.values()}
    hidden = []
    for field, domain in _INPUTS.items():
        offered = {}
        names = {state.entity_id for state in hass.states.async_all(domain)}
        if field == CONF_TEMPERATURES:
            # Keep registered probes selectable before their first live report.
            names.update(
                item.entity_id
                for item in registry.entities.values()
                if item.domain == domain
            )
        for name in names:
            item = registry.async_get(name)
            if item and (
                item.disabled or item.platform == DOMAIN or item.device_id in excluded
            ):
                continue
            if field == CONF_TEMPERATURES and not flow._is_temperature(hass, name):
                continue
            offered[name] = _name(hass, name)
            identities.append((name, input_identity(item) if item else None))
        candidates[field] = [
            {"entity_id": name, "name": offered[name]} for name in sorted(offered)
        ]
        settings[field] = []
        for name in options.get(field, []):
            if name in offered and trusted_input(
                hass, options.get(CONF_INPUT_BINDINGS, {}), name
            ):
                settings[field].append(name)
            else:
                hidden.append(name)
    lost = (
        list(flow._lost_extras(hass, entry, [entry.data[CONF_CLIMATE]]))
        if entry
        else []
    )
    # The room revision covers every current binding, even if a draft removes it.
    # An unselected candidate only matters once the user adds it to the draft.
    bound = set(selected)
    for field in _INPUTS:
        bound.update(options.get(field, []))
    bindings = sorted(item for item in identities if item[0] in bound)
    token = [entry.as_dict() if entry else "new", bindings, hidden, lost]
    candidate_versions = {
        item[0]: sha256(json_bytes(item)).hexdigest()
        for item in identities
        if item[0] not in bound
    }
    connected = entry.runtime_data.connected if entry else mqtt_connected(hass)
    return {
        "entry_id": entry.entry_id if entry else "new",
        "title": entry.title if entry else "",
        "version": sha256(json_bytes(token)).hexdigest(),
        "schedule": options.get(CONF_SCHEDULE, empty_schedule()),
        "members": entry.runtime_data.schedule_members() if entry else [],
        "can_enable": entry.runtime_data.can_enable_schedule() if entry else connected,
        "mqtt_connected": connected,
        "settings": settings,
        "candidates": candidates,
        "candidate_versions": candidate_versions,
        "hidden": hidden,
        "lost": lost,
    }


def _current(room: dict, msg: dict) -> bool:
    """Recheck additions as well as current bindings across a native handoff."""
    return room["version"] == msg["version"] and all(
        room["candidate_versions"].get(name) == revision
        for name, revision in msg.get("candidate_versions", {}).items()
    )


def _validate(hass, entry, original, msg):
    """Use the same ownership, removal and binding rules as the HA wizard."""
    raw = msg["settings"]
    if not isinstance(raw, dict) or raw.keys() != original["settings"].keys():
        raise RoomError("invalid_settings")
    for key in (_HEADS, *_INPUTS):
        if not isinstance(raw[key], list) or not all(
            isinstance(v, str) for v in raw[key]
        ):
            raise RoomError("invalid_settings")
        # Even helpers without a registry ID have a revision. Never silently
        # bind a new owner of the same name when the editor omitted its token.
        for name in raw[key]:
            if name in original["candidate_versions"] and name not in msg.get(
                "candidate_versions", {}
            ):
                raise RoomError("conflict")
    if any(type(raw[k]) is not type(v) for k, v in _DEFAULTS.items()):
        raise RoomError("invalid_settings")
    if (
        raw[CONF_TEMPERATURE_MODE] not in ("average", "priority")
        or raw[CONF_ACTION] not in ("off", "away")
        or not 1 <= raw[CONF_FALLBACK_DELAY] <= 60
        or not 3 <= raw[CONF_OPEN_DELAY] <= 5
        or not 1 <= raw[CONF_CLOSE_DELAY] <= 60
    ):
        raise RoomError("invalid_settings")
    selected = raw[_HEADS]
    if entry and selected[:1] != [entry.data[CONF_CLIMATE]]:
        raise RoomError("missing_controls")
    lost = flow._lost_extras(hass, entry, selected) if entry else ()
    removed = set(_members(entry)) - set(selected)
    if entry and not removed.issubset(entry.runtime_data.controllers):
        raise RoomError("unavailable")
    try:
        schedule = validate_schedule(msg["schedule"])
    except ValueError as exc:
        raise RoomError("invalid_schedule") from exc
    devices, error = flow._resolve(
        hass,
        flow._thermostats(hass),
        selected,
        entry,
        lost,
        schedule_enabled=schedule["enabled"],
    )
    if error:
        raise RoomError(error)
    for field in _INPUTS:
        if set(raw[field]) - {c["entity_id"] for c in original["candidates"][field]}:
            raise RoomError(
                "invalid_temperature"
                if field == CONF_TEMPERATURES
                else "invalid_windows"
            )
    values = {k: raw[k] for k in (*_DEFAULTS, *_INPUTS)}
    ids = {**flow._input_ids(hass, "sensor"), **flow._input_ids(hass, "binary_sensor")}
    if errors := flow._validate(hass, values, ids):
        raise RoomError(next(iter(errors.values())))
    try:
        values[CONF_PROTECTION] = validate_protection(
            raw[CONF_PROTECTION], {item[CONF_UNIQUE_ID] for item in devices}
        )
    except ValueError as exc:
        raise RoomError("invalid_protection") from exc
    values[CONF_SCHEDULE] = schedule
    confirm = sorted([*lost, *original["hidden"]])
    if sorted(msg.get("confirm", [])) != confirm:
        raise RoomError("confirm_removal", entities=confirm)
    if len(devices) > 1 or (entry and CONF_EXTRA_THERMOSTATS in entry.options):
        values[CONF_EXTRA_THERMOSTATS] = devices[1:]
    # Avoid a needless reload of older rooms just to persist new defaults.
    options = dict(entry.options) if entry else {}
    for field, value in values.items():
        if not entry or field in options or value != original["settings"].get(field):
            options[field] = value
    bind_inputs(hass, options, values)
    return devices, options


async def _schedule(hass, entry, devices, msg):
    """Do not write to newly selected or removed E1s during a schedule handoff."""
    members = _members(entry)
    added = [d[CONF_CLIMATE] for d in devices if d[CONF_CLIMATE] not in members]
    if added and (
        not mqtt_connected(hass)
        or any(native_state(hass, name) is not False for name in added)
    ):
        raise RoomError("native_schedule")
    if not entry:
        return
    room = entry.runtime_data
    names = [d[CONF_CLIMATE] for d in devices]
    retained = [name for name in names if name in members]

    def valid():
        if (
            hass.config_entries.async_get_entry(entry.entry_id) is not entry
            or entry.state is not ConfigEntryState.LOADED
            or entry.runtime_data is not room
            or not room.online()
            or not _current(snapshot(hass, entry), msg)
            or any(native_state(hass, name) is not False for name in added)
        ):
            return False
        lost = flow._lost_extras(hass, entry, names)
        return (
            flow._resolve(
                hass, flow._thermostats(hass), names, entry, lost, schedule_enabled=True
            )[0]
            == devices
        )

    outcomes = {}
    for name in retained:
        if (
            not room.online()
            or not room.trusted(name)
            or native_state(hass, name) is None
        ):
            outcomes[name] = "unavailable"
    if outcomes:
        raise RoomError("unavailable", members=outcomes)
    try:
        confirmed = await async_disable_programs(
            hass,
            retained,
            owns=lambda name: room.online() and room.trusted(name),
            valid=valid,
            outcomes=outcomes,
        )
    except (HomeAssistantError, TimeoutError) as exc:
        raise RoomError("unavailable", members=outcomes) from exc
    if not valid():
        raise RoomError("conflict", members=outcomes)
    if not confirmed:
        raise RoomError("native_active", members=outcomes)


async def _update(hass, entry, options):
    """Wait for the normal update listener, without triggering a second reload."""
    old_room = entry.runtime_data
    needs_reload = any(
        options.get(k) != entry.options.get(k)
        for k in set(options) | set(entry.options)
        if k != CONF_SCHEDULE
    )
    if not needs_reload:
        hass.config_entries.async_update_entry(entry, options=options)
        return
    ready = asyncio.Event()

    @callback
    def changed(change, current):
        if current is entry and (
            entry.state
            in (
                ConfigEntryState.SETUP_ERROR,
                ConfigEntryState.SETUP_RETRY,
                ConfigEntryState.FAILED_UNLOAD,
            )
            or (
                entry.state is ConfigEntryState.LOADED
                and entry.runtime_data is not old_room
            )
        ):
            ready.set()

    unsub = async_dispatcher_connect(
        hass, config_entries.SIGNAL_CONFIG_ENTRY_CHANGED, changed
    )
    try:
        if hass.config_entries.async_update_entry(entry, options=options):
            async with asyncio.timeout(30):
                await ready.wait()
    except TimeoutError as exc:
        raise RoomError("reload_failed", entry_id=entry.entry_id) from exc
    finally:
        unsub()


async def save(hass: HomeAssistant, entry: ConfigEntry | None, msg: dict) -> dict:
    """Validate a revision of all tabs before any device or storage operation."""
    original = snapshot(hass, entry)
    if not _current(original, msg):
        raise RoomError("conflict")
    devices, options = _validate(hass, entry, original, msg)
    if options[CONF_SCHEDULE]["enabled"]:
        await _schedule(hass, entry, devices, msg)
    if entry is None:
        try:
            entry = await flow.async_create_room(hass, devices, options)
        except ValueError as exc:
            code = "native_schedule" if str(exc) == "native_schedule" else "conflict"
            raise RoomError(code) from exc
    else:
        await _update(hass, entry, options)
        if entry.options != options:
            raise RoomError("conflict")
    if entry.state is not ConfigEntryState.LOADED:
        raise RoomError("reload_failed", entry_id=entry.entry_id)
    return snapshot(hass, entry)
