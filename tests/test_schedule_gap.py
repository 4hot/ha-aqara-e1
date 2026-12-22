"""A manual report at the end of a heating interval must not be overwritten."""

from unittest.mock import patch

import pytest

from custom_components.aqara_e1.schedule import schedule_store
from tests import test_mqtt as e1
from tests.ha import async_fire_mqtt_message
from tests.test_disable import WINDOW, _disable, _heating_writes
from tests.test_window_disable_availability import (
    AVAILABILITY,
    CLIMATE,
    _discover_with_availability,
)


@pytest.mark.parametrize("event", ["offline", "disable_offline", "unload", "connected"])
@pytest.mark.parametrize(
    "target", [21, 19, 24, None], ids=["unchanged", "cooler", "warmer", "off"]
)
async def test_manual_choice_outside_interval(hass, mqtt_mock, freezer, event, target):
    """Cover missing reports, Disable, unload and uninterrupted manual control."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 12:45:00+00:00")  # Wednesday 13:45 local
    schedule = {"enabled": True, "week": [[], [], [[600, 840, 21]], [], [], [], []]}
    with patch.object(e1, "_discover_e1", _discover_with_availability):
        entry = await e1._setup_e1(hass, mqtt_mock, "off", schedule=schedule)
    key = entry.entry_id
    await e1._report(hass, "external", target=21)
    assert (await schedule_store(hass, key).async_load())["manual"] == 22.5
    assert hass.states.is_state(WINDOW, "off")
    if event.endswith("offline"):
        async_fire_mqtt_message(hass, AVAILABILITY, "offline")
        await hass.async_block_till_done()
        assert hass.states.is_state(CLIMATE, "unavailable")
    if event == "disable_offline":
        await _disable(hass, entry)
    if event == "unload":
        assert await hass.config_entries.async_unload(key)
    if event == "connected":
        e1._respond(hass, mqtt_mock, target=21)
    await e1._advance(hass, freezer, 960)  # 14:01 local time, outside plan
    mode = "off" if target is None else "heat"
    new = target or 21
    if event == "disable_offline":
        async_fire_mqtt_message(hass, AVAILABILITY, "online")
        await hass.async_block_till_done()
    if event == "connected" and target == 21:
        assert hass.states.get(CLIMATE).attributes["temperature"] == 22.5
        new = 22.5
    e1._respond(hass, mqtt_mock, mode=mode, target=new)
    await e1._report(hass, "external", mode=mode, target=new)
    if event == "offline":
        # A current MQTT report arrives while the entity still has unavailable status.
        assert hass.states.is_state(CLIMATE, "unavailable")
        async_fire_mqtt_message(hass, AVAILABILITY, "online")
    elif event != "connected":
        assert hass.states.is_state(CLIMATE, mode)
        assert hass.states.get(CLIMATE).attributes["temperature"] == new
        if event == "disable_offline":
            await hass.config_entries.async_set_disabled_by(key, None)
        else:
            assert await hass.config_entries.async_setup(key)
    await e1._advance(hass, freezer, 65)
    assert hass.states.is_state(WINDOW, "off")
    current = hass.states.get(CLIMATE)
    result = (current.state, current.attributes["temperature"])
    writes = _heating_writes(mqtt_mock)
    if target is not None:
        assert await schedule_store(hass, key).async_load() is None
        assert entry.runtime_data.schedule_members()[0]["manual"] == result[1]
    if event == "offline" and target in (19, 24):
        # Repeat with the opposite MQTT order. Online initially exposes the
        # cached 21 °C. Only the following report carries the new dial value.
        await e1._advance(hass, freezer, 7 * 86400 - 960 - 65)
        assert hass.states.get(CLIMATE).attributes["temperature"] == 21
        assert (await schedule_store(hass, key).async_load())["manual"] == target
        async_fire_mqtt_message(hass, AVAILABILITY, "offline")
        await e1._advance(hass, freezer, 960)
        assert hass.states.is_state(CLIMATE, "unavailable")
        changed = 19 if target == 24 else 24
        mqtt_mock.async_publish.reset_mock(side_effect=True)
        async_fire_mqtt_message(hass, AVAILABILITY, "online")
        await e1._advance(hass, freezer, 1)
        assert hass.states.get(CLIMATE).attributes["temperature"] == 21
        assert not _heating_writes(mqtt_mock)
        await e1._report(hass, "external", target=changed)
        await e1._advance(hass, freezer, 4)
        assert await schedule_store(hass, key).async_load() is None
        assert hass.states.get(CLIMATE).attributes["temperature"] == changed
        assert not _heating_writes(mqtt_mock)
    assert await hass.config_entries.async_unload(key)
    if target is None:
        assert result[0] == "off" and not writes
    elif target == 21:
        assert result == ("heat", 22.5)
        expected = [(f"{e1.SET}/occupied_heating_setpoint", "22.5")]
        assert writes == ([] if event == "connected" else expected)
    else:
        assert result == ("heat", target) and not writes
