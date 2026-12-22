"""Confirming two mirrored setpoints must not turn them into new dial edits."""

import pytest

from tests.sync_guards import check_mirror_ack


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("change", ["control", "settings", "rename"])
async def test_mirror_ack(
    hass, mqtt_mock, freezer, which, change, hass_ws_client, entity_registry
):
    """A delayed 24 °C report must never overwrite the requested 25 °C."""
    await check_mirror_ack(
        hass,
        mqtt_mock,
        freezer,
        which,
        change,
        hass_ws_client,
        entity_registry,
        field="occupied_heating_setpoint",
        reports=[({"target": 24}, "24.0"), ({"target": 25}, "25.0")],
    )
