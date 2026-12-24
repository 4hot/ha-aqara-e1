"""When schedule ends during a window pause, the window already restores the manual baseline."""

import pytest

from tests import test_mqtt as e1
from tests import test_schedule
from tests.test_check_bound import writes
from tests.test_disable import WINDOW

wednesday = test_schedule.wednesday


@pytest.mark.parametrize("action", ["off", "away"])
@pytest.mark.parametrize("precision,manual", [(0.5, 22), (1, 22), (1, 20)])
async def test_end_during_pause(
    hass, mqtt_mock, wednesday, climate_celsius, action, precision, manual
):
    climate_celsius(precision)
    entry = await e1._setup_e1(
        hass, mqtt_mock, action, schedule=test_schedule.wed([600, 840, 21.5])
    )
    try:
        await e1._report(hass, "external", target=manual)
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert writes(mqtt_mock) == [21.5]
        await e1._report(hass, "external", target=21.5)
        await e1._advance(hass, wednesday, 3 * 3600 + 45 * 60)
        hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, wednesday, 181)
        if action == "away":
            await e1._report(hass, "external", target=5, preset="away")
        else:
            await e1._report(hass, "external", target=21.5, mode="off")
        mqtt_mock.async_publish.reset_mock()
        hass.states.async_set(WINDOW, "off")
        await e1._advance(hass, wednesday, 1201)
        assert writes(mqtt_mock) == [manual]
        await e1._report(hass, "external", target=manual)
        await e1._advance(hass, wednesday, 61)
        result = writes(mqtt_mock)
        assert (
            next(iter(entry.runtime_data.controllers.values())).windows.phase == "idle"
        )
        assert result == [manual]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
