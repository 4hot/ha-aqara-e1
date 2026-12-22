"""Registry changes and permanent loss. No physical valve or broker is needed."""

from unittest.mock import patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir

from custom_components.aqara_e1.const import DOMAIN
from tests.test_config_flow import section
from tests.test_disable import _disable
from tests.test_identity import FIRST, SECOND, _withdraw
from tests.test_mqtt import (
    SET,
    TEMPERATURE,
    TOPIC,
    _advance,
    _commands,
    _report,
    _respond,
    _setup_e1,
    _setup_room,
)


def _rename(registry, domain, suffix=""):
    """Keep the original MQTT unique ID and change only the HA entity ID."""
    old_name = f"{domain}.radiator{suffix}"
    new_name = f"{domain}.new_room"
    old_uid = registry.async_get(old_name).unique_id
    registry.async_update_entity(old_name, new_entity_id=new_name)
    assert registry.async_get(new_name).unique_id == old_uid


def _check_binding(entry, changed, *, second=False):
    """Check both persisted IDs and active listeners before the minute retry."""
    saved = entry.options["extra_thermostats"][0] if second else entry.data
    old = "radiator2" if second else "radiator"

    def expected(domain):
        return f"{domain}.{'new_room' if domain in changed else old}"

    assert saved["climate"] == expected("climate")
    assert saved["sensor_select"] == expected("select")
    assert saved["temperature_input"] == expected("number")
    controller = entry.runtime_data.controllers[saved["climate"]]
    assert controller.identity.matches()
    assert controller.feed.select == saved["sensor_select"]
    assert controller.feed.number == saved["temperature_input"]


async def _change_temperature(hass, mqtt_mock, freezer):
    """The other sensor stays at 21 degrees, so both valves should get 22."""
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set("sensor.left", "23", TEMPERATURE)
    await _advance(hass, freezer, 301)
    return _commands(mqtt_mock)


@pytest.mark.parametrize("when", ["live", "disabled"])
@pytest.mark.parametrize(
    "order",
    [("climate", "select", "number"), ("number", "select", "climate", "switch")],
    ids=["climate-first", "number-first"],
)
async def test_batch_rename(hass, mqtt_mock, entity_registry, freezer, when, order):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    if when == "disabled":
        _respond(hass, mqtt_mock)
        await _disable(hass, entry)
    with patch.object(
        hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload
    ) as reload_entry:
        for domain in order:
            _rename(entity_registry, domain)
        await hass.async_block_till_done()
        if when == "live":
            reload_entry.assert_awaited_once_with(entry.entry_id)
    if when == "disabled":
        await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
        await hass.async_block_till_done()
    _check_binding(entry, order)
    await _report(hass, "external")
    result = await _change_temperature(hass, mqtt_mock, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    assert (f"{SET}/external_temperature_input", "22", 0, False) in result


@pytest.mark.parametrize("device", ["first", "second"])
@pytest.mark.parametrize("wait_between", [True, False], ids=["sequential", "batch"])
async def test_pair_rename(
    hass, mqtt_mock, entity_registry, freezer, device, wait_between
):
    suffix = "" if device == "first" else "2"
    entry = await _setup_room(hass, mqtt_mock, initial_target=23.5)
    for domain in ("climate", "select", "number"):
        _rename(entity_registry, domain, suffix)
        if wait_between:
            await hass.async_block_till_done()
    await hass.async_block_till_done()
    for member in ("first", "second"):
        changed = ("climate", "select", "number") if member == device else ()
        _check_binding(entry, changed, second=member == "second")
    await _report(hass, "external", topic=TOPIC + suffix)
    result = await _change_temperature(hass, mqtt_mock, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    for topic in (TOPIC, TOPIC + "2"):
        assert (f"{topic}/set/external_temperature_input", "22", 0, False) in result


@pytest.mark.parametrize("which", ["climate", "select", "number", "unchanged"])
async def test_single_disabled(hass, mqtt_mock, entity_registry, freezer, which):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    if which != "unchanged":
        _rename(entity_registry, which)
        await hass.async_block_till_done()
    await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await hass.async_block_till_done()
    _check_binding(entry, (which,))
    await _report(hass, "external")
    result = await _change_temperature(hass, mqtt_mock, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    assert (f"{SET}/external_temperature_input", "22", 0, False) in result


async def test_erased_extra(hass, mqtt_mock, entity_registry, freezer):
    """Keep the saved target until permanent loss is explicitly confirmed."""
    entry = await _setup_room(hass, mqtt_mock, initial_target=23.5)
    flow = hass.config_entries.options
    original = entry.options
    uid = entity_registry.async_get(SECOND).unique_id
    key = entry.runtime_data.controllers[SECOND].key
    issue = f"removal_recovery_{key}"

    async def remove_extra():
        form = await section(hass, entry, "thermostats")
        return await flow.async_configure(form["flow_id"], {"extra_thermostats": []})

    hass.states.async_set("binary_sensor.window", "on")
    await _advance(hass, freezer, 241)
    await _report(hass, "external", topic=TOPIC + "2", preset="away", target=5)
    assert entry.runtime_data.controllers[SECOND].windows.saved.temperature == 23.5
    hass.states.async_set(SECOND, "unavailable")
    blocked = await remove_extra()
    assert blocked["errors"] == {"extra_thermostats": "active_ventilation"}
    flow.async_abort(blocked["flow_id"])
    await _withdraw(hass, "2")
    assert entity_registry.async_get(SECOND) is None
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set("binary_sensor.window", "off")
    await _advance(hass, freezer, 1201)
    await _report(hass, "external", target=23.5)
    await _advance(hass, freezer, 1201)

    prompt = await remove_extra()
    assert prompt["step_id"] == "confirm_removal"
    assert prompt["description_placeholders"] == {"thermostats": f"`{SECOND}`"}
    assert entry.options == original
    cancelled = await flow.async_configure(prompt["flow_id"], {})
    assert cancelled["reason"] == "removal_cancelled"
    assert entry.options == original
    assert not ir.async_get(hass).async_get_issue(DOMAIN, issue)

    # Even partial rediscovery under another name invalidates the prompt.
    prompt = await remove_extra()
    [mqtt] = hass.config_entries.async_entries("mqtt")
    item = entity_registry.async_get_or_create(
        "climate", "mqtt", uid, config_entry=mqtt, suggested_object_id="rediscovered"
    )
    if item.entity_id == SECOND:
        item = entity_registry.async_update_entity(
            SECOND, new_entity_id="climate.rediscovered"
        )
    result = await flow.async_configure(prompt["flow_id"], {"confirm": True})
    assert result["reason"] == "settings_changed"
    assert entry.options == original
    entity_registry.async_remove(item.entity_id)
    await hass.async_block_till_done()

    prompt = await remove_extra()
    result = await flow.async_configure(prompt["flow_id"], {"confirm": True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {**original, "extra_thermostats": []}
    assert set(entry.runtime_data.controllers) == {FIRST}
    recovery = ir.async_get(hass).async_get_issue(DOMAIN, issue)
    assert recovery.is_persistent
    assert recovery.translation_placeholders["temperature"] == "23.5 °C"
    assert recovery.translation_placeholders["preset"] == "manual"
    assert recovery.translation_placeholders["climate"] == SECOND
    assert all(topic.startswith(SET + "/") for topic, *_ in _commands(mqtt_mock))
    assert await hass.config_entries.async_unload(entry.entry_id)
