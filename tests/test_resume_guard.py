"""Preserve the five-second reconnect guard across room edits."""

from unittest.mock import patch

import pytest

from tests import test_mqtt as e1
from tests.test_disable import _heating_writes
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_room_api import _get, _save
from tests.test_schedule_pair_gap import _available
from tests.test_window_disable_availability import (
    _discover_with_availability,
    _original_discovery,
)


async def _pair_with_availability(hass, mqtt_mock, which):
    """Only the chosen E1 follows the test availability topic."""

    async def discovery(ha, suffix=""):
        if (suffix == "2") == bool(which):
            await _discover_with_availability(ha, suffix=suffix)
        else:
            await _original_discovery(ha, suffix=suffix)

    with patch.object(e1, "_discover_e1", discovery):
        return await e1._setup_room(
            hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
        )


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("stale", ["off", "away", "setpoint"])
@pytest.mark.parametrize("change", ["control", "settings", "rename"])
@pytest.mark.parametrize("source", ["valve", "broker"])
async def test_resume(
    hass,
    mqtt_mock,
    entity_registry,
    freezer,
    hass_ws_client,
    which,
    stale,
    change,
    source,
):
    """A cached report two seconds after reconnect must stay local, even on reload."""
    if source == "valve":
        entry = await _pair_with_availability(hass, mqtt_mock, which)
        await _available(hass, False)
        assert hass.states.is_state(CLIMATES[which], "unavailable")
        await e1._advance(hass, freezer, 60)
        await _available(hass, True)
    else:
        entry = await e1._setup_room(
            hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
        )
        entry.runtime_data._connection(False)
        await e1._advance(hass, freezer, 60)
        entry.runtime_data._connection(True)
    await e1._advance(hass, freezer, 1)

    room = entry.runtime_data
    if change == "settings":
        ws = await hass_ws_client()
        draft = await _get(ws, entry.entry_id)
        draft["settings"]["fallback_delay"] = 9
        res = await _save(ws, draft)
        assert res["success"], res
        await hass.async_block_till_done()
    elif change == "rename":
        entity_registry.async_update_entity(
            "number.radiator", new_entity_id="number.renamed"
        )
        await hass.async_block_till_done()
    if change != "control":
        assert room is not entry.runtime_data

    await e1._advance(hass, freezer, 1)
    assert hass.states.is_state(CLIMATES[which], "heat")
    mqtt_mock.async_publish.reset_mock()
    await e1._report(
        hass,
        "external",
        topic=TOPICS[which],
        mode="off" if stale == "off" else "heat",
        preset="away" if stale == "away" else "manual",
        target={"off": 23.5, "away": 5, "setpoint": 19}[stale],
    )
    await e1._advance(hass, freezer, 7)
    writes = _heating_writes(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not writes, writes
