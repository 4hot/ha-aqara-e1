"""When a scheduled command lands during ventilation, rounding must not trigger a retry."""

import pytest

from tests import test_mqtt as e1
from tests.test_check_bound import writes
from tests.test_disable import WINDOW
from tests.test_schedule import wed


@pytest.mark.parametrize("precision", [0.5, 1])
@pytest.mark.parametrize("action", ["off", "away"])
async def test_window_slot(
    hass, mqtt_mock, freezer, climate_celsius, action, precision
):
    climate_celsius(precision)
    await hass.config.async_update(unit_system="metric")
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 08:50:00+00:00")
    entry = await e1._setup_e1(hass, mqtt_mock, action, schedule=wed([600, 840, 21.5]))
    try:
        await e1._report(hass, "external", target=20)
        mqtt_mock.async_publish.reset_mock()
        hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, freezer, 181)
        if action == "away":
            await e1._report(hass, "external", target=5, preset="away")
        else:
            await e1._report(hass, "external", target=20, mode="off")
        hass.states.async_set(WINDOW, "off")
        await e1._advance(hass, freezer, 1201)
        assert writes(mqtt_mock) == pytest.approx([21.5])
        await e1._report(hass, "external", target=21.5)
        v = next(iter(entry.runtime_data.controllers.values()))
        temp = hass.states.get("climate.radiator").attributes["temperature"]
        phase = v.windows.phase
        for delay in (61, 121, 241, 481):
            await e1._advance(hass, freezer, delay)
        actual = writes(mqtt_mock)
        assert temp == (22 if precision == 1 else 21.5)
        assert phase == "idle"
        assert v.windows.phase == "idle"
        assert actual == pytest.approx([21.5])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
