"""HA can round the Away number and the climate setpoint independently."""

import pytest

from tests import test_mqtt as e1
from tests.test_audit_pair_beta import paired

display_cases = pytest.mark.parametrize(
    "scale,precision",
    [
        ("metric", None),
        ("us_customary", None),
        ("us_customary", 0.5),
        ("us_customary", 0.1),
    ],
)


def target_writes(mqtt_mock):
    """Return all setpoint writes, including attempts later reversed."""
    return [
        (topic, float(value))
        for topic, value, *_ in e1._commands(mqtt_mock)
        if topic.endswith("/occupied_heating_setpoint")
    ]


async def split_away(hass, mqtt_mock, freezer):
    """An integer Away number arrives before the E1 changes its preset."""
    await e1._report(hass, "external", target=20, away_target=8)
    mqtt_mock.async_publish.reset_mock()
    await e1._report(hass, "external", target=8, away_target=8)
    await e1._advance(hass, freezer, 1)
    await e1._report(hass, "external", target=8, preset="away", away_target=8)


@display_cases
async def test_split_away_precision(
    hass, mqtt_mock, freezer, climate_celsius, scale, precision
):
    """Syncing the preset must not copy a temporary temperature to the peer."""
    climate_celsius(precision)
    await hass.config.async_update(unit_system=scale)
    entry = await paired(hass, mqtt_mock)
    try:
        await split_away(hass, mqtt_mock, freezer)
        await e1._advance(hass, freezer, 7)
        assert not target_writes(mqtt_mock)
        if precision is not None:
            number = hass.states.get("number.radiator_away_preset_temperature")
            climate = hass.states.get("climate.radiator")
            assert float(number.state) == 46
            assert climate.attributes["temperature"] == (
                46.4 if precision == 0.1 else 46.5
            )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
