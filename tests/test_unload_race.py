"""An outage after room.stop but before detector return must also block heat."""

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


@pytest.mark.parametrize("event", ["disable", "remove"])
@pytest.mark.parametrize("stage", ["normal", "during", "earlier"])
async def test_unload_race(hass, mqtt_mock, freezer, event, stage):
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
    room = entry.runtime_data

    async def interruption():
        async_fire_mqtt_message(hass, AVAILABILITY, "offline")
        await asyncio.sleep(0)
        assert hass.states.is_state("select.radiator", "unavailable")
        async_fire_mqtt_message(hass, AVAILABILITY, "online")
        await asyncio.sleep(0)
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
        await asyncio.sleep(0)
        assert hass.states.is_state("select.radiator", "internal")

    async def publish(topic, payload, *args, **kwargs):
        if topic.endswith(f"/set/{FIELD}"):
            if stage == "during":
                await interruption()
            await ack(topic, payload, *args, **kwargs)
        else:
            await status(topic, payload, *args, **kwargs)

    mqtt_mock.async_publish.side_effect = publish
    with patch.object(hass.loop, "time", clocks.real_monotonic):
        start = (
            hass.config_entries.async_remove(entry.entry_id)
            if event == "remove"
            else _disable(hass, entry)
        )
        task = asyncio.create_task(start)
        try:
            if stage == "earlier":
                while not room.stopped and not task.done():
                    await asyncio.sleep(0)
                assert room.stopped and not task.done()
                assert not e1._commands(mqtt_mock)
                await interruption()
                assert not e1._commands(mqtt_mock)
        finally:
            await task
        issue = (remove_issue if event == "remove" else _issue)(hass, entry.entry_id)
    commands = e1._commands(mqtt_mock)
    assert commands[0] == (f"{e1.SET}/{FIELD}", "on", 0, False)
    heat = _heating_writes(mqtt_mock)
    details = (
        commands,
        hass.states.get("select.radiator").state,
        hass.states.get("climate.radiator").state,
        bool(issue),
    )
    if stage == "normal":
        assert (f"{e1.SET}/sensor", "internal", 0, False) in commands
        assert (f"{e1.SET}/system_mode", "heat") in heat and issue is None, details
    else:
        assert not heat and issue and issue.is_persistent, details
