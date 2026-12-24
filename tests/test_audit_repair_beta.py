"""Check frost protection and recovery across live changes of units."""

import pytest

from tests.test_audit_pair_beta import paired, units
from tests.test_mqtt import TOPIC, _advance, _commands, _report


@pytest.mark.parametrize("mode", ["constant_f", "constant_c", "f_to_c", "c_to_f"])
@pytest.mark.parametrize("src", [0, 1])
@pytest.mark.parametrize("gap", [0, 12])
async def test_off_after_minimum(
    hass, mqtt_mock, freezer, climate_celsius, mode, src, gap
):
    climate_celsius()
    begin, end = units(mode)
    await hass.config.async_update(unit_system=begin)
    entry = await paired(hass, mqtt_mock)
    try:
        topics = [TOPIC, TOPIC + "2"]
        await hass.config.async_update(unit_system=end)
        if gap:
            await _report(hass, "external", target=5, topic=topics[src])
            await _advance(hass, freezer, gap)
        await _report(hass, "external", target=5, mode="off", topic=topics[src])
        await _advance(hass, freezer, 36 - gap)
        actual = [
            (k, v)
            for k, v, *_ in _commands(mqtt_mock)
            if k.endswith(("/occupied_heating_setpoint", "/system_mode"))
        ]
        assert not [
            k
            for k, v in actual
            if k.startswith(topics[1 - src] + "/set/") or k.endswith("/system_mode")
        ]
        if not gap:
            assert [float(v) for k, v in actual] == pytest.approx([20.0])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
