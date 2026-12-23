"""Restore a split Away response in the current HA scale."""

import pytest

from tests.test_audit_pair_beta import units
from tests.test_mqtt import _advance, _commands, _report, _setup_e1


@pytest.mark.parametrize("precision", [None, 0.5, 0.1])
@pytest.mark.parametrize("mode", ["constant_f", "constant_c", "f_to_c", "c_to_f"])
async def test_single_split_away(
    hass, mqtt_mock, freezer, climate_celsius, precision, mode
):
    climate_celsius(precision)
    begin, end = units(mode)
    await hass.config.async_update(unit_system=begin)
    entry = await _setup_e1(hass, mqtt_mock, "off")
    try:
        await _report(hass, "external", target=21)
        await _report(hass, "external", target=5, preset="away")
        await hass.config.async_update(unit_system=end)
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", target=5, preset="manual")
        await _advance(hass, freezer, 7)
        actual = [
            float(v)
            for k, v, *_ in _commands(mqtt_mock)
            if k.endswith("/occupied_heating_setpoint")
        ]
        assert actual == pytest.approx([21.0])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
