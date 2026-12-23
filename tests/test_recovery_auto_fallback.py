"""Automatic sensor fallback after a missing reply on a reconnection."""

import pytest
from homeassistant.components import mqtt
from homeassistant.helpers.dispatcher import async_dispatcher_send

from tests.test_mqtt import SET, _advance, _commands, _report, _setup_e1


@pytest.mark.parametrize(
    "event", ["normal", "reconnect", "reconnect_ack", "reconnect_replay"]
)
async def test_auto_fallback_after_recovery(hass, mqtt_mock, freezer, event):
    """Ordinary auto selection and post-reconnect auto selection need the same safety net."""
    entry = await _setup_e1(hass, mqtt_mock, "off", fallback_delay=5)
    try:
        if event != "normal":
            await _report(hass, "external")
            mqtt_mock.async_publish.reset_mock()
            async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, False)
            await _advance(hass, freezer, 1)
            await _report(hass, "internal")
            async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, True)
            await _advance(hass, freezer, 31)
        assert _commands(mqtt_mock) == [(f"{SET}/sensor", "external", 0, False)]
        if event == "reconnect_ack":
            await _report(hass, "external")
        elif event == "reconnect_replay":
            # A selector becoming available again is not proof of a new mode.
            hass.states.async_set("select.radiator", "unavailable")
            await _advance(hass, freezer, 1)
            await _report(hass, "external")
        # Repeated repair ticks must not restart the five-minute timer.
        for _ in range(29):
            await _advance(hass, freezer, 10)
        await _advance(hass, freezer, 8 if event == "reconnect_replay" else 9)
        assert not any(
            k.endswith("/sensor") and v == "internal"
            for k, v, *_ in _commands(mqtt_mock)
        )
        await _advance(hass, freezer, 1)
        modes = [v for k, v, *_ in _commands(mqtt_mock) if k.endswith("/sensor")]
        values = [
            v
            for k, v, *_ in _commands(mqtt_mock)
            if k.endswith("/external_temperature_input")
        ]
        feed = entry.runtime_data.controllers["climate.radiator"].feed
        if event == "reconnect_ack":
            assert modes == ["external"] and values and feed.status == "sent"
        else:
            assert not values and modes[-1] == "internal"
            if event != "normal":
                assert modes == ["external"] * 4 + ["internal"]
            assert feed.status == "selector_unconfirmed"
            await _report(hass, "internal")
            mqtt_mock.async_publish.reset_mock()
            await _advance(hass, freezer, 299)
            assert not _commands(mqtt_mock)
            await _advance(hass, freezer, 1)
            assert _commands(mqtt_mock) == [(f"{SET}/sensor", "external", 0, False)]
            await _report(hass, "external")
            assert _commands(mqtt_mock)[-1] == (
                f"{SET}/external_temperature_input",
                "20.5",
                0,
                False,
            )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
