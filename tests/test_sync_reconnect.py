"""A delayed state report on reconnection must not change another E1."""

from unittest.mock import patch

import pytest

from tests import test_mqtt as e1
from tests.test_disable import _heating_writes
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_schedule_pair_gap import _available, _plan, _start
from tests.test_window_disable_availability import (
    _discover_with_availability,
    _original_discovery,
)


async def _rejoin(hass, mqtt_mock, freezer, which, active=False):
    """Only one E1 drops off. Availability then reveals its cached state."""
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
    if active:
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(23)}
        )
        await hass.async_block_till_done()
        for topic in TOPICS:
            await e1._report(hass, "external", target=23, topic=topic)
    await _available(hass, False)
    assert hass.states.is_state(CLIMATES[which], "unavailable")
    await e1._advance(hass, freezer, 60)
    mqtt_mock.async_publish.reset_mock()
    await _available(hass, True)
    await e1._advance(hass, freezer, 1)
    return entry


@pytest.mark.parametrize("which", [0, 1], ids=["t2", "t3"])
@pytest.mark.parametrize(
    "mode,preset,target",
    [
        ("off", "manual", 23),
        ("heat", "away", 5),
        ("heat", "auto", 19),
        ("heat", "manual", 24),
    ],
)
@pytest.mark.parametrize("active", [True, False], ids=["scheduled", "manual"])
async def test_reconnect(hass, mqtt_mock, freezer, which, mode, preset, target, active):
    entry = await _rejoin(hass, mqtt_mock, freezer, which, active)
    if preset == "away":
        # A split Away report must not leak the frost setpoint either.
        await e1._report(hass, "external", topic=TOPICS[which], target=5)
    await e1._report(
        hass, "external", topic=TOPICS[which], mode=mode, preset=preset, target=target
    )
    await e1._advance(hass, freezer, 7)
    assert not _heating_writes(mqtt_mock)
    assert hass.states.is_state(CLIMATES[1 - which], "heat")
    # Once settled, an ordinary change on the same E1 must still propagate.
    if mode == "off":
        await e1._report(hass, "external", topic=TOPICS[which], target=target)
    await e1._report(
        hass, "external", topic=TOPICS[which], mode="off", preset=preset, target=target
    )
    assert (f"{TOPICS[1 - which]}/set/system_mode", "off") in _heating_writes(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("which", [0, 1], ids=["t2", "t3"])
async def test_live_peer_during_reconnect(hass, mqtt_mock, freezer, which):
    """Keep the other E1 responsive, including split Away confirmations."""
    entry = await _rejoin(hass, mqtt_mock, freezer, which)
    live, back = TOPICS[1 - which], TOPICS[which]
    await e1._report(hass, "external", topic=live, target=24)
    await e1._report(hass, "external", topic=back, target=24)
    assert _heating_writes(mqtt_mock) == [
        (f"{back}/set/occupied_heating_setpoint", "24.0")
    ]
    mqtt_mock.async_publish.reset_mock()
    await e1._report(hass, "external", topic=live, preset="away", target=5)
    await e1._report(hass, "external", topic=back, target=5)
    await e1._report(hass, "external", topic=back, preset="away", target=5)
    assert _heating_writes(mqtt_mock) == [(f"{back}/set/preset", "away")]
    await e1._advance(hass, freezer, 6)
    mqtt_mock.async_publish.reset_mock()
    await e1._report(hass, "external", topic=live, target=24)
    await e1._report(hass, "external", topic=back, target=5)
    await e1._advance(hass, freezer, 6)
    assert (f"{back}/set/occupied_heating_setpoint", "24.0") in _heating_writes(
        mqtt_mock
    )
    assert not any(t.startswith(live + "/") for t, v in _heating_writes(mqtt_mock))
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("which", [0, 1], ids=["t2", "t3"])
@pytest.mark.parametrize(
    "mode,preset,target", [("off", "manual", 23.5), ("heat", "manual", 19)]
)
async def test_broker_reconnect_with_cached_climates(
    hass, mqtt_mock, freezer, which, mode, preset, target
):
    """The broker may reconnect without an unavailable event per climate."""
    entry = await e1._setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
    )
    room = entry.runtime_data
    room._connection(False)
    await e1._advance(hass, freezer, 60)
    assert all(hass.states.is_state(name, "heat") for name in CLIMATES)
    room._connection(True)
    await e1._advance(hass, freezer, 1)
    mqtt_mock.async_publish.reset_mock()
    await e1._report(
        hass, "external", topic=TOPICS[which], mode=mode, preset=preset, target=target
    )
    await e1._advance(hass, freezer, 5)
    assert not _heating_writes(mqtt_mock)
    assert hass.states.is_state(CLIMATES[1 - which], "heat")
    await e1._report(hass, "external", topic=TOPICS[which], target=24)
    assert (f"{TOPICS[1 - which]}/set/occupied_heating_setpoint", "24.0") in (
        _heating_writes(mqtt_mock)
    )
    assert await hass.config_entries.async_unload(entry.entry_id)
