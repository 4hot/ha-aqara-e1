"""A schedule changing mid-ventilation must not be sent to a quarantined E1."""

import pytest

from tests.test_card_bindings import FIRST, _register
from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _report, _respond, _setup_e1
from tests.test_removal import WINDOW
from tests.test_schedule_pair_gap import _start
from tests.test_valve_faults import FAULTS


@pytest.mark.parametrize("ventilation", ["off", "away"])
@pytest.mark.parametrize("case", ["normal", "setup", "calibrated", "valve_alarm"])
async def test_window_during_schedule_rotation(
    hass, mqtt_mock, freezer, entity_registry, case, ventilation
):
    await _start(hass, freezer)
    plan = {
        "enabled": True,
        "week": [[[600, 840, 21], [840, 960, 24]] for _ in range(7)],
    }
    entry = await _setup_e1(hass, mqtt_mock, ventilation, schedule=plan)
    await _report(hass, "external", target=21)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    state = (
        {"mode": "off", "target": 21}
        if ventilation == "off"
        else {"preset": "away", "target": 5}
    )
    await _report(hass, "external", **state)
    if case in FAULTS:
        name = _register(hass, entity_registry, FIRST, case, "custom")
        hass.states.async_set(name, FAULTS[case][1])
        await _advance(hass, freezer, 8)
        assert entry.runtime_data.sync.isolated(FIRST)
    hass.states.async_set(WINDOW, "off")
    _respond(hass, mqtt_mock, **state)
    await _advance(hass, freezer, 1201)
    if case in FAULTS:
        assert entry.runtime_data.sync.isolated(FIRST)
        assert hass.states.is_state(name, FAULTS[case][1])
        assert not _heating_writes(mqtt_mock)
        # A fault must neither apply the new slot early nor lose it entirely.
        hass.states.async_set(name, FAULTS[case][0])
        await _advance(hass, freezer, 29)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 1)
    writes = _heating_writes(mqtt_mock)
    assert writes and float(writes[-1][1]) == 24, writes
    assert hass.states.is_state(FIRST, "heat")
    assert hass.states.get(FIRST).attributes["temperature"] == 24
    assert await hass.config_entries.async_unload(entry.entry_id)
