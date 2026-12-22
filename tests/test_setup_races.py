"""Registry and room changes while a user is filling out a setup form."""

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.windows import snapshot_store
from tests.test_config_flow import (
    CLIMATE,
    EXTRA,
    PRIMARY,
    TEMPERATURE,
    register,
    replace_extra,
    section,
    start,
)
from tests.test_disable import WINDOW, _disable, _issue
from tests.test_mqtt import (
    TOPIC,
    _advance,
    _commands,
    _discover_e1,
    _report,
    _respond,
    _set_room_inputs,
    _setup_room,
)


@pytest.fixture
def devices(hass, device_registry, entity_registry, mqtt_mock):
    register(hass, device_registry, entity_registry, "0x1234", "")
    register(hass, device_registry, entity_registry, "0x5678", "2")
    entity_registry.async_get_or_create(
        "sensor",
        "test",
        "desk",
        suggested_object_id="desk",
        original_device_class="temperature",
    )
    hass.states.async_set("sensor.desk", "22", {"device_class": "temperature"})


@pytest.mark.parametrize(
    "selection", [[EXTRA], [PRIMARY, EXTRA]], ids=["primary", "extra"]
)
@pytest.mark.parametrize("step", ["user", "temperature", "ventilation"])
async def test_replaced_during_setup(
    hass, device_registry, entity_registry, devices, selection, step
):
    """The E1 offered on screen must still own its entity ID on submission."""
    flow = hass.config_entries.flow
    wizard = await start(hass)
    submit = flow.async_configure
    key = wizard["flow_id"]
    choice = {"climate": selection}
    if step != "user":
        await submit(key, choice)
    if step == "ventilation":
        await submit(key, TEMPERATURE)
    replace_extra(hass, device_registry, entity_registry)
    if step == "temperature":
        await submit(key, TEMPERATURE)
    result = await submit(key, choice if step == "user" else {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "thermostat_changed"
    assert not hass.config_entries.async_entries(DOMAIN)


@pytest.mark.parametrize("disabled", [True, False], ids=["disabled", "unloaded"])
async def test_remove_unloaded(hass, mqtt_mock, freezer, disabled):
    """An old form cannot orphan a pending recovery for a known E1."""
    entry = await _setup_room(hass, mqtt_mock, initial_target=23.5)
    key = entry.runtime_data.controllers[EXTRA].key
    original = entry.options
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 241)
    for topic in (TOPIC, TOPIC + "2"):
        await _report(hass, "external", topic=topic, preset="away", target=5)
    form = await section(hass, entry, "thermostats")
    if disabled:
        hass.states.async_set("select.radiator2", "unavailable")
        _respond(hass, mqtt_mock, preset="away", target=5)
        await _disable(hass, entry)
    else:
        assert await hass.config_entries.async_unload(entry.entry_id)
    mqtt_mock.async_publish.reset_mock()
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"extra_thermostats": []}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "room_not_loaded"
    assert entry.options == original
    assert (await snapshot_store(hass, key).async_load())["temperature"] == 23.5
    assert not _commands(mqtt_mock)
    if disabled:
        assert _issue(hass, key).is_persistent


@pytest.mark.parametrize("which", ["temperature", "ventilation"])
@pytest.mark.parametrize("editing", [True, False], ids=["options", "wizard"])
async def test_new_feedback_input(hass, mqtt_mock, entity_registry, which, editing):
    """A new integration output absent from the original exclusion list is unsafe."""
    if editing:
        entry = await _setup_room(hass, mqtt_mock)
        original = entry.options
        flow = hass.config_entries.options
        form = await section(hass, entry, which)
    else:
        await _discover_e1(hass)
        _set_room_inputs(hass)
        form = await start(hass)
        flow = hass.config_entries.flow
        await flow.async_configure(form["flow_id"], CLIMATE)
        if which == "ventilation":
            await flow.async_configure(
                form["flow_id"], {"temperature_sensors": ["sensor.left"]}
            )
    if which == "temperature":
        sensor = entity_registry.async_get_or_create(
            "sensor", DOMAIN, "our_average", original_device_class="temperature"
        )
        hass.states.async_set(sensor.entity_id, "23", {"device_class": "temperature"})
        field, error = "temperature_sensors", "invalid_temperature"
    else:
        sensor = entity_registry.async_get_or_create(
            "binary_sensor", DOMAIN, "our_ventilation"
        )
        hass.states.async_set(sensor.entity_id, "on")
        field, error = "windows", "invalid_windows"
    result = await flow.async_configure(form["flow_id"], {field: [sensor.entity_id]})
    if editing:
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == which
    assert result["errors"] == {field: error}
    flow.async_abort(form["flow_id"])
    if editing:
        assert entry.options == original
    else:
        assert not hass.config_entries.async_entries(DOMAIN)


async def test_temperature_replaced_before_save(hass, devices, entity_registry):
    """A new owner can present a valid temperature under a previous ID."""
    flow = hass.config_entries.flow
    key = (await start(hass))["flow_id"]
    await flow.async_configure(key, CLIMATE)
    await flow.async_configure(key, TEMPERATURE)
    entity_registry.async_update_entity("sensor.desk", new_unique_id="another_room")
    retry = await flow.async_configure(key, {})
    assert retry["type"] is FlowResultType.FORM
    assert retry["step_id"] == "temperature"
    assert retry["errors"] == {"temperature_sensors": "invalid_temperature"}
    assert not hass.config_entries.async_entries(DOMAIN)
    assert (await flow.async_configure(key, TEMPERATURE))["step_id"] == "ventilation"
    flow.async_abort(key)


@pytest.mark.parametrize(
    "section_id,domain,field,error",
    [
        ("temperature", "sensor", "temperature_sensors", "invalid_temperature"),
        ("ventilation", "binary_sensor", "windows", "invalid_windows"),
    ],
)
async def test_reselect_after_input_replacement(
    hass, mqtt_mock, entity_registry, section_id, domain, field, error
):
    """Refresh the picker after a warning, requiring an explicit second choice."""
    entry = await _setup_room(hass, mqtt_mock)
    original = entry.options
    source = entity_registry.async_get_or_create(
        domain, "test", "previous", suggested_object_id="desk_probe"
    )
    name = source.entity_id
    if domain == "sensor":
        hass.states.async_set(
            name, "21", {"device_class": "temperature", "unit_of_measurement": "°C"}
        )
    else:
        hass.states.async_set(name, "off")
    flow = hass.config_entries.options
    key = (await section(hass, entry, section_id))["flow_id"]
    entity_registry.async_update_entity(name, new_unique_id="replacement")
    warning = await flow.async_configure(key, {field: [name]})
    try:
        assert warning["type"] is FlowResultType.FORM
        assert warning["errors"] == {field: error}
        assert entry.options == original
        result = await flow.async_configure(key, {field: [name]})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        assert entry.options[field] == [name]
    finally:
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
