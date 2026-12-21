"""Regression cases for a later manual decision during an interrupted handoff."""

import json
from unittest.mock import patch

import pytest

from custom_components.aqara_e1.windows import snapshot_store
from tests import test_mqtt as e1
from tests.ha import async_fire_mqtt_message
from tests.test_disable import WINDOW, _disable, _issue

AVAILABILITY = f"{e1.TOPIC}/availability"
CLIMATE = "climate.radiator"
_original_discovery = e1._discover_e1


async def _discover_with_availability(hass, suffix=""):
    def register(ha, topic, payload):
        config = json.loads(payload)
        config["availability_topic"] = AVAILABILITY
        async_fire_mqtt_message(ha, topic, json.dumps(config))

    with patch.object(e1, "async_fire_mqtt_message", register):
        await _original_discovery(hass, suffix)
    async_fire_mqtt_message(hass, AVAILABILITY, "online")
    await hass.async_block_till_done()


@pytest.mark.parametrize("online", [True, False], ids=["online", "offline"])
@pytest.mark.parametrize(
    ("action", "manual_mode", "new_target"),
    [("off", "heat", 24), ("away", "heat", 24), ("away", "off", 23.5)],
    ids=["off-to-24", "away-to-24", "away-to-off"],
)
async def test_manual_choice_after_reenable(
    hass, mqtt_mock, freezer, action, manual_mode, new_target, online
):
    """The user's later choice takes precedence even if E1 was offline at Disable."""
    with patch.object(e1, "_discover_e1", _discover_with_availability):
        entry = await e1._setup_e1(hass, mqtt_mock, action)
    await e1._report(hass, "external", target=23.5)
    hass.states.async_set(WINDOW, "on")
    await e1._advance(hass, freezer, 181)
    paused = (
        {"preset": "away", "target": 5}
        if action == "away"
        else {"mode": "off", "target": 23.5}
    )
    await e1._report(hass, "external", **paused)
    assert hass.states.is_state(CLIMATE, paused.get("mode", "heat"))
    expected_preset = paused.get("preset", "manual")
    assert hass.states.get(CLIMATE).attributes["preset_mode"] == expected_preset
    snapshot = await snapshot_store(hass, entry.entry_id).async_load()
    assert snapshot["temperature"] == 23.5
    if online:
        e1._respond(hass, mqtt_mock, **paused)
    else:
        async_fire_mqtt_message(hass, AVAILABILITY, "offline")
        await hass.async_block_till_done()
        assert hass.states.is_state(CLIMATE, "unavailable")
    await _disable(hass, entry)
    assert _issue(hass, entry.entry_id)
    hass.states.async_set(WINDOW, "off")
    if not online:
        async_fire_mqtt_message(hass, AVAILABILITY, "online")
        await hass.async_block_till_done()
    # An unreachable E1 never received the request to use its internal sensor.
    await e1._report(
        hass, "internal" if online else "external", mode=manual_mode, target=new_target
    )
    e1._respond(hass, mqtt_mock, mode=manual_mode, target=new_target)
    await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await e1._advance(hass, freezer, 1199)
    assert hass.states.is_state(CLIMATE, manual_mode)
    assert hass.states.get(CLIMATE).attributes["temperature"] == new_target
    await e1._advance(hass, freezer, 2)
    result = hass.states.get(CLIMATE)
    writes = [
        (topic.split("/")[-1], value)
        for topic, value, *_ in e1._commands(mqtt_mock)
        if topic.endswith(("/occupied_heating_setpoint", "/preset", "/system_mode"))
    ]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert result.state == manual_mode
    assert result.attributes["temperature"] == new_target
    assert writes == []
