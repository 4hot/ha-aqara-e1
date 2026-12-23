"""When a window closes, no automatic heating command should bypass an E1 fault."""

import pytest

from tests.test_card_bindings import FIRST, _register
from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _report, _respond, _setup_e1
from tests.test_removal import PLAN, WINDOW
from tests.test_valve_faults import FAULTS


@pytest.mark.parametrize("ventilation", ["off", "away"])
@pytest.mark.parametrize(
    "case",
    [
        "normal",
        "setup",
        "calibrated",
        "valve_alarm",
        "assumed_window",
        "restored_window",
    ],
)
@pytest.mark.parametrize("schedule", [True, False])
async def test_after_window_closed(
    hass, mqtt_mock, freezer, entity_registry, case, ventilation, schedule
):
    entry = await _setup_e1(
        hass, mqtt_mock, ventilation, **({"schedule": PLAN} if schedule else {})
    )
    initial = 21 if schedule else 22.5
    await _report(hass, "external", target=initial)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    state = (
        {"mode": "off", "target": initial}
        if ventilation == "off"
        else {"preset": "away", "target": 5}
    )
    await _report(hass, "external", **state)
    if case in FAULTS:
        name = _register(hass, entity_registry, FIRST, case, "custom")
        hass.states.async_set(name, FAULTS[case][1])
        await _advance(hass, freezer, 8)
        assert entry.runtime_data.sync.isolated(FIRST)
    attrs = {
        "assumed_window": {"assumed_state": True},
        "restored_window": {"restored": True},
    }.get(case, {})
    hass.states.async_set(WINDOW, "off", attrs)
    _respond(hass, mqtt_mock, **state)
    await _advance(hass, freezer, 1201)
    if case in FAULTS:
        assert entry.runtime_data.sync.isolated(FIRST)
        assert hass.states.is_state(name, FAULTS[case][1])
    writes = _heating_writes(mqtt_mock)
    assert bool(writes) == (case == "normal"), writes
    windows = entry.runtime_data.controllers[FIRST].windows
    if case != "normal":
        assert windows.saved and windows.saved.temperature == initial
        if case in FAULTS:
            hass.states.async_set(name, FAULTS[case][0])
            await _advance(hass, freezer, 29)
        else:
            # The close delay starts at the confirmed Off, not the estimate.
            assert windows.open is None
            hass.states.async_set(WINDOW, "off")
            await _advance(hass, freezer, 1199)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 1)
    assert hass.states.is_state(FIRST, "heat")
    assert hass.states.get(FIRST).attributes["temperature"] == initial
    assert windows.saved is None
    assert await hass.config_entries.async_unload(entry.entry_id)
