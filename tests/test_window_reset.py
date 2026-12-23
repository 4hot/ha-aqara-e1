"""When setup starts during the open delay, the reset minimum is not a trusted target."""

import pytest

from tests.test_card_bindings import FIRST, _register
from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import _advance, _report, _respond, _setup_e1
from tests.test_valve_faults import FAULTS


@pytest.mark.parametrize("diagnostic", ["normal", "setup", "calibrated", "valve_alarm"])
@pytest.mark.parametrize("target", [22.5, 23.5])
async def test_window_reset(
    hass, mqtt_mock, entity_registry, freezer, diagnostic, target
):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    try:
        await _report(hass, "external", target=target)
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 174)
        if diagnostic != "normal":
            signal = _register(hass, entity_registry, FIRST, diagnostic, "custom")
            hass.states.async_set(signal, FAULTS[diagnostic][1])
            await _advance(hass, freezer, 1)
            assert entry.runtime_data.sync.isolated(FIRST)
            await _report(hass, "external", target=5)
        await _advance(hass, freezer, 7)
        window = entry.runtime_data.controllers[FIRST].windows
        early = _heating_writes(mqtt_mock)
        if diagnostic == "normal":
            assert window.saved and window.saved.temperature == target
            assert any(
                value == "off" for key, value in early if key.endswith("/system_mode")
            )
            mode = "off"
        else:
            assert window.saved is None and not early
            mode = "heat"
            await _report(hass, "external", target=5, mode=mode)
            await _advance(hass, freezer, 1)
        await _report(hass, "external", target=target, mode=mode)
        if diagnostic != "normal":
            hass.states.async_set(signal, FAULTS[diagnostic][0])
        _respond(hass, mqtt_mock, mode=mode, target=target)
        await _advance(hass, freezer, 29)
        if diagnostic != "normal":
            assert window.saved is None and not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 6)
        assert not entry.runtime_data.sync.isolated(FIRST)
        assert hass.states.is_state(FIRST, "off")
        assert window.saved and window.saved.temperature == target
        assert hass.states.get(FIRST).attributes["temperature"] == target
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, 1201)
        assert hass.states.is_state(FIRST, "heat")
        assert hass.states.get(FIRST).attributes["temperature"] == target, (
            early,
            _heating_writes(mqtt_mock),
        )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
