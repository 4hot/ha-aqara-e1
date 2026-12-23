"""A split arrival must retain the pre-Away target for a later split exit."""

import pytest

from tests import test_mqtt as e1
from tests.test_check_away_fraction import display_cases, split_away, target_writes


@display_cases
async def test_restore_after_split_away_precision(
    hass, mqtt_mock, freezer, climate_celsius, scale, precision
):
    climate_celsius(precision)
    await hass.config.async_update(unit_system=scale)
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        await split_away(hass, mqtt_mock, freezer)
        mqtt_mock.async_publish.reset_mock()
        await e1._report(hass, "external", target=8, away_target=8)
        await e1._advance(hass, freezer, 7)
        assert target_writes(mqtt_mock) == [
            (f"{e1.TOPIC}/set/occupied_heating_setpoint", pytest.approx(20))
        ]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
