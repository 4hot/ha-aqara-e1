"""Match a requested E1 slot against the 1 °C report, even when it rounds."""

import pytest

from tests import test_mqtt as e1
from tests import test_schedule
from tests.test_check_bound import writes

# Register the existing async fixture in this module.
wednesday = test_schedule.wednesday


@pytest.mark.parametrize(
    "scale,precision",
    [("metric", None), ("metric", 1), ("us_customary", 1), ("us_customary", 0.1)],
)
@pytest.mark.parametrize("slot", [21.5, 22])
async def test_slot_half_step(
    hass, mqtt_mock, wednesday, climate_celsius, slot, scale, precision
):
    climate_celsius(precision)
    await hass.config.async_update(unit_system=scale)
    entry = await e1._setup_e1(
        hass, mqtt_mock, "off", schedule=test_schedule.wed([600, 840, slot])
    )
    try:
        await e1._report(hass, "external", target=20)
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert writes(mqtt_mock) == pytest.approx([slot])
        await e1._report(hass, "external", target=slot)
        temp = hass.states.get("climate.radiator").attributes["temperature"]
        await e1._advance(hass, wednesday, 14400)
        actual = writes(mqtt_mock)
        if scale == "metric":
            assert temp == (round(slot) if precision == 1 else slot)
        assert actual == pytest.approx([slot, 20])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
