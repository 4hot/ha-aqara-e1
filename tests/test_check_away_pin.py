"""A number can use a unit independent of the climate and HA defaults."""

import pytest

from tests import test_mqtt as e1
from tests.test_audit_pair_beta import paired
from tests.test_check_away_fraction import split_away, target_writes


@pytest.mark.parametrize("unit", ["°C", "°F", "K"])
async def test_split_away_pinned(
    hass, entity_registry, mqtt_mock, freezer, climate_celsius, unit
):
    climate_celsius()
    await hass.config.async_update(unit_system="metric")
    entry = await paired(hass, mqtt_mock)
    try:
        aid = "number.radiator_away_preset_temperature"
        entity_registry.async_update_entity_options(
            aid, "number", {"unit_of_measurement": unit}
        )
        await hass.async_block_till_done()
        await split_away(hass, mqtt_mock, freezer)
        assert hass.states.get(aid).attributes["unit_of_measurement"] == unit
        await e1._advance(hass, freezer, 7)
        assert not target_writes(mqtt_mock)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
