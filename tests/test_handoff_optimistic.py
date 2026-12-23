"""MQTT optimistic mode acknowledges select locally without an E1 report."""

import json
from unittest.mock import patch

import pytest

from tests.ha import async_fire_mqtt_message
from tests.test_disable import _heating_writes
from tests.test_handoff_regression import _finish, disable_issue, removal_issue
from tests.test_mqtt import SET, _commands, _report, _respond, _setup_e1
from tests.test_removal import WINDOW


@pytest.mark.parametrize(
    "kind", ["confirmed", "missing", "optimistic", "idle_missing", "idle_optimistic"]
)
@pytest.mark.parametrize("action", ["disable", "remove"])
async def test_probe_ack(hass, mqtt_mock, kind, action):
    def discover(hass, topic, payload, *args, **kwargs):
        if topic.startswith("homeassistant/select/") and kind.endswith("optimistic"):
            config = json.loads(payload)
            config["optimistic"] = True
            payload = json.dumps(config)
        async_fire_mqtt_message(hass, topic, payload, *args, **kwargs)

    with patch("tests.test_mqtt.async_fire_mqtt_message", discover):
        entry = await _setup_e1(hass, mqtt_mock, "off", open_delay=0)
    await _report(hass, "external", target=22.5)
    if not kind.startswith("idle"):
        hass.states.async_set(WINDOW, "on")
        await hass.async_block_till_done()
        assert (f"{SET}/system_mode", "off") in _heating_writes(mqtt_mock)
        await _report(hass, "external", mode="off", target=22.5)
        hass.states.async_set(WINDOW, "off")
        await hass.async_block_till_done()
    selector = hass.states.get("select.radiator")
    assert selector.state == "external"
    assert bool(selector.attributes.get("assumed_state")) == (
        kind.endswith("optimistic")
    )
    mqtt_mock.async_publish.reset_mock()
    if kind == "confirmed":
        _respond(hass, mqtt_mock, mode="off", target=22.5)
    with patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 0.3):
        await _finish(hass, entry, action)
    issue = (disable_issue if action == "disable" else removal_issue)(
        hass, entry.entry_id
    )
    writes = _heating_writes(mqtt_mock)
    assert (f"{SET}/sensor", "internal", 0, False) in _commands(mqtt_mock)
    if kind == "confirmed":
        assert writes and issue is None
    else:
        assert not writes and issue and issue.is_persistent, (writes, issue)
