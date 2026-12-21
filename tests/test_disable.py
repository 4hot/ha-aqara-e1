"""Deliberate room Disable returns ownership, without a controller left running."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.translation import async_get_translations

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.schedule import schedule_store
from custom_components.aqara_e1.windows import snapshot_store
from tests.test_mqtt import (
    SET,
    _advance,
    _commands,
    _report,
    _respond,
    _setup_e1,
    _setup_room,
)

WINDOW = "binary_sensor.window"
INTERNAL = (f"{SET}/sensor", "internal", 0, False)


def _issue(hass, key):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"disable_recovery_{key}")


async def _disable(hass, entry):
    await hass.config_entries.async_set_disabled_by(
        entry.entry_id, ConfigEntryDisabler.USER
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize("vent", [True, False], ids=["ventilating", "idle"])
async def test_disable(hass, mqtt_mock, freezer, vent):
    """Reproduce both v0.5.9 cases and check 30 minutes offline plus re-enable."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    key = entry.entry_id
    await _report(hass, "external", target=23.5)
    if vent:
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 181)
        assert (f"{SET}/system_mode", "off", 0, False) in _commands(mqtt_mock)
        await _report(hass, "external", mode="off", target=23.5)
    _respond(hass, mqtt_mock, mode="off" if vent else "heat", target=23.5)
    await _disable(hass, entry)
    assert _commands(mqtt_mock) == [INTERNAL]
    assert hass.states.is_state("select.radiator", "internal")
    if vent:
        issue = _issue(hass, key)
        # Older Core versions cannot associate issues with a specific entry.
        assert issue.is_persistent and getattr(issue, "config_entry_id", None) is None
        assert issue.translation_placeholders["temperature"] == "23.5 °C"
        assert (await snapshot_store(hass, key).async_load())["temperature"] == 23.5
    else:
        assert _issue(hass, key) is None
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set(WINDOW, "off")
    await _advance(hass, freezer, 1801)
    assert not _commands(mqtt_mock)
    assert hass.states.is_state("climate.radiator", "off" if vent else "heat")

    await hass.config_entries.async_set_disabled_by(key, None)
    await hass.async_block_till_done()
    assert _issue(hass, key) is None
    assert hass.states.is_state("select.radiator", "external")
    if vent:
        await _advance(hass, freezer, 1199)
        assert hass.states.is_state("climate.radiator", "off")
        await _advance(hass, freezer, 2)
        assert (f"{SET}/system_mode", "heat", 0, False) in _commands(mqtt_mock)
        assert (f"{SET}/occupied_heating_setpoint", "23.5", 0, False) in _commands(
            mqtt_mock
        )
        assert await snapshot_store(hass, key).async_load() is None
    assert hass.states.is_state("climate.radiator", "heat")
    assert await hass.config_entries.async_unload(key)


@pytest.mark.parametrize("action", ["off", "away"])
async def test_manual_restart_during_disable(hass, mqtt_mock, freezer, action):
    """Re-enable must not undo the later dial setting, even within a slot."""
    plan = {"enabled": True, "week": [[[0, 1440, 21]] for _ in range(7)]}
    entry = await _setup_e1(hass, mqtt_mock, action, schedule=plan)
    await _report(hass, "external", target=21)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    paused = (
        {"preset": "away", "target": 5}
        if action == "away"
        else {"mode": "off", "target": 21}
    )
    await _report(hass, "external", **paused)
    _respond(hass, mqtt_mock, **paused)
    await _disable(hass, entry)
    hass.states.async_set(WINDOW, "off")
    await _report(hass, "internal", target=24)
    _respond(hass, mqtt_mock, target=24)
    await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await _advance(hass, freezer, 1201)
    assert not any(
        t.endswith(("/occupied_heating_setpoint", "/preset", "/system_mode"))
        for t, *_ in _commands(mqtt_mock)
    )
    assert hass.states.get("climate.radiator").attributes["temperature"] == 24
    assert await snapshot_store(hass, entry.entry_id).async_load() is None
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("window", ["off", "unknown", "unavailable", "restored"])
async def test_disable_during_away(hass, mqtt_mock, freezer, window):
    """Hand back the manual baseline only when every contact is known closed."""
    plan = {"enabled": True, "week": [[[0, 1440, 21]] for _ in range(7)]}
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=plan)
    key = entry.entry_id
    await _report(hass, "external", target=21)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", preset="away", target=5)
    if window == "restored":
        hass.states.async_set(WINDOW, "off", {"restored": True})
    else:
        hass.states.async_set(WINDOW, window)
    await hass.async_block_till_done()
    _respond(hass, mqtt_mock, preset="away", target=5)
    await _disable(hass, entry)
    if window == "off":
        assert _commands(mqtt_mock) == [
            INTERNAL,
            (f"{SET}/preset", "manual", 0, False),
            (f"{SET}/occupied_heating_setpoint", "22.5", 0, False),
        ]
        assert _issue(hass, key) is None
        assert await snapshot_store(hass, key).async_load() is None
        assert await schedule_store(hass, key).async_load() is None
    else:
        assert _commands(mqtt_mock) == [INTERNAL]
        assert _issue(hass, key).translation_placeholders["temperature"] == "22.5 °C"
        assert (await snapshot_store(hass, key).async_load())["temperature"] == 21
        assert (await schedule_store(hass, key).async_load())["manual"] == 22.5


async def test_disable_pair_and_remove(hass, mqtt_mock):
    """An unavailable peer cannot block the healthy one or leave stale Repairs."""
    entry = await _setup_room(hass, mqtt_mock)
    second = entry.runtime_data.controllers["climate.radiator2"].key
    hass.states.async_set("select.radiator2", "unavailable")
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    assert _commands(mqtt_mock) == [INTERNAL]
    assert _issue(hass, second).is_persistent
    assert _issue(hass, entry.entry_id) is None
    await hass.config_entries.async_remove(entry.entry_id)
    assert _issue(hass, second) is None
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"removal_recovery_{second}")


async def test_disable_no_confirmation(hass, mqtt_mock):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    mqtt_mock.async_publish.reset_mock()
    with patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 0.1):
        await _disable(hass, entry)
    assert _commands(mqtt_mock) == [INTERNAL]
    assert _issue(hass, entry.entry_id).is_persistent


@pytest.mark.parametrize(
    ("name", "uid"),
    [
        ("climate.radiator", "replacement_climate_zigbee2mqtt"),
        ("select.radiator", "replacement_sensor_zigbee2mqtt"),
    ],
)
async def test_disable_after_replacement(hass, mqtt_mock, entity_registry, name, uid):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    entity_registry.async_update_entity(name, new_unique_id=uid)
    await hass.async_block_till_done()
    mqtt_mock.async_publish.reset_mock()
    await _disable(hass, entry)
    assert not _commands(mqtt_mock)
    assert _issue(hass, entry.entry_id).is_persistent


async def test_disable_does_not_target_replaced_peer(hass, mqtt_mock, entity_registry):
    entry = await _setup_room(hass, mqtt_mock, sync_mode=True, sync_temperature=True)
    second = entry.runtime_data.controllers["climate.radiator2"].key
    entity_registry.async_update_entity(
        "climate.radiator2", new_unique_id="replacement_climate_zigbee2mqtt"
    )
    await hass.async_block_till_done()
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    assert _commands(mqtt_mock) == [INTERNAL]
    assert _issue(hass, entry.entry_id) is None
    assert _issue(hass, second).is_persistent


async def test_reload_keeps_ownership(hass, mqtt_mock):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    mqtt_mock.async_publish.reset_mock()
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert INTERNAL not in _commands(mqtt_mock)
    assert _issue(hass, entry.entry_id) is None


@pytest.mark.parametrize("lang", ["en", "ru", "uk"])
async def test_disable_repair_instructions(hass, lang):
    labels = await async_get_translations(hass, lang, "issues", [DOMAIN])
    description = labels[f"component.{DOMAIN}.issues.disable_recovery.description"]
    assert all(
        "{" + name + "}" in description
        for name in ("climate", "sensor", "mode", "preset", "temperature")
    )
