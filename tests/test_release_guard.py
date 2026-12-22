"""Recheck the valve before a final schedule handoff."""

import pytest

from tests.test_card_bindings import FIRST, _register
from tests.test_disable import _disable, _heating_writes
from tests.test_disable import _issue as disable_issue
from tests.test_mqtt import SET, _advance, _report, _respond, _setup_e1
from tests.test_removal import PLAN
from tests.test_removal import _issue as removal_issue
from tests.test_valve_faults import FAULTS


async def _check_handoff(
    hass, mqtt_mock, freezer, entity_registry, entry, field, action, *, ventilating
):
    """Keep the internal probe handoff independent of unsafe climate writes."""
    if field != "normal":
        name = _register(hass, entity_registry, FIRST, field, "custom")
        hass.states.async_set(name, FAULTS[field][1])
    await _advance(hass, freezer, 8)
    if field != "normal":
        assert entry.runtime_data.sync.isolated(FIRST)
    if ventilating:
        _respond(hass, mqtt_mock, mode="off", target=22.5)
    else:
        _respond(hass, mqtt_mock, target=21)
    if action == "disable":
        await _disable(hass, entry)
        issue = disable_issue(hass, entry.entry_id)
    else:
        await hass.config_entries.async_remove(entry.entry_id)
        issue = removal_issue(hass, entry.entry_id)

    assert hass.states.is_state("select.radiator", "internal")
    writes = _heating_writes(mqtt_mock)
    if field != "normal":
        assert hass.states.is_state(name, FAULTS[field][1])
        assert not writes
        assert issue and issue.is_persistent
        assert issue.translation_placeholders["temperature"] == "22.5 °C"
    else:
        expected = []
        if ventilating:
            expected.extend(
                [(f"{SET}/system_mode", "heat"), (f"{SET}/preset", "manual")]
            )
        expected.append((f"{SET}/occupied_heating_setpoint", "22.5"))
        assert writes == expected
        assert issue is None


@pytest.mark.parametrize("action", ["disable", "remove"])
@pytest.mark.parametrize("field", ["normal", *FAULTS])
async def test_release_guard(hass, mqtt_mock, freezer, entity_registry, field, action):
    entry = await _setup_e1(hass, mqtt_mock, "off", schedule=PLAN)
    await _report(hass, "external", target=21)
    await _check_handoff(
        hass,
        mqtt_mock,
        freezer,
        entity_registry,
        entry,
        field,
        action,
        ventilating=False,
    )
