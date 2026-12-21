"""Release each valve only on permanent removal. Use real HA MQTT entities."""

from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.translation import async_get_translations

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.schedule import schedule_store
from custom_components.aqara_e1.windows import snapshot_store
from tests.test_mqtt import (
    SET,
    TOPIC,
    _advance,
    _commands,
    _report,
    _respond,
    _setup_e1,
    _setup_room,
)

WINDOW = "binary_sensor.window"
PLAN = {"enabled": True, "week": [[[0, 1440, 21]] for _ in range(7)]}


def _issue(hass, key):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"removal_recovery_{key}")


@pytest.mark.parametrize("action", ["off", "away"])
@pytest.mark.parametrize("schedule", [True, False])
async def test_remove_after_closure(hass, mqtt_mock, freezer, action, schedule):
    """Restore the pre-schedule target, never a temporary or Away setting."""
    entry = await _setup_e1(
        hass, mqtt_mock, action, **({"schedule": PLAN} if schedule else {})
    )
    target = 21 if schedule else 22.5
    await _report(hass, "external", target=target)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    state = (
        {"mode": "off", "target": target}
        if action == "off"
        else {"preset": "away", "target": 5}
    )
    await _report(hass, "external", **state)
    hass.states.async_set(WINDOW, "off")
    await _advance(hass, freezer, 10)
    _respond(hass, mqtt_mock, **state)
    await hass.config_entries.async_remove(entry.entry_id)
    assert _issue(hass, entry.entry_id) is None
    commands = [
        (topic.removeprefix(SET), value) for topic, value, *_ in _commands(mqtt_mock)
    ]
    assert commands == [
        ("/sensor", "internal"),
        *([("/system_mode", "heat")] if action == "off" else []),
        ("/preset", "manual"),
        ("/occupied_heating_setpoint", "22.5"),
    ]
    assert await snapshot_store(hass, entry.entry_id).async_load() is None
    assert await schedule_store(hass, entry.entry_id).async_load() is None
    assert hass.states.is_state("select.radiator", "internal")
    assert hass.states.is_state("climate.radiator", "heat")
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, freezer, 3600)
    assert not _commands(mqtt_mock)


@pytest.mark.parametrize("window", ["on", "unavailable", "unknown", "restored"])
async def test_no_heat_with_unconfirmed_windows(hass, mqtt_mock, freezer, window):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", mode="off")
    if window == "restored":
        hass.states.async_set(WINDOW, "off", {"restored": True})
    else:
        hass.states.async_set(WINDOW, window)
    await hass.async_block_till_done()
    _respond(hass, mqtt_mock, mode="off")
    await hass.config_entries.async_remove(entry.entry_id)
    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "internal", 0, False)]
    issue = _issue(hass, entry.entry_id)
    assert issue.is_persistent
    assert issue.translation_placeholders == {
        "climate": "climate.radiator",
        "sensor": "select.radiator",
        "mode": "heat",
        "preset": "manual",
        "temperature": "22.5 °C",
    }


@pytest.mark.parametrize("state", ["manual", "away", "off", "dial"])
async def test_schedule_removal_respects_manual_changes(hass, mqtt_mock, state):
    entry = await _setup_e1(hass, mqtt_mock, "off", schedule=PLAN)
    await _report(hass, "external", target=21)
    assert await hass.config_entries.async_unload(entry.entry_id)
    args = {
        "manual": {"target": 21},
        "away": {"preset": "away", "target": 5},
        "off": {"mode": "off", "target": 21},
        "dial": {"target": 24},
    }[state]
    await _report(hass, "external", **args)
    _respond(hass, mqtt_mock, **args)
    await hass.config_entries.async_remove(entry.entry_id)
    commands = _commands(mqtt_mock)
    assert commands[0] == (f"{SET}/sensor", "internal", 0, False)
    if state == "manual":
        assert commands[1:] == [(f"{SET}/occupied_heating_setpoint", "22.5", 0, False)]
        assert _issue(hass, entry.entry_id) is None
    else:
        assert len(commands) == 1
        assert (
            _issue(hass, entry.entry_id).translation_placeholders["temperature"]
            == "22.5 °C"
        )


@pytest.mark.parametrize("failure", ["disconnected", "no_ack", "unavailable"])
async def test_unconfirmed_keeps_recovery_details(hass, mqtt_mock, failure):
    entry = await _setup_e1(hass, mqtt_mock, "off", schedule=PLAN)
    await _report(hass, "external", target=21)
    if failure == "unavailable":
        hass.states.async_set("select.radiator", "unavailable")
    mqtt_mock.async_publish.reset_mock()
    with (
        patch(
            "custom_components.aqara_e1.removal.mqtt.is_connected",
            return_value=failure != "disconnected",
        ),
        patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 0.1),
    ):
        await hass.config_entries.async_remove(entry.entry_id)
    assert _commands(mqtt_mock) == (
        [(f"{SET}/sensor", "internal", 0, False)] if failure == "no_ack" else []
    )
    issue = _issue(hass, entry.entry_id)
    assert issue.is_persistent
    assert issue.translation_placeholders["temperature"] == "22.5 °C"


async def test_release_only_removed_peer(hass, mqtt_mock):
    entry = await _setup_room(hass, mqtt_mock)
    second = f"{TOPIC}2"
    key = entry.runtime_data.controllers["climate.radiator2"].key
    _respond(hass, mqtt_mock, channel=second, preset="auto", target=19.5)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "extra_thermostats": []}
    )
    await hass.async_block_till_done()
    assert [args for args in _commands(mqtt_mock) if args[0].endswith("/sensor")] == [
        (f"{second}/set/sensor", "internal", 0, False)
    ]
    assert _issue(hass, key) is None
    assert hass.states.is_state("select.radiator2", "internal")
    assert hass.states.is_state("select.radiator", "external")
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_independent_members(hass, mqtt_mock):
    entry = await _setup_room(hass, mqtt_mock)
    second = entry.runtime_data.controllers["climate.radiator2"].key
    hass.states.async_set("select.radiator2", "unavailable")
    _respond(hass, mqtt_mock)
    await hass.config_entries.async_remove(entry.entry_id)
    assert _issue(hass, second).is_persistent
    assert _issue(hass, entry.entry_id) is None
    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "internal", 0, False)]


async def test_removed_entry_never_targets_a_replacement(
    hass, mqtt_mock, entity_registry
):
    """A retained climate entity ID alone cannot authorize a command."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    assert await hass.config_entries.async_unload(entry.entry_id)
    entity_registry.async_update_entity(
        "climate.radiator", new_unique_id="replacement_climate_zigbee2mqtt"
    )
    mqtt_mock.async_publish.reset_mock()
    await hass.config_entries.async_remove(entry.entry_id)
    assert not _commands(mqtt_mock)
    assert _issue(hass, entry.entry_id).is_persistent


async def test_handoff_failure_preserves_settings(hass, mqtt_mock, caplog):
    """A write error must not discard the only copy of the user's target."""
    entry = await _setup_e1(hass, mqtt_mock, "off", schedule=PLAN)
    await _report(hass, "external", target=21)
    _respond(hass, mqtt_mock, target=21)
    respond = mqtt_mock.async_publish.side_effect

    async def fail_setpoint(topic, payload, *args, **kwargs):
        if topic == f"{SET}/occupied_heating_setpoint":
            raise HomeAssistantError("Disconnected during write to private-room")
        await respond(topic, payload)

    mqtt_mock.async_publish.side_effect = fail_setpoint
    await hass.config_entries.async_remove(entry.entry_id)
    assert hass.states.is_state("select.radiator", "internal")
    assert (
        _issue(hass, entry.entry_id).translation_placeholders["temperature"]
        == "22.5 °C"
    )
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.name == "custom_components.aqara_e1.removal"
    ]
    assert len(warnings) == 1 and "Repairs" in warnings[0]
    assert all(
        detail not in warnings[0]
        for detail in ("private-room", "radiator", "22.5", "preset", "mode")
    )


async def test_window_reopens_while_waiting_for_sensor(hass, mqtt_mock):
    entry = await _setup_e1(hass, mqtt_mock, "off", schedule=PLAN)
    await _report(hass, "external", target=21)
    _respond(hass, mqtt_mock, target=21)
    respond = mqtt_mock.async_publish.side_effect

    async def reopen(topic, payload, *args, **kwargs):
        hass.states.async_set(WINDOW, "on")
        await respond(topic, payload)

    mqtt_mock.async_publish.side_effect = reopen
    await hass.config_entries.async_remove(entry.entry_id)
    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "internal", 0, False)]
    assert _issue(hass, entry.entry_id).is_persistent


@pytest.mark.parametrize("lang", ["en", "ru", "uk"])
async def test_repair_instructions(hass, lang):
    labels = await async_get_translations(hass, lang, "issues", [DOMAIN])
    description = labels[f"component.{DOMAIN}.issues.removal_recovery.description"]
    assert all(
        "{" + name + "}" in description
        for name in ("climate", "sensor", "mode", "preset", "temperature")
    )
