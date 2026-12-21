"""Sensor priority and independent E1 write paths with MQTT discovery."""

import pytest

from custom_components.aqara_e1.const import DOMAIN
from tests.test_mqtt import (
    SET,
    TEMPERATURE,
    TOPIC,
    _advance,
    _commands,
    _report,
    _setup_e1,
    _setup_room,
)


def diagnostic(hass, registry, entry, suffix=""):
    valve = entry.runtime_data.controllers[f"climate.radiator{suffix}"]
    return hass.states.get(
        registry.async_get_entity_id("sensor", DOMAIN, f"{valve.key}_mean")
    )


async def test_priority_uses_first_valid_and_recovers_in_order(
    hass, mqtt_mock, freezer, entity_registry
):
    """Fail over before the minute throttle and return to the highest priority."""
    hass.states.async_set("sensor.backup", "68.9", {"unit_of_measurement": "°F"})
    entry = await _setup_e1(
        hass,
        mqtt_mock,
        "off",
        temperature_mode="priority",
        temperature_sensors=["sensor.right", "sensor.left", "sensor.backup"],
        fallback_delay=2,
    )
    await _report(hass, "external")

    def check(value, source, index, available):
        sensor = diagnostic(hass, entity_registry, entry)
        assert sensor.state == str(value)
        assert sensor.attributes["temperature_mode"] == "priority"
        assert "active_source" not in sensor.attributes
        assert f"sensor.{source}" not in str(sensor.attributes)
        assert sensor.attributes["active_source_index"] == index
        assert sensor.attributes["available_sources"] == available
        assert sensor.attributes["feed_status"] == "sent"
        assert _commands(mqtt_mock)[-1] == (
            f"{SET}/external_temperature_input",
            f"{value:g}",
            0,
            False,
        )
        mqtt_mock.async_publish.reset_mock()

    check(21.0, "right", 1, 3)
    hass.states.async_set("sensor.left", "19.31", TEMPERATURE)
    await hass.async_block_till_done()
    assert not _commands(mqtt_mock)
    hass.states.async_set("sensor.right", "unavailable", TEMPERATURE)
    await hass.async_block_till_done()
    check(19.3, "left", 2, 2)
    hass.states.async_set("sensor.left", "56", TEMPERATURE)
    await hass.async_block_till_done()
    check(20.5, "backup", 3, 1)
    hass.states.async_set("sensor.left", "21", {**TEMPERATURE, "restored": True})
    await hass.async_block_till_done()
    assert not _commands(mqtt_mock)
    hass.states.async_set("sensor.left", "20.1", TEMPERATURE)
    await hass.async_block_till_done()
    check(20.1, "left", 2, 2)
    hass.states.async_set("sensor.right", "22", TEMPERATURE)
    await hass.async_block_till_done()
    check(22.0, "right", 1, 3)

    for name in ("left", "backup", "right"):
        hass.states.async_remove(f"sensor.{name}")
    await _advance(hass, freezer, 119)
    sensor = diagnostic(hass, entity_registry, entry)
    assert "active_source" not in sensor.attributes
    assert sensor.attributes["active_source_index"] is None
    assert sensor.attributes["feed_status"] == "no_reading"
    assert not _commands(mqtt_mock)
    await _advance(hass, freezer, 1)
    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "internal", 0, False)]
    await _report(hass, "internal")
    hass.states.async_set("sensor.left", "19.8", TEMPERATURE)
    await hass.async_block_till_done()
    assert _commands(mqtt_mock)[-1] == (f"{SET}/sensor", "external", 0, False)
    await _report(hass, "external")
    check(19.8, "left", 2, 1)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("suffix", ["", "2"], ids=["first", "second"])
@pytest.mark.parametrize("unusable", ["unavailable", "restored", "missing", "unit"])
async def test_one_broken_number_does_not_disable_the_other_e1(
    hass, mqtt_mock, freezer, entity_registry, suffix, unusable
):
    entry = await _setup_room(hass, mqtt_mock)
    peer = "" if suffix else "2"
    number = f"number.radiator{suffix}"
    command = f"{TOPIC}{suffix}/set"
    other = f"{TOPIC}{peer}/set"

    if unusable == "missing":
        hass.states.async_remove(number)
    elif unusable == "restored":
        hass.states.async_set(number, "21", {**TEMPERATURE, "restored": True})
    elif unusable == "unit":
        hass.states.async_set(number, "21", {"unit_of_measurement": "%"})
    else:
        hass.states.async_set(number, "unavailable", TEMPERATURE)

    await _advance(hass, freezer, 7 * 60 - 1)
    broken = diagnostic(hass, entity_registry, entry, suffix)
    healthy = diagnostic(hass, entity_registry, entry, peer)
    assert broken.attributes["temperature_mode"] == "average"
    assert broken.attributes["feed_status"] == "input_unavailable"
    assert broken.attributes["fallback_at"] is not None
    assert healthy.attributes["feed_status"] == "sent"
    assert healthy.attributes["fallback_at"] is None
    assert _commands(mqtt_mock) == [
        (f"{other}/external_temperature_input", "20.5", 0, False)
    ]
    await _advance(hass, freezer, 1)
    assert _commands(mqtt_mock)[1:] == [(f"{command}/sensor", "internal", 0, False)]
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "internal", topic=f"{TOPIC}{suffix}")
    hass.states.async_set("sensor.right", "23", TEMPERATURE)
    await _advance(hass, freezer, 120)
    assert _commands(mqtt_mock) == [
        (f"{other}/external_temperature_input", "21.5", 0, False)
    ]
    mqtt_mock.async_publish.reset_mock()

    # A writable Z2M number may *always* read unknown, including after a write.
    hass.states.async_set(number, "unknown", TEMPERATURE)
    await hass.async_block_till_done()
    assert _commands(mqtt_mock) == [(f"{command}/sensor", "external", 0, False)]
    await _report(hass, "external", topic=f"{TOPIC}{suffix}")
    assert _commands(mqtt_mock)[1:] == [
        (f"{command}/external_temperature_input", "21.5", 0, False)
    ]
    recovered = diagnostic(hass, entity_registry, entry, suffix)
    assert recovered.attributes["feed_status"] == "sent"
    assert recovered.attributes["fallback_at"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)
