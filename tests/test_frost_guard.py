"""Replay a minimum setpoint arriving before an E1 reset or valve alarm."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_schedule_pair_gap import _plan, _start
from tests.test_valve_faults import _alarm, _pair

pytestmark = pytest.mark.parametrize("index", [0, 1], ids=["t2-to-t3", "t3-to-t2"])


@pytest.mark.parametrize(("delay", "away"), [(12, 8), (29, 5)])
async def test_late_alarm_preserves_schedule(
    hass, mqtt_mock, entity_registry, freezer, index, delay, away
):
    """Keep the other valve at 22.5 and both manual baselines intact."""
    await _start(hass, freezer)
    async with _pair(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(22.5)}
        )
        await hass.async_block_till_done()
        for topic in TOPICS:
            await _report(hass, "external", topic=topic, target=22.5, away_target=away)

        def baselines():
            return [m["manual"] for m in entry.runtime_data.schedule_members()]

        assert baselines() == [23.5, 23.5]
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=TOPICS[index], target=5, away_target=away)
        await _advance(hass, freezer, delay)
        assert not _heating_writes(mqtt_mock)
        assert baselines() == [23.5, 23.5]
        hass.states.async_set(alarm, "on")
        await _advance(hass, freezer, 35 - delay)
        assert not _heating_writes(mqtt_mock)
        assert baselines() == [23.5, 23.5]
        assert not entry.runtime_data.sync.waiting(CLIMATES[index])


@pytest.mark.parametrize("delay", [12, 29])
async def test_late_off_after_minimum(hass, mqtt_mock, freezer, index, delay):
    """A split reset without any diagnostics must propagate neither 5 nor Off."""
    async with _pair(hass, mqtt_mock):
        source = TOPICS[index]
        await _report(hass, "external", topic=source, target=5)
        await _advance(hass, freezer, delay)
        assert not _heating_writes(mqtt_mock)
        await _report(hass, "external", topic=source, target=5, mode="off")
        await _advance(hass, freezer, 35 - delay)
        assert not _heating_writes(mqtt_mock)


async def test_minimum_in_first_heat_report(hass, mqtt_mock, freezer, index):
    """Off at 22.5 °C → Heat at 5 °C in a single packet still needs a hold."""
    async with _pair(hass, mqtt_mock):
        source, peer = TOPICS[index], TOPICS[1 - index]
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, mode="off", target=22.5)
        await _advance(hass, freezer, 31)
        for climate in CLIMATES:
            assert hass.states.is_state(climate, "off")
            assert hass.states.get(climate).attributes["temperature"] == 22.5
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=source, mode="heat", target=5)
        assert not _setpoints(mqtt_mock)
        await _advance(hass, freezer, 29)
        assert not _setpoints(mqtt_mock)


async def test_deliberate_minimum_then_off(hass, mqtt_mock, freezer, index):
    """Unchanged reports do not postpone a real edit or block a later Off."""
    async with _pair(hass, mqtt_mock):
        source, peer = TOPICS[index], TOPICS[1 - index]
        await _report(hass, "external", topic=source, target=23.5, away_target=8)
        await _report(hass, "external", topic=source, target=5, away_target=8)
        await _advance(hass, freezer, 12)
        await _report(hass, "external", topic=source, target=5, away_target=8)
        await _advance(hass, freezer, 17)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 1)
        expected = [(f"{peer}/set/occupied_heating_setpoint", "5.0")]
        assert _heating_writes(mqtt_mock) == expected
        await _report(hass, "external", topic=peer, target=5)
        await _advance(hass, freezer, 31)
        assert _heating_writes(mqtt_mock) == expected
        await _report(
            hass, "external", topic=source, target=5, mode="off", away_target=8
        )
        assert _heating_writes(mqtt_mock) == [
            *expected,
            (f"{peer}/set/system_mode", "off"),
        ]


@pytest.mark.parametrize("event", ["same-dial", "peer-dial", "away"])
async def test_newer_intent_cancels_minimum(hass, mqtt_mock, freezer, index, event):
    """A later dial edit on either E1 or an Away report resolves the ambiguity."""
    async with _pair(hass, mqtt_mock):
        source, peer = TOPICS[index], TOPICS[1 - index]
        await _report(hass, "external", topic=source, target=5)
        await _advance(hass, freezer, 12)
        assert not _heating_writes(mqtt_mock)
        if event == "away":
            await _report(hass, "external", topic=source, preset="away", target=5)
            expected = [(f"{peer}/set/preset", "away")]
        else:
            target = 5.5  # A single step above the minimum is an ordinary edit.
            if event == "peer-dial":
                source, peer = peer, source
                target = 24.0
            await _report(hass, "external", topic=source, target=target)
            expected = [(f"{peer}/set/occupied_heating_setpoint", str(target))]
        assert _heating_writes(mqtt_mock) == expected
        await _advance(hass, freezer, 21)
        assert _heating_writes(mqtt_mock) == expected


async def test_minimum_in_heat_ack_is_not_an_edit(hass, mqtt_mock, freezer, index):
    """Do not replay a frost response bundled with a mirrored Heat confirmation."""
    async with _pair(hass, mqtt_mock):
        source, peer = TOPICS[index], TOPICS[1 - index]
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, mode="off", target=22.5)
        await _advance(hass, freezer, 31)
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=source)
        assert _heating_writes(mqtt_mock) == [(f"{peer}/set/system_mode", "heat")]
        await _report(hass, "external", topic=peer, target=5)
        await _advance(hass, freezer, 31)
        assert not _setpoints(mqtt_mock)


@pytest.mark.parametrize("reload_away", [False, True])
async def test_unexpected_minimum_leaving_away(
    hass, mqtt_mock, freezer, index, reload_away
):
    """An 8 °C Away preset can return to an unexpected 5 °C on exit."""
    async with _pair(hass, mqtt_mock) as entry:
        source = TOPICS[index]
        await _report(
            hass, "external", topic=source, preset="away", target=8, away_target=8
        )
        if reload_away:
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=source, target=5, away_target=8)
        assert not _setpoints(mqtt_mock)
        await _advance(hass, freezer, 6)
        assert _setpoints(mqtt_mock) == ([] if reload_away else [(source, 23.5)])
