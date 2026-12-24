"""Measure the documented retry interval after a failed external selection."""

import pytest
from homeassistant.components import mqtt
from homeassistant.helpers.dispatcher import async_dispatcher_send

from tests.test_mqtt import TEMPERATURE, _advance, _commands, _report, _setup_e1


@pytest.mark.parametrize("event", ["normal", "reload", "mqtt"])
async def test_selector_holdoff(hass, mqtt_mock, freezer, event):
    """E1 has just confirmed internal following an external selection timeout."""
    entry = await _setup_e1(hass, mqtt_mock, "off", fallback_delay=5)

    def modes():
        return [v for k, v, *_ in _commands(mqtt_mock) if k.endswith("/sensor")]

    try:
        await _report(hass, "external")
        mqtt_mock.async_publish.reset_mock()
        for name in ("left", "right"):
            hass.states.async_set(f"sensor.{name}", "unavailable", TEMPERATURE)
        await _advance(hass, freezer, 301)
        assert modes() == ["internal"]
        hass.states.async_set("sensor.left", "21", TEMPERATURE)
        await _advance(hass, freezer, 301)
        assert modes() == ["internal", "external", "internal"]
        assert not any(
            k.endswith("/external_temperature_input") for k, *_ in _commands(mqtt_mock)
        )
        await _report(hass, "internal")
        assert hass.states.is_state("select.radiator", "internal")
        mqtt_mock.async_publish.reset_mock()
        if event == "mqtt":
            async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, False)
            await _advance(hass, freezer, 1)
            async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, True)
        elif event == "reload":
            assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert not modes()
        await _advance(hass, freezer, 31)
        assert not modes()
        # The broker interruption above consumes one second of the same delay.
        await _advance(hass, freezer, 267 if event == "mqtt" else 268)
        assert not modes()
        await _advance(hass, freezer, 1)
        assert modes() == ["external"]
        assert not any(
            k.endswith("/external_temperature_input") for k, *_ in _commands(mqtt_mock)
        )
        await _report(hass, "external")
        assert _commands(mqtt_mock)[-1][0].endswith("/external_temperature_input")
        assert _commands(mqtt_mock)[-1][1] == "21"
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
