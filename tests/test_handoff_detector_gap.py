"""Loss of E1 during Window detection release precedes the probe exchange."""

import asyncio
import json
from unittest.mock import patch

import pytest
from freezegun import api as clocks

from tests import test_mqtt as e1
from tests.ha import async_fire_mqtt_message
from tests.test_disable import WINDOW, _disable, _heating_writes, _issue
from tests.test_removal import _issue as remove_issue
from tests.test_window_detection import FIELD, _answers, _managed
from tests.test_window_disable_availability import (
    AVAILABILITY,
    _discover_with_availability,
)


@pytest.mark.parametrize("event", ["normal", "disable", "remove"])
async def test_offline_during_detector_handoff(hass, mqtt_mock, freezer, event):
    with patch.object(e1, "_discover_e1", _discover_with_availability):
        entry, _ = await _managed(hass, mqtt_mock, freezer)
    hass.states.async_set(WINDOW, "on")
    await e1._advance(hass, freezer, 181)
    await e1._report(hass, "external", mode="off")
    hass.states.async_set(WINDOW, "off")
    await e1._advance(hass, freezer, 2)
    assert hass.states.is_state("select.radiator", "external")
    _answers(hass, mqtt_mock)
    ack = mqtt_mock.async_publish.side_effect
    e1._respond(hass, mqtt_mock, mode="off")
    status = mqtt_mock.async_publish.side_effect

    async def publish(topic, payload, *args, **kwargs):
        if topic.endswith(f"/set/{FIELD}"):
            if event != "normal":
                async_fire_mqtt_message(hass, AVAILABILITY, "offline")
                await asyncio.sleep(0.03)
                assert hass.states.is_state("select.radiator", "unavailable")
                async_fire_mqtt_message(hass, AVAILABILITY, "online")
                await asyncio.sleep(0.03)
                assert hass.states.is_state("select.radiator", "external")
                async_fire_mqtt_message(
                    hass,
                    e1.TOPIC,
                    json.dumps(
                        {
                            "sensor": "internal",
                            "system_mode": "off",
                            "preset": "manual",
                            "occupied_heating_setpoint": 22.5,
                            "schedule": False,
                            "away_preset_temperature": 5,
                            "local_temperature": 21,
                        }
                    ),
                    retain=True,
                )
                await asyncio.sleep(0.03)
                assert hass.states.is_state("select.radiator", "internal")
            await ack(topic, payload, *args, **kwargs)
        elif event == "normal":
            await status(topic, payload, *args, **kwargs)

    mqtt_mock.async_publish.side_effect = publish
    with patch.object(hass.loop, "time", clocks.real_monotonic):
        if event == "remove":
            await hass.config_entries.async_remove(entry.entry_id)
            issue = remove_issue(hass, entry.entry_id)
        else:
            await _disable(hass, entry)
            issue = _issue(hass, entry.entry_id)
    commands = e1._commands(mqtt_mock)
    assert commands[0] == (f"{e1.SET}/{FIELD}", "on", 0, False)
    if event == "normal":
        assert (f"{e1.SET}/sensor", "internal", 0, False) in commands
        assert (f"{e1.SET}/system_mode", "heat") in _heating_writes(mqtt_mock)
        assert not issue
    else:
        assert not _heating_writes(mqtt_mock), commands
        assert issue and issue.is_persistent
