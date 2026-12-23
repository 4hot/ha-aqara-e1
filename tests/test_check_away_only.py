"""Temperature-only sync must distinguish Away from an adjacent dial edit."""

from unittest.mock import patch

import pytest

from tests import test_audit_pair_beta as pair
from tests import test_mqtt as e1
from tests.test_check_away_fraction import display_cases, target_writes


@display_cases
async def test_temperature_only_split_away_precision(
    hass, mqtt_mock, freezer, climate_celsius, scale, precision
):
    climate_celsius(precision)
    await hass.config.async_update(unit_system=scale)

    async def paired_temperature_only(*args, **kwargs):
        kwargs["sync_mode"] = False
        return await e1._setup_room(*args, **kwargs)

    with patch.object(pair, "_setup_room", paired_temperature_only):
        entry = await pair.paired(hass, mqtt_mock)
    try:
        peer = f"{e1.TOPIC}2"
        topic = f"{peer}/set/occupied_heating_setpoint"
        await e1._report(hass, "external", target=20, away_target=8)
        mqtt_mock.async_publish.reset_mock()
        await e1._report(hass, "external", target=8, away_target=8)
        # Replay an immediate acknowledgement if the peer received a command.
        if (topic, pytest.approx(8)) in target_writes(mqtt_mock):
            await e1._report(hass, "external", target=8, topic=peer)
        await e1._advance(hass, freezer, 1)
        await e1._report(hass, "external", target=8, preset="away", away_target=8)
        await e1._advance(hass, freezer, 7)
        assert not target_writes(mqtt_mock)
        assert (
            hass.states.get("climate.radiator2").attributes["preset_mode"] == "manual"
        )

        # After returning to normal, just one step above Away is a real edit.
        await e1._report(hass, "external", target=20, away_target=8)
        await e1._report(hass, "external", target=8.5, away_target=8)
        assert target_writes(mqtt_mock) == [(topic, pytest.approx(8.5))]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
