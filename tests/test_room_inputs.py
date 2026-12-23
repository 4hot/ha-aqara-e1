"""Preserve registered temperature and contact sources through a room disable."""

import pytest
from homeassistant.data_entry_flow import FlowResultType

from tests.test_config_flow import section
from tests.test_disable import _disable
from tests.test_mqtt import (
    SET,
    TEMPERATURE,
    _advance,
    _commands,
    _report,
    _respond,
    _setup_e1,
)


@pytest.mark.parametrize("reuse", [False, True])
async def test_paused_room_inputs(hass, mqtt_mock, entity_registry, freezer, reuse):
    """Renaming during disable must not select the new owner of the old name."""
    for domain, name in (("sensor", "left"), ("binary_sensor", "window")):
        entity_registry.async_get_or_create(
            domain, "test", name, suggested_object_id=name
        )
    entry = await _setup_e1(hass, mqtt_mock, "off", temperature_mode="priority")
    await _report(hass, "external")
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    for domain, name, value, old, attrs in (
        ("sensor", "left", "23", "30", TEMPERATURE),
        ("binary_sensor", "window", "off", "on", {}),
    ):
        src, dest = f"{domain}.{name}", f"{domain}.new_{name}"
        entity_registry.async_update_entity(src, new_entity_id=dest)
        hass.states.async_remove(src)
        hass.states.async_set(dest, value, attrs)
        if reuse:
            entity_registry.async_get_or_create(
                domain, "test", f"other_{name}", suggested_object_id=name
            )
            hass.states.async_set(src, old, attrs)
    await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await _advance(hass, freezer, 301)
    before = (
        entry.runtime_data.temperature.mean,
        entry.runtime_data.controllers["climate.radiator"].windows.open,
    )
    messages = _commands(mqtt_mock)
    await hass.config_entries.async_unload(entry.entry_id)
    assert before == (23, False), messages
    assert (f"{SET}/external_temperature_input", "23", 0, False) in messages
    assert (f"{SET}/system_mode", "off", 0, False) not in messages


@pytest.mark.parametrize("when", ["active", "disabled"])
@pytest.mark.parametrize("domain", ["sensor", "binary_sensor"])
async def test_reused_input(hass, mqtt_mock, entity_registry, freezer, when, domain):
    """Treat foreign contacts as unknown until explicitly chosen in the picker."""
    sensor = domain == "sensor"
    object_id = "left" if sensor else "window"
    key = "temperature_sensors" if sensor else "windows"
    name = f"{domain}.{object_id}"
    entity_registry.async_get_or_create(
        domain, "test", "original", suggested_object_id=object_id
    )
    entry = await _setup_e1(hass, mqtt_mock, "off", temperature_mode="priority")
    if when == "disabled":
        await _report(hass, "external")
    _respond(hass, mqtt_mock)
    if when == "disabled":
        await _disable(hass, entry)
    entity_registry.async_remove(name)
    hass.states.async_remove(name)
    item = entity_registry.async_get_or_create(
        domain, "test", "replacement", suggested_object_id=object_id
    )
    assert item.entity_id == name
    hass.states.async_set(name, "30" if sensor else "on", TEMPERATURE if sensor else {})
    if when == "disabled":
        await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await _advance(hass, freezer, 301)
    before = (
        entry.runtime_data.temperature.mean,
        entry.runtime_data.controllers["climate.radiator"].windows.open,
    )
    assert before == ((21, False) if sensor else (20, None))
    assert (f"{SET}/system_mode", "off", 0, False) not in _commands(mqtt_mock)
    form = await section(hass, entry, "temperature" if sensor else "ventilation")
    field = next(x for x in form["data_schema"].schema if x.schema == key)
    assert name not in field.description["suggested_value"]
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {key: [name]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await _advance(hass, freezer, 2)
    assert entry.options["input_bindings"][name][0] == item.id
    if sensor:
        assert entry.runtime_data.temperature.mean == 30
    else:
        assert entry.runtime_data.controllers["climate.radiator"].windows.open
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("confirm", [False, True])
@pytest.mark.parametrize("sensor", [False, True])
async def test_hidden_input_confirmation(
    hass, mqtt_mock, entity_registry, sensor, confirm
):
    """Changing only a delay cannot silently delete a missing registered source."""
    domain, source, key, tab, data = (
        (
            "sensor",
            "left",
            "temperature_sensors",
            "temperature",
            {"temperature_sensors": ["sensor.right"], "fallback_delay": 10},
        )
        if sensor
        else (
            "binary_sensor",
            "window",
            "windows",
            "ventilation",
            {"windows": [], "close_delay": 10},
        )
    )
    name = f"{domain}.{source}"
    entity_registry.async_get_or_create(
        domain, "test", "external-source-uid", suggested_object_id=source
    )
    entry = await _setup_e1(hass, mqtt_mock, "off")
    try:
        entity_registry.async_remove(name)
        hass.states.async_remove(name)
        await hass.async_block_till_done()
        original = dict(entry.options)
        flow = hass.config_entries.options
        fid = (await section(hass, entry, tab))["flow_id"]
        prompt = await flow.async_configure(fid, data)
        assert prompt.get("step_id") == "confirm_inputs"
        assert name in prompt["description_placeholders"]["inputs"]
        assert entry.options == original
        assert "external-source-uid" not in repr(entry.options["input_bindings"])
        result = await flow.async_configure(fid, {"confirm": True} if confirm else {})
        await hass.async_block_till_done()
        if confirm:
            assert result["type"] is FlowResultType.CREATE_ENTRY
            assert entry.options[key] == data[key]
            assert name not in entry.options.get("input_bindings", {})
        else:
            assert result["reason"] == "removal_cancelled"
            assert entry.options == original
    finally:
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
