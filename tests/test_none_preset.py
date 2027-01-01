"""MQTT may advertise heat and a target before it has received the E1 preset."""

import asyncio

import pytest

from tests.test_disable import _heating_writes
from tests.test_fault_resync import _room, _setpoint
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_schedule_pair_gap import _plan, _start
from tests.test_valve_faults import _alarm

_BOTH = pytest.mark.parametrize("index", [0, 1], ids=["t2", "t3"])


@_BOTH
@pytest.mark.parametrize(
    "mode,target", [("heat", 22.5), ("heat", 5), ("heat", 24.5), ("off", 22.5)]
)
async def test_partial_report_and_first_complete_sample_are_not_edits(
    hass, mqtt_mock, freezer, index, mode, target
):
    async with _room(hass, mqtt_mock):
        source, peer = TOPICS[index], TOPICS[1 - index]
        await _report(
            hass, "external", topic=source, mode=mode, preset="none", target=target
        )
        assert hass.states.get(CLIMATES[index]).attributes["preset_mode"] == "none"
        await _advance(hass, freezer, 35)
        await _report(hass, "external", topic=source)
        assert not _heating_writes(mqtt_mock)

        # A fresh Off after the full Manual report still controls this room.
        await _report(hass, "external", topic=source, mode="off")
        await _report(hass, "external", topic=peer, mode="off")
        assert _heating_writes(mqtt_mock) == [(f"{peer}/set/system_mode", "off")]


@_BOTH
async def test_missing_preset_discards_unconfirmed_away_baseline(
    hass, mqtt_mock, freezer, index
):
    async with _room(hass, mqtt_mock):
        climate = hass.states.get(CLIMATES[index])
        attrs = dict(climate.attributes)
        del attrs["preset_mode"]
        hass.states.async_set(climate.entity_id, "heat", {**attrs, "temperature": 26})
        await hass.async_block_till_done()
        await _report(hass, "external", topic=TOPICS[index], preset="away", target=8)
        await _report(hass, "external", topic=TOPICS[index], target=8, away_target=8)
        await _advance(hass, freezer, 35)
        # No restore of 26 on this E1 or its peer. The peer was already manual.
        assert not _heating_writes(mqtt_mock)


@_BOTH
async def test_none_minimum_then_confirmed_manual_then_late_off(
    hass, mqtt_mock, freezer, index
):
    async with _room(hass, mqtt_mock):
        source = TOPICS[index]
        await _report(hass, "external", topic=source, preset="none", target=5)
        await _report(hass, "external", topic=source, target=5)
        await _advance(hass, freezer, 12)
        await _report(hass, "external", topic=source, mode="off", target=5)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 35)
        assert not any(
            t.startswith(TOPICS[1 - index] + "/") for t, _ in _heating_writes(mqtt_mock)
        )


@_BOTH
async def test_unknown_recipient_and_pending_confirmation(hass, mqtt_mock, index):
    """Consume an ACK during discovery, but do not queue more work or replay it."""
    async with _room(hass, mqtt_mock):
        source, peer = TOPICS[index], TOPICS[1 - index]
        await _report(hass, "external", topic=source, target=24)
        assert _heating_writes(mqtt_mock) == _setpoint(1 - index, 24.0)
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=peer, target=24, preset="none")
        await _report(hass, "external", topic=source, target=23)
        await _report(hass, "external", topic=peer, target=22.5)
        assert not _heating_writes(mqtt_mock)
        await _report(hass, "external", topic=peer, target=24)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 24.0)


@pytest.mark.parametrize("missing", [0, 1], ids=["source", "recipient"])
async def test_discovery_cancels_queued_sync(hass, mqtt_mock, missing):
    async with _room(hass, mqtt_mock) as entry:
        room = entry.runtime_data
        async with room.controllers[CLIMATES[1]]._lock:
            src = hass.states.get(CLIMATES[0])
            hass.states.async_set(
                src.entity_id, "heat", {**src.attributes, "temperature": 24}
            )
            await asyncio.sleep(0)
            assert room.sync._pending[CLIMATES[1]]
            state = hass.states.get(CLIMATES[missing])
            hass.states.async_set(
                state.entity_id, "heat", {**state.attributes, "preset_mode": "none"}
            )
            await asyncio.sleep(0)
        await hass.async_block_till_done()
        await _report(hass, "external", topic=TOPICS[missing])
        assert not _heating_writes(mqtt_mock)


@_BOTH
async def test_alarm_repair_waits_for_confirmed_preset(
    hass, mqtt_mock, entity_registry, freezer, index
):
    async with _room(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        hass.states.async_set(alarm, "on")
        await hass.async_block_till_done()
        await _report(hass, "external", topic=TOPICS[index], preset="none", target=5)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 35)
        assert not _heating_writes(mqtt_mock)
        await _report(hass, "external", topic=TOPICS[index], target=5)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)


@_BOTH
async def test_timetable_keeps_manual_value_across_discovery(
    hass, mqtt_mock, freezer, index
):
    await _start(hass, freezer)
    async with _room(hass, mqtt_mock) as entry:
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(23)}
        )
        await hass.async_block_till_done()
        for topic in TOPICS:
            await _report(hass, "external", topic=topic, target=23)
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=TOPICS[index], preset="none", target=5)
        await _advance(hass, freezer, 60)
        await _report(hass, "external", topic=TOPICS[index], target=23)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 14 * 60 + 1)
        assert sorted(_heating_writes(mqtt_mock)) == sorted(
            _setpoint(0, 22.5) + _setpoint(1, 22.5)
        )


@_BOTH
async def test_two_e1s_rediscovered_in_one_interval(hass, mqtt_mock, freezer, index):
    """Replay staggered none reports lasting about 301 s and 55 s."""
    await _start(hass, freezer)
    async with _room(hass, mqtt_mock) as entry:
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(22.5)}
        )
        await hass.async_block_till_done()
        for topic in TOPICS:
            await _report(hass, "external", topic=topic)
        mqtt_mock.async_publish.reset_mock()
        early, late = TOPICS[1 - index], TOPICS[index]
        await _report(hass, "external", topic=late, preset="none")
        await _advance(hass, freezer, 1.714)
        await _report(hass, "external", topic=early, preset="none")
        await _advance(hass, freezer, 54.851)
        await _report(hass, "external", topic=early)
        assert hass.states.get(CLIMATES[index]).attributes["preset_mode"] == "none"
        for _ in range(4):
            await _advance(hass, freezer, 60)
        await _advance(hass, freezer, 4.541)
        await _report(hass, "external", topic=late)
        assert not _heating_writes(mqtt_mock)
        for climate in CLIMATES:
            report = hass.states.get(climate)
            assert report.state == "heat"
            assert report.attributes["temperature"] == 22.5
            assert report.attributes["preset_mode"] == "manual"
        await _report(hass, "external", topic=late, mode="off")
        assert _heating_writes(mqtt_mock) == [(f"{early}/set/system_mode", "off")]
