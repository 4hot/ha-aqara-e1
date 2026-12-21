"""Verify the installed schedule panel and authenticated WebSocket contract."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component

from custom_components.aqara_e1.const import CONF_SCHEDULE, DOMAIN, PANEL_PATH
from custom_components.aqara_e1.panel import async_setup_panel
from tests.ha import MockConfigEntry, mock_component
from tests.test_mqtt import TOPIC, _advance, _commands, _report, _setup_e1, _setup_room


def _week(enabled=True):
    return {
        "enabled": enabled,
        "week": [[], [], [[600, 840, 21], [1080, 1200, 23]], [], [], [], []],
    }


def _command(entry, *, version=None, schedule=None):
    msg = {"entry_id": entry.entry_id, "type": f"{DOMAIN}/schedule/get"}
    if version is not None:
        msg.update(type=f"{DOMAIN}/schedule/save", version=version, schedule=schedule)
    return msg


async def _call(ws, entry, **kwargs):
    await ws.send_json_auto_id(_command(entry, **kwargs))
    return await ws.receive_json()


@pytest.fixture
async def room_entry(hass):
    """Use a real config entry with only the native device I/O simulated."""
    assert await async_setup_component(hass, "websocket_api", {})
    await async_setup_panel(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={"sync_mode": True},
        state=ConfigEntryState.LOADED,
        title="t2 + t3",
    )
    entry.add_to_hass(hass)
    entry.runtime_data = Mock(
        connected=True,
        schedule_members=Mock(return_value=[]),
        can_enable_schedule=Mock(return_value=True),
        async_disable_native=AsyncMock(return_value=True),
    )
    return entry


async def test_packaged_editor(hass, hass_client_no_auth, monkeypatch):
    """Exercise Home Assistant's panel_custom registration and HTTP file server."""
    assert await async_setup_component(hass, "websocket_api", {})
    mock_component(hass, "frontend")
    monkeypatch.setattr(frontend, "add_extra_js_url", Mock())
    register = Mock(wraps=frontend.async_register_built_in_panel)
    monkeypatch.setattr(frontend, "async_register_built_in_panel", register)
    await async_setup_panel(hass)
    await async_setup_panel(hass)
    await hass.async_block_till_done()
    assert frontend.async_panel_exists(hass, PANEL_PATH)
    register.assert_called_once()
    panel = register.call_args.kwargs
    assert panel["require_admin"] and panel["sidebar_title"] is None
    config = panel["config"]["_panel_custom"]
    assert config["name"] == PANEL_PATH and not config["embed_iframe"]
    assert "?v=" in config["module_url"]
    client = await hass_client_no_auth()
    response = await client.get(config["module_url"])
    assert response.status == 200 and "javascript" in response.content_type
    module = Path(__file__).parents[1] / "custom_components" / DOMAIN / "frontend"
    assert await response.read() == await hass.async_add_executor_job(
        (module / "editor.js").read_bytes
    )

    version = config["module_url"].partition("?v=")[2]
    icon = await client.get(f"/{DOMAIN}_static/icon.png?v={version}")
    assert icon.status == 200 and icon.content_type == "image/png"
    assert await icon.read() == await hass.async_add_executor_job(
        (module.parent / "brand/icon.png").read_bytes
    )
    assert (await client.get(f"/{DOMAIN}_static/manifest.json")).status == 404


@pytest.mark.parametrize("pair", [False, True])
async def test_editor_room_roundtrip(hass, hass_ws_client, mqtt_mock, pair):
    """A save must never return the temporary state of a room being reloaded."""
    entry = (
        await _setup_room(hass, mqtt_mock)
        if pair
        else await _setup_e1(hass, mqtt_mock, "away")
    )
    room = entry.runtime_data
    ws = await hass_ws_client()
    initial = (await _call(ws, entry))["result"]
    assert initial["entry_id"] == entry.entry_id
    assert initial["schedule"] == {"enabled": False, "week": [[] for _ in range(7)]}
    assert initial["can_enable"] and initial["mqtt_connected"]
    assert len(initial["members"]) == 1 + pair
    member = initial["members"][0]
    assert member["entity_id"] == "climate.radiator" and member["native"] is False
    assert member["manual"] == 22.5 and member["name"]
    assert member["native_entity_id"] == "switch.radiator"
    before = dict(entry.options)
    current = initial
    for enabled in (True, False):
        response = await _call(
            ws, entry, version=current["version"], schedule=_week(enabled)
        )
        assert response["success"]
        reply = response["result"]
        assert reply["can_enable"] and reply["mqtt_connected"]
        assert reply["members"] == initial["members"]
        await hass.async_block_till_done()
        assert entry.runtime_data is room
        assert entry.state is ConfigEntryState.LOADED
        assert dict(entry.options) == {**before, CONF_SCHEDULE: _week(enabled)}
        current = (await _call(ws, entry))["result"]
        assert current["schedule"] == _week(enabled)
        assert current == reply
        assert current["version"] != initial["version"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_require_admin(room_entry, hass_ws_client, hass_read_only_access_token):
    ws = await hass_ws_client(access_token=hass_read_only_access_token)
    get = await _call(ws, room_entry)
    save = await _call(ws, room_entry, version="bad", schedule=_week())
    assert get["error"]["code"] == save["error"]["code"] == "unauthorized"
    room_entry.runtime_data.async_disable_native.assert_not_awaited()


async def test_missing_and_unloaded_rooms(hass, room_entry, hass_ws_client):
    ws = await hass_ws_client()
    other = MockConfigEntry(domain="other")
    assert (await _call(ws, other))["error"]["code"] == "not_found"
    other.add_to_hass(hass)
    assert (await _call(ws, other))["error"]["code"] == "not_found"
    room_entry.mock_state(hass, ConfigEntryState.NOT_LOADED)
    assert (await _call(ws, room_entry))["error"]["code"] == "unavailable"


async def test_invalid_and_stale_saves(hass, hass_ws_client, room_entry):
    ws = await hass_ws_client()
    version = (await _call(ws, room_entry))["result"]["version"]
    invalid = _week()
    invalid["week"][2][1][0] = 780
    for bad in (invalid, {"enabled": True, "week": [[] for _ in range(7)]}, None):
        result = await _call(ws, room_entry, version=version, schedule=bad)
        assert result["error"]["code"] == "invalid_schedule"
    hass.config_entries.async_update_entry(room_entry, options={"sync_mode": False})
    result = await _call(ws, room_entry, version=version, schedule=_week())
    assert result["error"]["code"] == "conflict"
    room_entry.runtime_data.async_disable_native.assert_not_awaited()
    assert dict(room_entry.options) == {"sync_mode": False}


async def test_native_interlock_and_offline_disable(hass_ws_client, room_entry):
    ws = await hass_ws_client()
    room = room_entry.runtime_data
    version = (await _call(ws, room_entry))["result"]["version"]
    room.async_disable_native.side_effect = [
        False,
        HomeAssistantError(),
        TimeoutError(),
    ]
    for code in ("native_active", "unavailable", "unavailable"):
        result = await _call(ws, room_entry, version=version, schedule=_week())
        assert result["error"]["code"] == code
        assert CONF_SCHEDULE not in room_entry.options
    room.can_enable_schedule.return_value = False
    result = await _call(ws, room_entry, version=version, schedule=_week())
    assert result["error"]["code"] == "unavailable"
    result = await _call(ws, room_entry, version=version, schedule=_week(False))
    assert result["success"]
    assert room.async_disable_native.await_count == 3


@pytest.mark.parametrize("edit_during_io", [False, True])
async def test_concurrent_save(hass, hass_ws_client, room_entry, edit_during_io):
    """Second browser and OptionsFlow edits must not be overwritten."""
    ws = await hass_ws_client()
    version = (await _call(ws, room_entry))["result"]["version"]
    start = asyncio.Event()
    finish = asyncio.Event()

    async def disable(*, valid, outcomes):
        start.set()
        await finish.wait()
        return True

    room_entry.runtime_data.async_disable_native.side_effect = disable
    async with asyncio.timeout(5):
        await ws.send_json_auto_id(
            _command(room_entry, version=version, schedule=_week())
        )
        await start.wait()
        await ws.send_json_auto_id(
            _command(room_entry, version=version, schedule=_week(False))
        )
        if edit_during_io:
            hass.config_entries.async_update_entry(
                room_entry, options={"sync_mode": False}
            )
        finish.set()
        first, second = await ws.receive_json(), await ws.receive_json()
    if edit_during_io:
        assert first["error"]["code"] == "conflict"
        assert dict(room_entry.options) == {"sync_mode": False}
    else:
        assert first["success"]
        assert dict(room_entry.options) == {"sync_mode": True, CONF_SCHEDULE: _week()}
    assert second["error"]["code"] == "conflict"
    room_entry.runtime_data.async_disable_native.assert_awaited_once()


async def test_thursday_save_during_interval(hass, hass_ws_client, mqtt_mock, freezer):
    """Cover both E1s on the user's three neighboring 15-minute slots."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    for topic in (TOPIC, TOPIC + "2"):
        await _report(hass, "external", target=22.5, topic=topic)
    mqtt_mock.async_publish.reset_mock()
    ws = await hass_ws_client()
    freezer.move_to("2026-12-17 16:59:55+00:00")
    data = (await _call(ws, entry))["result"]
    thursday = [[1080, 1095, 30], [1095, 1110, 25], [1110, 1125, 23.5]]
    plan = {"enabled": True, "week": [[], [], [], thursday, [], [], []]}
    result = await _call(ws, entry, version=data["version"], schedule=plan)
    assert result["success"] and result["result"]["can_enable"]
    await _advance(hass, freezer, 5)
    for index, target in enumerate((30, 25, 23.5, 22.5)):
        if index:
            await _advance(hass, freezer, 900)
        targets = [
            (topic, float(value))
            for topic, value, *_ in _commands(mqtt_mock)
            if topic.endswith("/occupied_heating_setpoint")
        ]
        assert sorted(targets) == sorted(
            (f"{topic}/set/occupied_heating_setpoint", target)
            for topic in (TOPIC, TOPIC + "2")
        )
        assert not any(cmd[0].endswith("/schedule") for cmd in _commands(mqtt_mock))
        mqtt_mock.async_publish.reset_mock()
        for topic in (TOPIC, TOPIC + "2"):
            await _report(hass, "external", target=target, topic=topic)
        assert not _commands(mqtt_mock)
        if index == 0:
            # Editing a later day while the temporary 30°C setpoint is in force
            # must not turn it into the displayed (or stored) manual baseline.
            plan["week"][4] = [[60, 90, 20]]
            result = await _call(
                ws, entry, version=result["result"]["version"], schedule=plan
            )
            assert result["success"]
            saved = result["result"]
            assert saved["can_enable"] and saved["mqtt_connected"]
            assert all(member["native"] is False for member in saved["members"])
            assert [member["manual"] for member in saved["members"]] == [22.5, 22.5]
            assert saved == (await _call(ws, entry))["result"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_plan_save_preserves_open_window_clock(
    hass, hass_ws_client, mqtt_mock, freezer
):
    """Editing a plan should never restart a three-minute ventilation delay."""
    entry = await _setup_e1(hass, mqtt_mock, "away")
    await _report(hass, "external")
    ws = await hass_ws_client()
    initial = (await _call(ws, entry))["result"]
    hass.states.async_set("binary_sensor.window", "on")
    await _advance(hass, freezer, 150)
    result = await _call(ws, entry, version=initial["version"], schedule=_week())
    assert result["result"]["can_enable"]
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, freezer, 30)
    assert (f"{TOPIC}/set/preset", "away", 0, False) in _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
