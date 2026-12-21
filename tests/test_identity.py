"""Reproduce Zigbee2MQTT replacements without changing the saved room."""

import json
from unittest.mock import patch

import pytest
from homeassistant.helpers import issue_registry as ir

from custom_components.aqara_e1.const import DOMAIN
from tests.ha import async_fire_mqtt_message
from tests.test_mqtt import (
    SET,
    TEMPERATURE,
    TOPIC,
    _advance,
    _commands,
    _discover_e1,
    _report,
    _setup_e1,
    _setup_room,
)

FIRST = "climate.radiator"
SECOND = "climate.radiator2"
REPLACEMENT = TOPIC + "3"
WINDOW = "binary_sensor.window"
ALL = ("climate", "select", "number", "switch", "number/away")


def _issue(hass, key):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"identity_{key}")


async def _withdraw(hass, suffix, parts=ALL):
    """Remove MQTT discovery records, freeing the HA entity IDs for reuse."""
    ieee = f"0x{int(suffix or 1):016x}"
    for part in parts:
        domain, _, node = part.partition("/")
        path = f"{domain}/{ieee}/" + (f"{node}/" if node else "")
        async_fire_mqtt_message(hass, f"homeassistant/{path}config", "")
    await hass.async_block_till_done()


async def _replace(hass, registry, suffix="", *, feature=None):
    """Discover another IEEE address and MQTT topic with the original HA names."""
    name = f"radiator{suffix}"
    control = f"{feature or 'climate'}.{name}"
    previous = registry.async_get(control).unique_id
    await _withdraw(hass, suffix, (feature,) if feature else ALL)
    assert registry.async_get(control) is None

    def discover(hass, topic, payload):
        data = json.loads(payload)
        default = data["default_entity_id"]
        if not feature or default == f"{feature}.radiator3":
            data["default_entity_id"] = default.replace("radiator3", name)
            async_fire_mqtt_message(hass, topic, json.dumps(data))

    with patch("tests.test_mqtt.async_fire_mqtt_message", discover):
        await _discover_e1(hass, "3")
    assert registry.async_get(control).unique_id != previous
    source = "internal" if feature == "select" else "external"
    await _report(hass, source, target=21.5, topic=REPLACEMENT)


async def test_reused_climate_cannot_receive_window_off(
    hass, mqtt_mock, entity_registry, freezer
):
    """The original select and number do not authorize a replacement climate."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external", target=23.5)
    mqtt_mock.async_publish.reset_mock()
    await _replace(hass, entity_registry, feature="climate")
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    assert not _commands(mqtt_mock)
    assert _issue(hass, entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_replaced_peer_cannot_send_or_receive_room_commands(
    hass, mqtt_mock, entity_registry, freezer
):
    """The healthy valve still responds to open windows in an isolated pair."""
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_temperature=True, sync_mode=True
    )
    key = entry.runtime_data.controllers[SECOND].key
    await _replace(hass, entity_registry, suffix="2")
    await _report(hass, "external", target=24.5)
    await _advance(hass, freezer, 12)
    await _report(hass, "external", target=19.5, preset="auto", topic=REPLACEMENT)
    await _advance(hass, freezer, 12)
    assert not _commands(mqtt_mock)
    assert not entry.runtime_data.can_enable_schedule()
    for climate, valve in entry.runtime_data.controllers.items():
        switch = entity_registry.async_get_entity_id(
            "switch", DOMAIN, f"{valve.key}_schedule"
        )
        status = hass.states.get(switch)
        if climate == SECOND:
            assert status.state == "unavailable"
        else:
            assert status.attributes["member_count"] == 1
            assert set(status.attributes["members"]) == {FIRST}
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 241)
    assert (f"{SET}/preset", "away", 0, False) in _commands(mqtt_mock)
    assert all(topic.startswith(SET + "/") for topic, *_ in _commands(mqtt_mock))
    assert _issue(hass, key)
    assert not _issue(hass, entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("domain", ["select", "number"])
async def test_reused_feed_control(hass, mqtt_mock, entity_registry, freezer, domain):
    """A valid climate UID alone must not authorize its old feed entity IDs."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    mqtt_mock.async_publish.reset_mock()
    await _replace(hass, entity_registry, feature=domain)
    hass.states.async_set("sensor.left", "23", TEMPERATURE)
    await _advance(hass, freezer, 301)
    assert not any(
        topic.startswith(REPLACEMENT + "/") for topic, *_ in _commands(mqtt_mock)
    )
    assert _issue(hass, entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_valid_number_uid_cannot_authorize_another_device(
    hass, mqtt_mock, entity_registry, freezer
):
    """Keep the original discovery unique ID but reassign its registry owner."""
    entry = await _setup_room(hass, mqtt_mock)
    entity_registry.async_update_entity(
        "number.radiator", device_id=entity_registry.async_get(SECOND).device_id
    )
    hass.states.async_set("sensor.left", "23", TEMPERATURE)
    await _advance(hass, freezer, 301)
    writes = [
        (topic, value)
        for topic, value, *_ in _commands(mqtt_mock)
        if topic.endswith("/external_temperature_input")
    ]
    assert writes == [(f"{TOPIC}2/set/external_temperature_input", "22")]
    assert _issue(hass, entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_absent_number_still_allows_fallback_and_ventilation(
    hass, mqtt_mock, freezer
):
    """Missing discovery is different from discovery of a different thermostat."""
    entry = await _setup_e1(hass, mqtt_mock, "off", fallback_delay=2)
    await _report(hass, "external")
    mqtt_mock.async_publish.reset_mock()
    await _withdraw(hass, "", ("number",))
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 121)
    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "internal", 0, False)]
    await _report(hass, "internal")
    await _advance(hass, freezer, 60)
    assert _commands(mqtt_mock)[1:] == [(f"{SET}/system_mode", "off", 0, False)]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_remove_replaced_peer_with_open_window(
    hass, mqtt_mock, entity_registry, freezer
):
    """Release by original UID, never transfer pending settings to a replacement."""
    entry = await _setup_room(hass, mqtt_mock, initial_target=23.5)
    key = entry.runtime_data.controllers[SECOND].key
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 241)
    assert entry.runtime_data.controllers[SECOND].windows.saved
    await _replace(hass, entity_registry, suffix="2")
    mqtt_mock.async_publish.reset_mock()
    flow = hass.config_entries.options
    menu = await flow.async_init(entry.entry_id)
    form = await flow.async_configure(menu["flow_id"], {"next_step_id": "thermostats"})
    await flow.async_configure(form["flow_id"], {"extra_thermostats": []})
    await hass.async_block_till_done()
    assert set(entry.runtime_data.controllers) == {FIRST}
    assert not _issue(hass, key)
    recovery = ir.async_get(hass).async_get_issue(DOMAIN, f"removal_recovery_{key}")
    assert recovery.translation_placeholders["temperature"] == "23.5 °C"
    assert not any(t.startswith(REPLACEMENT + "/") for t, *_ in _commands(mqtt_mock))
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reload_checks_saved_uid_and_original_device_recovers(
    hass, mqtt_mock, entity_registry, freezer
):
    """A fresh controller must reject existing foreign IDs before its first write."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await _replace(hass, entity_registry)
    mqtt_mock.async_publish.reset_mock()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _advance(hass, freezer, 301)
    assert not _commands(mqtt_mock)
    assert _issue(hass, entry.entry_id)

    await _withdraw(hass, "3")
    await _discover_e1(hass)
    await _report(hass, "external")
    assert entity_registry.async_get(FIRST).unique_id == entry.unique_id
    # Discovery starts with an unknown selector. After the original E1
    # confirms external, resume sending room readings to its own topic.
    assert _commands(mqtt_mock) == [
        (f"{SET}/sensor", "external", 0, False),
        (f"{SET}/external_temperature_input", "20.5", 0, False),
    ]
    assert not _issue(hass, entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_identity_change_during_window_restore(
    hass, mqtt_mock, entity_registry, freezer
):
    """Re-check the target after a service call yields to the registry."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external", target=23.5)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", mode="off", target=23.5)
    mqtt_mock.async_publish.reset_mock()

    async def replace_after_heat(topic, payload, *args, **kwargs):
        if topic == f"{SET}/system_mode" and payload == "heat":
            entity_registry.async_update_entity(
                FIRST, new_unique_id="replacement_climate_zigbee2mqtt"
            )

    mqtt_mock.async_publish.side_effect = replace_after_heat
    hass.states.async_set(WINDOW, "off")
    await _advance(hass, freezer, 1201)
    assert _commands(mqtt_mock) == [(f"{SET}/system_mode", "heat", 0, False)]
    assert _issue(hass, entry.entry_id)
    assert entry.runtime_data.controllers[FIRST].windows.saved.temperature == 23.5
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_verified_renames_keep_room_working(
    hass, mqtt_mock, entity_registry, freezer
):
    """Renaming the original MQTT entities must not look like valve replacement."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    for domain in ("climate", "select", "number"):
        entity_registry.async_update_entity(
            f"{domain}.radiator", new_entity_id=f"{domain}.living_room"
        )
        await hass.async_block_till_done()
    assert entry.data["climate"] == "climate.living_room"
    assert entry.data["sensor_select"] == "select.living_room"
    assert entry.data["temperature_input"] == "number.living_room"
    assert entity_registry.async_get("climate.living_room").unique_id == entry.unique_id
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external")
    hass.states.async_set("sensor.left", "23", TEMPERATURE)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    assert (f"{SET}/external_temperature_input", "22", 0, False) in _commands(mqtt_mock)
    assert (f"{SET}/system_mode", "off", 0, False) in _commands(mqtt_mock)
    assert not _issue(hass, entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)
