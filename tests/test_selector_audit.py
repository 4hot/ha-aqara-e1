"""Validate E1 pending selections with real HA MQTT entities and simulated messages."""

import pytest

from tests.test_mqtt import TEMPERATURE, _advance, _commands, _report, _setup_e1


async def _start(hass, mqtt_mock):
    entry = await _setup_e1(hass, mqtt_mock, "off", fallback_delay=5)
    await _report(hass, "external")
    mqtt_mock.async_publish.reset_mock()
    for name in ("left", "right"):
        hass.states.async_set(f"sensor.{name}", "unavailable", TEMPERATURE)
    await hass.async_block_till_done()
    return entry


def _messages(mqtt_mock):
    return [
        (k.rsplit("/", 1)[1], v)
        for k, v, *_ in _commands(mqtt_mock)
        if k.endswith(("/sensor", "/external_temperature_input"))
    ]


@pytest.mark.parametrize("kind", ["silent", "name", "icon", "reload", "mqtt_ack"])
async def test_selector_report(hass, mqtt_mock, freezer, entity_registry, kind):
    """Changing the friendly name or icon cannot prove a switch to external."""
    entry = await _start(hass, mqtt_mock)
    try:
        await _advance(hass, freezer, 301)
        assert _messages(mqtt_mock) == [("sensor", "internal")]
        hass.states.async_set("sensor.left", "21", TEMPERATURE)
        await _advance(hass, freezer, 1)
        expected = [("sensor", "internal"), ("sensor", "external")]
        assert _messages(mqtt_mock) == expected
        if kind == "name":
            entity_registry.async_update_entity("select.radiator", name="Kitchen")
        elif kind == "icon":
            entity_registry.async_update_entity("select.radiator", icon="mdi:help")
        elif kind == "reload":
            assert await hass.config_entries.async_reload(entry.entry_id)
        elif kind == "mqtt_ack":
            await _report(hass, "internal")
            await _report(hass, "external")
            expected.append(("external_temperature_input", "21"))
        await _advance(hass, freezer, 10)
        assert _messages(mqtt_mock) == expected
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("gap", [1, 59, 60, 61, 300])
async def test_pending_internal_reconnect(hass, mqtt_mock, freezer, gap):
    """Reconnecting across a retry boundary must still require a sensor switch."""
    entry = await _start(hass, mqtt_mock)
    try:
        await _advance(hass, freezer, 301)
        assert _messages(mqtt_mock) == [("sensor", "internal")]
        entry.runtime_data._connection(False)
        hass.states.async_set("sensor.left", "21", TEMPERATURE)
        await _advance(hass, freezer, gap)
        entry.runtime_data._connection(True)
        await _advance(hass, freezer, 10)
        assert _messages(mqtt_mock) == [("sensor", "internal"), ("sensor", "external")]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
