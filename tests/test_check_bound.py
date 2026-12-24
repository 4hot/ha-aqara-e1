"""Out-of-scale E1 reports may not be reinterpreted as a valid temperature in another unit."""

import pytest

from tests import test_mqtt as e1
from tests.test_disable import WINDOW
from tests.test_schedule import wed


def writes(mock):
    return [
        float(v)
        for topic, v, *_ in e1._commands(mock)
        if topic.endswith("/occupied_heating_setpoint")
    ]


@pytest.mark.parametrize("flow", ["ventilation", "schedule"])
@pytest.mark.parametrize("target", [20, 41, 55])
async def test_invalid_scale(hass, mqtt_mock, freezer, climate_celsius, flow, target):
    climate_celsius()
    await hass.config.async_update(unit_system="metric")
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 08:59:51+00:00")
    kw = {"schedule": wed([600, 840, 21])} if flow == "schedule" else {}
    entry = await e1._setup_e1(hass, mqtt_mock, "off", **kw)
    try:
        await e1._report(hass, "external", target=target)
        state = hass.states.get("climate.radiator")
        assert state.attributes["temperature"] == target
        assert state.attributes["max_temp"] == 30
        mqtt_mock.async_publish.reset_mock()
        if flow == "schedule":
            await e1._advance(hass, freezer, 9)
            if writes(mqtt_mock):
                await e1._report(hass, "external", target=21)
            await e1._advance(hass, freezer, 14400)
        else:
            hass.states.async_set(WINDOW, "on")
            await e1._advance(hass, freezer, 181)
            if any(k.endswith("/system_mode") for k, *_ in e1._commands(mqtt_mock)):
                await e1._report(hass, "external", target=21, mode="off")
            hass.states.async_set(WINDOW, "off")
            await e1._advance(hass, freezer, 1201)
        result = writes(mqtt_mock)
        if target == 20:
            assert result[-1:] == pytest.approx([20])
        else:
            assert not result
            assert not any(
                k.endswith("/system_mode") for k, *_ in e1._commands(mqtt_mock)
            )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
