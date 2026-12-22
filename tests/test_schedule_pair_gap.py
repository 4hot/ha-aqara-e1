"""Protect later manual choices after an interrupted schedule-only handoff."""

from unittest.mock import patch

import pytest

from tests import test_mqtt as e1
from tests.ha import async_fire_mqtt_message
from tests.test_disable import WINDOW, _disable, _heating_writes
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_window_disable_availability import (
    AVAILABILITY,
    _discover_with_availability,
    _original_discovery,
)


def _plan(temperature):
    """10:00–14:00 every day."""
    return {"enabled": True, "week": [[[600, 840, temperature]] for _ in range(7)]}


async def _start(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 12:45:00+00:00")  # 13:45 local


async def _available(hass, online):
    status = "online" if online else "offline"
    async_fire_mqtt_message(hass, AVAILABILITY, status)
    await hass.async_block_till_done()


@pytest.mark.parametrize("which", [0, 1], ids=["t2-offline", "t3-offline"])
async def test_pair_manual_while_disabled(hass, mqtt_mock, freezer, which):
    """With both sync options enabled, respect a dial change on either offline E1."""
    await _start(hass, freezer)

    async def discovery(ha, suffix=""):
        if (suffix == "2") == bool(which):
            await _discover_with_availability(ha, suffix=suffix)
        else:
            await _original_discovery(ha, suffix=suffix)

    with patch.object(e1, "_discover_e1", discovery):
        entry = await e1._setup_room(
            hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
        )
    key = entry.entry_id
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": _plan(23)}
    )
    await hass.async_block_till_done()
    for topic in TOPICS:
        await e1._report(hass, "external", target=23, topic=topic)
    manual = [item["manual"] for item in entry.runtime_data.schedule_members()]
    assert manual == [23.5, 23.5]
    assert hass.states.is_state(WINDOW, "off")

    await _available(hass, False)
    assert hass.states.is_state(CLIMATES[which], "unavailable")
    assert hass.states.is_state(CLIMATES[1 - which], "heat")
    e1._respond(hass, mqtt_mock, channel=TOPICS[1 - which], target=23)
    await _disable(hass, entry)
    await e1._advance(hass, freezer, 960)
    await _available(hass, True)
    await e1._report(hass, "external", target=24, topic=TOPICS[which])
    before = [hass.states.get(x).attributes["temperature"] for x in CLIMATES]
    assert before[which] == 24 and before[1 - which] == 23.5

    e1._respond(hass, mqtt_mock, target=24, channel=TOPICS[which])
    await hass.config_entries.async_set_disabled_by(key, None)
    await e1._advance(hass, freezer, 65)
    observed = [hass.states.get(x).attributes["temperature"] for x in CLIMATES]
    writes = _heating_writes(mqtt_mock)
    assert hass.states.is_state(WINDOW, "off")
    assert [item["manual"] for item in entry.runtime_data.schedule_members()] == before
    assert all(hass.states.is_state(name, "heat") for name in CLIMATES)
    assert await hass.config_entries.async_unload(key)
    assert observed == before, (before, observed, writes)
    assert not writes
