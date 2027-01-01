"""Administrative editor, end-to-end through Core's WebSocket API."""

import asyncio

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.panel import async_setup_panel
from tests.test_identity import FIRST, SECOND, _withdraw
from tests.test_mqtt import (
    TOPIC,
    _advance,
    _commands,
    _discover_e1,
    _report,
    _respond,
    _set_room_inputs,
    _setup_e1,
    _setup_room,
)
from tests.test_panel import _week


async def _get(ws, entry_id="new"):
    await ws.send_json_auto_id({"type": f"{DOMAIN}/room/get", "entry_id": entry_id})
    result = await ws.receive_json()
    assert result["success"], result
    return result["result"]


def _message(draft, **extra):
    settings = extra.get("settings", draft["settings"])
    versions = draft["candidate_versions"]
    return {
        "candidate_versions": {
            name: versions[name]
            for field in ("thermostats", "temperature_sensors", "windows")
            for name in settings[field]
            if name in versions
        },
        "type": f"{DOMAIN}/room/save",
        **{k: draft[k] for k in ("entry_id", "version", "settings", "schedule")},
        **extra,
    }


async def _save(ws, draft, **extra):
    await ws.send_json_auto_id(_message(draft, **extra))
    return await ws.receive_json()


async def _start(hass, hass_ws_client):
    assert await async_setup_component(hass, "websocket_api", {})
    await async_setup_panel(hass)
    return await hass_ws_client()


async def test_new_and_existing(hass, mqtt_mock, hass_ws_client):
    """The first graphical save creates one real entry and subsequent saves update it."""
    await _discover_e1(hass)
    await _discover_e1(hass, "2")
    for topic in (TOPIC, TOPIC + "2"):
        await _report(hass, "external", topic=topic)
    _set_room_inputs(hass)
    ws = await _start(hass, hass_ws_client)
    draft = await _get(ws)
    assert draft["settings"]["thermostats"] == []
    assert not hass.config_entries.async_entries(DOMAIN)
    members = draft["candidates"]["thermostats"]
    assert [m["entity_id"] for m in members] == [
        "climate.radiator",
        "climate.radiator2",
    ]
    draft["settings"].update(
        thermostats=[m["entity_id"] for m in members],
        temperature_sensors=["sensor.right", "sensor.left"],
        temperature_mode="priority",
        windows=["binary_sensor.window"],
        sync_mode=True,
        sync_temperature=True,
    )
    uid = members[1]["unique_id"]
    draft["settings"]["protection"]["members"] = {uid: {"child_lock": "off"}}
    created = await _save(ws, draft, schedule=_week(False))
    assert created["success"], created
    result = created["result"]
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert result["entry_id"] == entry.entry_id
    assert result["settings"]["protection"]["members"][uid]["child_lock"] == "off"
    assert result["settings"]["temperature_sensors"] == ["sensor.right", "sensor.left"]
    assert result["schedule"] == _week(False)
    assert not (await _get(ws))["candidates"]["thermostats"]
    assert (await _save(ws, draft))["error"]["code"] == "conflict"
    original = entry.runtime_data
    result["settings"]["fallback_delay"] = 12
    result["settings"]["protection"]["delay"] = 60
    assert result["settings"]["protection"]["calibration_alerts"] is True
    result["settings"]["protection"]["calibration_alerts"] = False
    result["settings"]["close_delay"] = 47
    updated = await _save(ws, result)
    assert updated["success"], updated
    assert entry.runtime_data is not original and entry.state is ConfigEntryState.LOADED
    assert updated["result"] == await _get(ws, entry.entry_id)
    assert entry.options["fallback_delay"] == 12
    assert entry.options["protection"]["delay"] == 60
    assert entry.options["protection"]["calibration_alerts"] is False
    assert entry.options["close_delay"] == 47
    assert (await _save(ws, result))["error"]["code"] == "conflict"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_room_requires_admin(hass, hass_ws_client, hass_read_only_access_token):
    admin = await _start(hass, hass_ws_client)
    draft = await _get(admin)
    ws = await hass_ws_client(access_token=hass_read_only_access_token)
    for command in [{"type": f"{DOMAIN}/room/get", "entry_id": "new"}, _message(draft)]:
        await ws.send_json_auto_id(command)
        assert (await ws.receive_json())["error"]["code"] == "unauthorized"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_invalid_tabs_never_commit(hass, mqtt_mock, hass_ws_client):
    """One invalid field rejects all tabs without changing the valves."""
    entry = await _setup_room(hass, mqtt_mock)
    ws = await hass_ws_client()
    contacts = [f"binary_sensor.window_{i}" for i in range(6)]
    for name in contacts:
        hass.states.async_set(name, "off")
    draft = await _get(ws, entry.entry_id)
    before = dict(entry.options)
    mqtt_mock.async_publish.reset_mock()
    cases = [
        ("open_delay", 2, "invalid_settings"),
        ("close_delay", 3.5, "invalid_settings"),
        ("sync_mode", "true", "invalid_settings"),
        ("temperature_mode", "typo", "invalid_settings"),
        ("temperature_sensors", [], "invalid_temperature"),
        ("temperature_sensors", ["sensor.left", "sensor.left"], "duplicate"),
        (
            "temperature_sensors",
            ["sensor.radiator_external_temperature"],
            "invalid_temperature",
        ),
        ("windows", ["sensor.left"], "invalid_windows"),
        ("windows", contacts, "invalid_windows"),
        ("windows", ["binary_sensor.window"] * 6, "duplicate"),
        ("thermostats", ["climate.radiator2"], "missing_controls"),
        ("thermostats", ["climate.radiator"] * 2, "duplicate"),
        ("protection", {"members": {"wrong": {}}}, "invalid_protection"),
        ("protection", {"delay": 0}, "invalid_protection"),
        ("protection", {"calibration_alerts": "yes"}, "invalid_protection"),
        ("input_bindings", {}, "invalid_settings"),
    ]
    for field, value, code in cases:
        settings = {**draft["settings"], "fallback_delay": 4, field: value}
        result = await _save(ws, draft, settings=settings, schedule=_week())
        assert result["error"]["code"] == code, (field, result)
    assert (await _save(ws, draft, schedule={}))["error"]["code"] == "invalid_schedule"
    assert not _commands(mqtt_mock)
    assert entry.options == before
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("kind", ["temperature", "valve"])
async def test_changed_device_rejected(
    hass, mqtt_mock, entity_registry, hass_ws_client, kind
):
    entity_registry.async_get_or_create(
        "sensor", "test", "original", suggested_object_id="left"
    )
    entry = await _setup_e1(hass, mqtt_mock, "away")
    ws = await hass_ws_client()
    draft = await _get(ws, entry.entry_id)
    if kind == "temperature":
        entity_registry.async_update_entity("sensor.left", new_unique_id="foreign")
    else:
        entity_registry.async_update_entity("climate.radiator", new_unique_id="foreign")
    assert (await _save(ws, draft))["error"]["code"] == "conflict"
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("new", [False, True])
async def test_new_valves_must_be_native_off(hass, mqtt_mock, hass_ws_client, new):
    """The editor never takes over a device that has not joined a room yet."""
    if new:
        await _discover_e1(hass)
        await _report(hass, "external")
        _set_room_inputs(hass)
        ws = await _start(hass, hass_ws_client)
        entry_id = "new"
    else:
        existing = await _setup_e1(hass, mqtt_mock, "away")
        entry_id = existing.entry_id
        ws = await hass_ws_client()
    await _discover_e1(hass, "2")
    await _report(hass, "external", topic=TOPIC + "2", schedule=True)
    data = await _get(ws, entry_id)
    data["settings"].update(
        thermostats=[FIRST, SECOND], temperature_sensors=["sensor.left"]
    )
    mqtt_mock.async_publish.reset_mock()
    denied = await _save(ws, data, schedule=_week())
    assert denied["error"]["code"] == "native_schedule"
    assert not _commands(mqtt_mock)
    await _report(hass, "external", topic=TOPIC + "2", schedule=False)
    accepted = await _save(ws, data, schedule=_week())
    assert accepted["success"], accepted
    assert accepted["result"]["settings"]["thermostats"] == [FIRST, SECOND]
    assert accepted["result"]["schedule"] == _week()
    assert await hass.config_entries.async_unload(accepted["result"]["entry_id"])


async def test_lost_inputs_need_exact_confirmation(
    hass, mqtt_mock, entity_registry, hass_ws_client
):
    """A missing contact must not silently disappear during a protection edit."""
    entity_registry.async_get_or_create(
        "binary_sensor", "test", "window", suggested_object_id="window"
    )
    entry = await _setup_e1(hass, mqtt_mock, "off")
    ws = await hass_ws_client()
    entity_registry.async_remove("binary_sensor.window")
    hass.states.async_remove("binary_sensor.window")
    await hass.async_block_till_done()
    draft = await _get(ws, entry.entry_id)
    assert draft["hidden"] == ["binary_sensor.window"]
    assert draft["settings"]["windows"] == []
    draft["settings"]["protection"]["retries"] = 4
    for confirm in [[], ["sensor.left"]]:
        prompt = await _save(ws, draft, confirm=confirm)
        assert prompt["error"]["code"] == "confirm_removal"
        assert prompt["error"]["entities"] == ["binary_sensor.window"]
        assert entry.options["windows"] == ["binary_sensor.window"]
        assert "protection" not in entry.options
    success = await _save(ws, draft, confirm=prompt["error"]["entities"])
    assert success["success"], success
    assert entry.options["windows"] == []
    assert entry.options["protection"]["retries"] == 4
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_lost_valve_confirmation_and_live_interlock(
    hass, mqtt_mock, freezer, hass_ws_client
):
    entry = await _setup_room(hass, mqtt_mock, initial_target=23.5)
    ws = await hass_ws_client()
    hass.states.async_set("binary_sensor.window", "on")
    await _advance(hass, freezer, 241)

    async def draft():
        data = await _get(ws, entry.entry_id)
        uid = data["candidates"]["thermostats"][1]["unique_id"]
        data["settings"]["thermostats"] = [FIRST]
        del data["settings"]["protection"]["members"][uid]
        return data

    rejected = await _save(ws, await draft())
    assert rejected["error"]["code"] == "active_ventilation"
    await _withdraw(hass, "2")
    data = await draft()
    assert data["lost"] == [SECOND]
    prompt = await _save(ws, data)
    assert prompt["error"]["code"] == "confirm_removal"
    assert prompt["error"]["entities"] == [SECOND]
    assert entry.options["extra_thermostats"]
    response = await _save(ws, data, confirm=[SECOND])
    assert response["success"], response
    assert entry.options["extra_thermostats"] == []
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("replace", [False, True])
async def test_native_handoff_rechecks_before_commit(
    hass, mqtt_mock, entity_registry, hass_ws_client, replace
):
    """A new owner of a sensor name must cancel and roll back the schedule handoff."""
    entity_registry.async_get_or_create(
        "sensor", "test", "original", suggested_object_id="left"
    )
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external", schedule=True)
    ws = await hass_ws_client()
    draft = await _get(ws, entry.entry_id)
    room = entry.runtime_data
    before = dict(entry.options)
    _respond(hass, mqtt_mock)
    reply = mqtt_mock.async_publish.side_effect

    async def publish(topic, payload, *args, **kwargs):
        if replace and topic.endswith("/schedule") and payload == "false":
            entity_registry.async_update_entity("sensor.left", new_unique_id="other")
        await reply(topic, payload, *args, **kwargs)

    mqtt_mock.async_publish.side_effect = publish
    result = await _save(ws, draft, schedule=_week())
    commands = [
        value
        for topic, value, *_ in _commands(mqtt_mock)
        if topic.endswith("/schedule")
    ]
    if replace:
        assert result["error"]["code"] == "conflict", result
        assert commands == ["false", "true"]
        assert entry.options == before
    else:
        assert result["success"], result
        assert entry.options["schedule"] == _week()
        assert commands == ["false"]
    assert entry.runtime_data is room
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("new", [False, True])
async def test_two_editors_one_commit(hass, mqtt_mock, hass_ws_client, new):
    """Two tabs cannot create duplicate rooms or overwrite the first saved revision."""
    if new:
        await _discover_e1(hass)
        await _report(hass, "external")
        _set_room_inputs(hass)
        ws = await _start(hass, hass_ws_client)
        draft = await _get(ws)
        draft["settings"].update(
            thermostats=[FIRST], temperature_sensors=["sensor.left"]
        )
    else:
        existing = await _setup_e1(hass, mqtt_mock, "away")
        ws = await hass_ws_client()
        draft = await _get(ws, existing.entry_id)
    other = await hass_ws_client()
    replies = await asyncio.gather(
        *(
            _save(client, draft, settings={**draft["settings"], "open_delay": delay})
            for client, delay in ((ws, 4), (other, 5))
        )
    )
    (successful,) = [r for r in replies if r["success"]]
    (failed,) = [r for r in replies if not r["success"]]
    assert failed["error"]["code"] == "conflict"
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert successful["result"]["settings"]["open_delay"] == entry.options["open_delay"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_native_unavailable_allows_disable(hass, mqtt_mock, hass_ws_client):
    """Missing native diagnostics must not block turning off the HA program."""
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=_week())
    ws = await hass_ws_client()
    hass.states.async_set("switch.radiator", "unavailable")
    await hass.async_block_till_done()
    draft = await _get(ws, entry.entry_id)
    assert not draft["can_enable"]
    result = await _save(ws, draft)
    assert result["error"]["code"] == "unavailable"
    assert result["error"]["members"] == {FIRST: "unavailable"}
    result = await _save(ws, draft, schedule=_week(False))
    assert result["success"]
    assert entry.options["schedule"] == _week(False)
    assert await hass.config_entries.async_unload(entry.entry_id)
