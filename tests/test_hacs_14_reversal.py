"""Reversal to external while the prior switch to internal is still unconfirmed."""

import pytest

from tests.test_mqtt import TEMPERATURE, _advance, _commands, _report, _setup_e1


@pytest.mark.parametrize("kind", ["control", "reconnect", "reload"])
async def test_external_reversal_pending(hass, mqtt_mock, freezer, kind):
    entry = await _setup_e1(hass, mqtt_mock, "off", fallback_delay=5)
    try:
        await _report(hass, "external")
        mqtt_mock.async_publish.reset_mock()
        for name in ["sensor.left", "sensor.right"]:
            hass.states.async_set(name, "unavailable", TEMPERATURE)
        await _advance(hass, freezer, 301)
        assert [v for k, v, *_ in _commands(mqtt_mock) if k.endswith("/sensor")] == [
            "internal"
        ]
        hass.states.async_set("sensor.left", "21", TEMPERATURE)
        await _advance(hass, freezer, 1)
        assert [v for k, v, *_ in _commands(mqtt_mock) if k.endswith("/sensor")] == [
            "internal",
            "external",
        ]
        assert not any(
            k.endswith("/external_temperature_input") for k, *_ in _commands(mqtt_mock)
        )
        if kind == "reconnect":
            entry.runtime_data._connection(False)
            await _advance(hass, freezer, 2)
            entry.runtime_data._connection(True)
        elif kind == "reload":
            assert await hass.config_entries.async_reload(entry.entry_id)
        await _advance(hass, freezer, 10)
        assert not any(
            k.endswith("/external_temperature_input") for k, *_ in _commands(mqtt_mock)
        )
        # Once the delayed reports arrive, the same E1 can receive data again.
        await _report(hass, "internal")
        await _report(hass, "external")
        await _advance(hass, freezer, 1)
        assert [
            float(v)
            for topic, v, *_ in _commands(mqtt_mock)
            if topic.endswith("/external_temperature_input")
        ] == [21.0]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
