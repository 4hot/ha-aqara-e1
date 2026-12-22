"""Confirming mirrored Off and Heat must not switch the originator off again."""

import pytest

from tests.sync_guards import check_mirror_ack


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("change", ["control", "settings", "rename"])
async def test_mirror_mode_ack(
    hass, mqtt_mock, freezer, which, change, hass_ws_client, entity_registry
):
    """Both delayed reports belong to commands sent before the reload."""
    await check_mirror_ack(
        hass,
        mqtt_mock,
        freezer,
        which,
        change,
        hass_ws_client,
        entity_registry,
        field="system_mode",
        reports=[({"mode": mode, "target": 23.5}, mode) for mode in ("off", "heat")],
    )
