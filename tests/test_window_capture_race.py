"""Inject a genuine MQTT report between ventilation snapshot and command."""

import asyncio
import json
from unittest.mock import patch

import pytest

from tests.ha import async_fire_mqtt_message
from tests.test_card_bindings import FIRST
from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import TOPIC, _advance, _report, _respond, _setup_e1


@pytest.mark.parametrize("event", ["normal", "before", "during"])
async def test_window_capture_race(hass, mqtt_mock, freezer, event):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    try:
        await _report(hass, "external", target=22.5)
        window = entry.runtime_data.controllers[FIRST].windows
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 175)
        if event == "before":
            await _report(hass, "external", target=22.5, mode="off")
        store = window.store
        fired = []
        save = type(store).async_save

        async def hook(self, data, *args, **kwargs):
            if self is store and not fired and event == "during":
                fired.append(True)
                assert not _heating_writes(mqtt_mock)
                async_fire_mqtt_message(
                    hass,
                    TOPIC,
                    json.dumps(
                        {
                            "sensor": "external",
                            "schedule": False,
                            "system_mode": "off",
                            "preset": "manual",
                            "occupied_heating_setpoint": 22.5,
                            "local_temperature": 23.8,
                            "away_preset_temperature": 5,
                        }
                    ),
                )
                for _ in range(5):
                    await asyncio.sleep(0)
                assert hass.states.is_state(FIRST, "off")
                assert not _heating_writes(mqtt_mock)
            return await save(self, data, *args, **kwargs)

        with patch.object(type(store), "async_save", hook):
            await _advance(hass, freezer, 6)
        assert bool(fired) == (event == "during")
        if event == "normal":
            assert _heating_writes(mqtt_mock) == [(f"{TOPIC}/set/system_mode", "off")]
            await _report(hass, "external", target=22.5, mode="off")
        assert hass.states.is_state(FIRST, "off")
        earlier = _heating_writes(mqtt_mock)
        if event != "normal":
            assert not earlier and window.saved is None
            assert await store.async_load() is None
        _respond(hass, mqtt_mock, mode="off", target=22.5)
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, 1201)
        expected = "heat" if event == "normal" else "off"
        assert hass.states.get(FIRST).state == expected, (
            earlier,
            _heating_writes(mqtt_mock),
        )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
