"""A reset target can outlive a diagnostic warning and the settling timer."""

import pytest

from tests.test_card_bindings import FIRST, _register
from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import _advance, _report, _respond, _setup_e1
from tests.test_valve_faults import FAULTS


@pytest.mark.parametrize("diagnostic", ["setup", "calibrated", "valve_alarm"])
@pytest.mark.parametrize("lag", [29, 31])
async def test_window_reset_late(
    hass, mqtt_mock, entity_registry, freezer, diagnostic, lag
):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    try:
        await _report(hass, "external", target=22.5)
        signal = _register(hass, entity_registry, FIRST, diagnostic, "custom")
        good, bad = FAULTS[diagnostic]
        hass.states.async_set(signal, good)
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 174)
        hass.states.async_set(signal, bad)
        await _advance(hass, freezer, 1)
        await _report(hass, "external", target=5)
        await _advance(hass, freezer, 7)
        window = entry.runtime_data.controllers[FIRST].windows
        assert window.saved is None and not _heating_writes(mqtt_mock)
        hass.states.async_set(signal, good)
        await _advance(hass, freezer, lag)
        # No temperature reports or manual changes in the settling period.
        mode = (
            "off"
            if any(
                k.endswith("/system_mode") and v == "off"
                for k, v in _heating_writes(mqtt_mock)
            )
            else "heat"
        )
        await _report(hass, "external", target=22.5, mode=mode)
        await _advance(hass, freezer, 3)
        if any(
            k.endswith("/system_mode") and v == "off"
            for k, v in _heating_writes(mqtt_mock)
        ):
            await _report(hass, "external", mode="off", target=22.5)
        snapshot = window.saved
        assert hass.states.get(FIRST).attributes["temperature"] == 22.5
        _respond(hass, mqtt_mock, mode=hass.states.get(FIRST).state, target=22.5)
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, 1201)
        assert hass.states.is_state(FIRST, "heat")
        assert hass.states.get(FIRST).attributes["temperature"] == 22.5, (
            snapshot,
            _heating_writes(mqtt_mock),
        )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
