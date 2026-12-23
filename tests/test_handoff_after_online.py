"""Simulate availability and a retained MQTT status inside a handoff."""

import asyncio
import json
from unittest.mock import patch

import pytest
from freezegun import api as clocks

from tests import test_mqtt as e1
from tests.ha import async_fire_mqtt_message
from tests.test_disable import _disable, _heating_writes, _issue
from tests.test_window_disable_availability import (
    AVAILABILITY,
    _discover_with_availability,
)


@pytest.mark.parametrize("event", ["live", "replayed", "post_online"])
async def test_release_during_replay(hass, mqtt_mock, freezer, event):
    with patch.object(e1, "_discover_e1", _discover_with_availability):
        entry = await e1._setup_e1(hass, mqtt_mock, "off")
    await e1._report(hass, "external")
    hass.states.async_set("binary_sensor.window", "on")
    await e1._advance(hass, freezer, 181)
    await e1._report(hass, "external", mode="off")
    hass.states.async_set("binary_sensor.window", "off")
    await e1._advance(hass, freezer, 3)
    e1._respond(hass, mqtt_mock, mode="off")
    respond = mqtt_mock.async_publish.side_effect

    async def publish(topic, payload, *args, **kwargs):
        if topic == f"{e1.SET}/sensor" and event != "live":
            async_fire_mqtt_message(hass, AVAILABILITY, "offline")
            await asyncio.sleep(0.05)
            assert hass.states.is_state("select.radiator", "unavailable")
            if event == "post_online":
                async_fire_mqtt_message(hass, AVAILABILITY, "online")
                await asyncio.sleep(0.05)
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
                        "away_preset_temperature": 5,
                        "schedule": False,
                        "local_temperature": 21,
                    }
                ),
                retain=True,
            )
            await asyncio.sleep(0.05)
            if event == "replayed":
                async_fire_mqtt_message(hass, AVAILABILITY, "online")
            return
        await respond(topic, payload, *args, **kwargs)

    mqtt_mock.async_publish.side_effect = publish
    # The MQTT acknowledgment timeout needs a running clock under freezer.
    with (
        patch.object(hass.loop, "time", clocks.real_monotonic),
        patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 1),
    ):
        await _disable(hass, entry)
    issue = _issue(hass, entry.entry_id)
    assert (f"{e1.SET}/sensor", "internal", 0, False) in e1._commands(mqtt_mock)
    if event == "live":
        assert _heating_writes(mqtt_mock) and not issue
    else:
        assert not _heating_writes(mqtt_mock) and issue and issue.is_persistent
        assert hass.states.is_state("climate.radiator", "off")
        if event == "replayed":
            assert hass.states.is_state("select.radiator", "internal")
