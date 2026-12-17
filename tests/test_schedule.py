"""Weekly controller tests using the real HA MQTT platform and local time."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from homeassistant.util import dt as dt_util

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.schedule import (
    current_interval,
    empty_schedule,
    native_state,
    next_boundary,
    validate_schedule,
)
from tests.test_mqtt import (
    SET,
    TOPIC,
    _advance,
    _commands,
    _report,
    _setup_e1,
    _setup_room,
)

FIRST = "climate.radiator"
SECOND = "climate.radiator2"


def wed(*rows):
    return {"enabled": True, "week": [[], [], list(rows), [], [], [], []]}


PLAN = wed([600, 840, 21], [1080, 1200, 23])


def setpoints(mqtt):
    return [
        (topic, target)
        for topic, target, *_ in _commands(mqtt)
        if topic.endswith("/occupied_heating_setpoint")
    ]


def expected(target, suffix=""):
    return f"{TOPIC}{suffix}/set/occupied_heating_setpoint", str(float(target))


@pytest.mark.parametrize(
    "plan",
    [
        {"enabled": True, "week": [[]] * 7},
        {"enabled": False, "week": [[]] * 6},
        {"enabled": 1, "week": [[]] * 7},
        {"enabled": False, "week": [[]] * 7, "manual": 25},
        wed([600, 601, 20]),
        wed([600, 600, 22]),
        wed([840, 600, 24]),
        wed([-15, 0, 20]),
        wed([0, 1455, 22]),
        wed([0, 15, 4.5]),
        wed([0, 15, 31]),
        wed([0, 15, 21.2]),
        wed([0, 15, float("nan")]),
        wed([0, 15, True]),
        wed([False, 15, 21]),
        wed([0, 60, 21], [45, 90, 23]),
        wed([30, 60, 21], [0, 30, 22]),
        wed("bad"),
    ],
)
def test_bad_plan(plan):
    with pytest.raises(ValueError):
        validate_schedule(plan)


def test_days_midnight_and_dst():
    plan = validate_schedule(wed([0, 15, 5], [15, 1440, 30]))
    assert validate_schedule(empty_schedule()) == empty_schedule()
    tz = dt_util.get_time_zone("Europe/Warsaw")
    with patch.object(dt_util, "as_local", side_effect=lambda d: d.astimezone(tz)):
        assert current_interval(plan, datetime(2026, 1, 6, 23, 0, tzinfo=UTC))[1] == 5
        assert current_interval(plan, datetime(2026, 1, 6, 23, 15, tzinfo=UTC))[1] == 30
        assert not current_interval(plan, datetime(2026, 1, 7, 23, 0, tzinfo=UTC))
        spring = datetime(2026, 3, 29, 0, 59, 59, tzinfo=UTC)
        spring_plan = empty_schedule()
        spring_plan["enabled"] = True
        spring_plan["week"][6] = [[120, 180, 21], [180, 240, 23]]
        assert current_interval(spring_plan, next_boundary(spring))[1] == 23
        autumn = datetime(2026, 10, 25, 0, 59, 59, tzinfo=UTC)
        assert current_interval(spring_plan, next_boundary(autumn))[1] == 21


@pytest.fixture
async def wednesday(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 08:59:51+00:00")
    assert dt_util.now().hour == 9
    return freezer


async def test_two_periods_manual_gap_and_restart(hass, mqtt_mock, wednesday):
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=PLAN)
    await _report(hass, "external")
    assert not setpoints(mqtt_mock)
    await _advance(hass, wednesday, 9)
    assert setpoints(mqtt_mock) == [expected(21)]
    await _report(hass, "external", target=21)
    assert entry.runtime_data.schedule_members()[0]["manual"] == 22.5
    mqtt_mock.async_publish.reset_mock()
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert not setpoints(mqtt_mock)
    await _advance(hass, wednesday, 4 * 3600)
    assert setpoints(mqtt_mock) == [expected(22.5)]
    await _report(hass, "external", target=22.5)
    assert not entry.runtime_data.controllers[FIRST].schedule.active
    await _report(hass, "external", target=20)
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, wednesday, 4 * 3600)
    await _report(hass, "external", target=23)
    await _advance(hass, wednesday, 2 * 3600)
    assert setpoints(mqtt_mock) == [expected(23), expected(20)]
    await _report(hass, "external", target=20)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_dial_overrides_until_next_interval(hass, mqtt_mock, wednesday):
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=PLAN)
    await _advance(hass, wednesday, 9)
    await _report(hass, "external", target=21)
    await _report(hass, "external", target=24)
    assert entry.runtime_data.schedule_members()[0]["manual"] == 24
    mqtt_mock.async_publish.reset_mock()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await _advance(hass, wednesday, 3600)
    await _advance(hass, wednesday, 3 * 3600)
    assert not setpoints(mqtt_mock)
    await _advance(hass, wednesday, 4 * 3600)
    assert setpoints(mqtt_mock) == [expected(23)]
    await _report(hass, "external", target=23)
    await _advance(hass, wednesday, 2 * 3600)
    assert setpoints(mqtt_mock)[-1] == expected(24)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_adjacent_slots_and_disabling_restores(hass, mqtt_mock, wednesday):
    entry = await _setup_e1(
        hass, mqtt_mock, "away", schedule=wed([600, 615, 21], [615, 630, 23])
    )
    await _advance(hass, wednesday, 9)
    await _report(hass, "external", target=21)
    await _advance(hass, wednesday, 900)
    assert setpoints(mqtt_mock) == [expected(21), expected(23)]
    await _report(hass, "external", target=23)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": empty_schedule()}
    )
    await hass.async_block_till_done()
    assert setpoints(mqtt_mock)[-1] == expected(22.5)
    await _report(hass, "external", target=22.5)
    assert not entry.runtime_data.controllers[FIRST].schedule.active
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("airing", ["away", "off"])
@pytest.mark.parametrize("opened_at,restored", [(9, 21), (13, 22.5), (17, 23)])
async def test_airing_across_boundaries(
    hass, mqtt_mock, wednesday, airing, opened_at, restored
):
    if opened_at == 9:
        wednesday.move_to("2026-01-07 08:45:00+00:00")
    entry = await _setup_e1(hass, mqtt_mock, airing, schedule=PLAN)
    await _report(hass, "external")
    if opened_at == 13:
        await _advance(hass, wednesday, 9)
        await _report(hass, "external", target=21)
    if opened_at != 9:
        wednesday.move_to(f"2026-01-07 {opened_at - 1}:45:00+00:00")
    hass.states.async_set("binary_sensor.window", "on")
    await _advance(hass, wednesday, 181)
    await _report(
        hass,
        "external",
        mode="off" if airing == "off" else "heat",
        preset="away" if airing == "away" else "manual",
        target=5,
    )
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set("binary_sensor.window", "off")
    await _advance(hass, wednesday, 1199)
    assert not setpoints(mqtt_mock)
    await _advance(hass, wednesday, 1)
    assert setpoints(mqtt_mock) == [expected(restored)]
    await _report(hass, "external", target=restored)
    assert entry.runtime_data.controllers[FIRST].windows.saved is None
    assert entry.runtime_data.schedule_members()[0]["manual"] == 22.5
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "mode,preset", [("off", "manual"), ("heat", "auto"), ("heat", "away")]
)
async def test_never_start_or_change_mode(hass, mqtt_mock, wednesday, mode, preset):
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=PLAN)
    await _report(hass, "external", mode=mode, preset=preset, target=5)
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, wednesday, 9)
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("paused_preset", ["auto", "away"])
async def test_preset_pauses_until_manual_in_same_interval(
    hass, mqtt_mock, wednesday, entity_registry, paused_preset
):
    """A confirmed preset change pauses this valve without changing either schedule."""
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=PLAN)
    switch = entity_registry.async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_schedule"
    )
    await _advance(hass, wednesday, 9)
    await _report(hass, "external", target=21)
    assert hass.states.get(switch).attributes["members"][FIRST]["phase"] == "active"
    mqtt_mock.async_publish.reset_mock()

    for preset, phase in ((paused_preset, "paused"), ("manual", "active")):
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {"preset_mode": preset},
            target={"entity_id": FIRST},
            blocking=True,
        )
        await _report(hass, "external", preset=preset, target=19.5)
        assert hass.states.is_state(switch, "on")
        assert hass.states.get(switch).attributes["members"][FIRST]["phase"] == phase
        assert native_state(hass, FIRST) is False
        assert entry.options["schedule"] == PLAN
        assert setpoints(mqtt_mock) == (
            [] if preset == paused_preset else [expected(21)]
        )
    assert _commands(mqtt_mock) == [
        (f"{SET}/preset", paused_preset, 0, False),
        (f"{SET}/preset", "manual", 0, False),
        (*expected(21), 0, False),
    ]
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("airing", [False, True], ids=["direct", "window"])
async def test_away_temperature_before_preset_is_not_a_dial_override(
    hass, mqtt_mock, wednesday, airing
):
    """A split Away report during a slot must not replace the manual baseline."""
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=PLAN)
    await _report(hass, "external", target=22.5)
    await _advance(hass, wednesday, 9)
    await _report(hass, "external", target=21)
    mqtt_mock.async_publish.reset_mock()

    # The valve reports its frost target a second before it reports Away.
    await _report(hass, "external", target=5)
    await _advance(hass, wednesday, 1)
    await _report(hass, "external", preset="away", target=5)
    await _advance(hass, wednesday, 6)
    assert not setpoints(mqtt_mock)
    assert entry.runtime_data.schedule_members()[0]["manual"] == 22.5

    await _report(hass, "external", preset="manual", target=5)
    await _advance(hass, wednesday, 5)
    assert setpoints(mqtt_mock) == [expected(21)]
    await _report(hass, "external", target=21)
    assert entry.runtime_data.schedule_members()[0]["manual"] == 22.5
    mqtt_mock.async_publish.reset_mock()

    if airing:
        # The window closes at 13:48. Restoration at 14:08 falls outside the slot.
        wednesday.move_to("2026-01-07 12:45:00+00:00")
        hass.states.async_set("binary_sensor.window", "on")
        await _advance(hass, wednesday, 180)
        assert (f"{SET}/preset", "away", 0, False) in _commands(mqtt_mock)
        await _report(hass, "external", preset="away", target=5)
        hass.states.async_set("binary_sensor.window", "off")
        await _advance(hass, wednesday, 20 * 60 - 1)
        assert not setpoints(mqtt_mock)
        await _advance(hass, wednesday, 1)
    else:
        await _advance(hass, wednesday, 4 * 3600 - 12)
    assert setpoints(mqtt_mock) == [expected(22.5)]
    await _report(hass, "external", target=22.5)
    assert not entry.runtime_data.controllers[FIRST].schedule.active
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_slot_starts_while_both_valves_away(hass, mqtt_mock, wednesday):
    """A stale 5 °C on both Manual reports is not the temperature to restore."""
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    topics = (TOPIC, TOPIC + "2")
    for topic in topics:
        await _report(hass, "external", topic=topic, target=23.5)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": PLAN}
    )
    await hass.async_block_till_done()
    mqtt_mock.async_publish.reset_mock()

    for topic in topics:
        await _report(hass, "external", topic=topic, preset="away", target=5)
    await _advance(hass, wednesday, 9)
    assert not setpoints(mqtt_mock)
    for topic in reversed(topics):
        await _report(hass, "external", topic=topic, preset="manual", target=5)
    await _advance(hass, wednesday, 5)
    assert sorted(setpoints(mqtt_mock)) == sorted([expected(21), expected(21, "2")])
    for topic in topics:
        await _report(hass, "external", topic=topic, target=21)
    assert [m["manual"] for m in entry.runtime_data.schedule_members()] == [23.5, 23.5]

    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, wednesday, 4 * 3600 - 5)
    for topic in topics:
        await _report(hass, "external", topic=topic, target=23.5)
    assert sorted(setpoints(mqtt_mock)) == sorted([expected(23.5), expected(23.5, "2")])
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_native_switch_confirm_and_conflict(
    hass, mqtt_mock, wednesday, entity_registry
):
    entry = await _setup_e1(hass, mqtt_mock, "away")
    await _report(hass, "external", schedule=True)
    room = entry.runtime_data
    assert native_state(hass, FIRST) is True
    assert room.can_enable_schedule()
    mqtt_mock.async_publish.reset_mock()
    request = asyncio.create_task(room.async_disable_native())
    for _ in range(50):
        await asyncio.sleep(0)
        if _commands(mqtt_mock):
            break
    assert _commands(mqtt_mock) == [(f"{SET}/schedule", "false", 0, False)]
    assert not request.done()
    await _report(hass, "external", schedule=False)
    assert await request
    assert native_state(hass, FIRST) is False
    await _report(hass, "external", schedule=True)
    with patch("custom_components.aqara_e1.schedule._CONFIRM_SECONDS", 0):
        assert not await room.async_disable_native()
    hass.states.async_set("switch.radiator", "unavailable")
    assert not room.can_enable_schedule()
    assert not await room.async_disable_native()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_native_schedule_reenabled(hass, mqtt_mock, wednesday):
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=PLAN)
    await _report(hass, "external", schedule=True)
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, wednesday, 9)
    assert not _commands(mqtt_mock)
    await _report(hass, "external", schedule=False)
    assert setpoints(mqtt_mock) == [expected(21)]
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("turn_dial", [True, False])
async def test_room_sync_and_different_baselines(hass, mqtt_mock, wednesday, turn_dial):
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True)
    await _report(hass, "external", target=19.5, topic=TOPIC + "2")
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": PLAN}
    )
    await hass.async_block_till_done()
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, wednesday, 9)
    assert sorted(setpoints(mqtt_mock)) == sorted([expected(21), expected(21, "2")])
    for topic in (TOPIC, TOPIC + "2"):
        await _report(hass, "external", target=21, topic=topic)
    assert len(setpoints(mqtt_mock)) == 2
    if turn_dial:
        await _report(hass, "external", target=25)
        assert setpoints(mqtt_mock)[2:] == [expected(25, "2")]
        await _report(hass, "external", target=25, topic=TOPIC + "2")
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, wednesday, 4 * 3600)
    if turn_dial:
        assert not setpoints(mqtt_mock)
        assert [m["manual"] for m in entry.runtime_data.schedule_members()] == [25, 25]
    else:
        await _report(hass, "external", target=22.5)
        await _report(hass, "external", target=19.5, topic=TOPIC + "2")
        assert sorted(setpoints(mqtt_mock)) == sorted(
            [expected(22.5), expected(19.5, "2")]
        )
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("source", [0, 1], ids=["A-to-B", "B-to-A"])
async def test_manual_report_with_schedule_setpoint_syncs_only_preset(
    hass, mqtt_mock, wednesday, source
):
    """Returning to Manual can also confirm the last scheduled temperature."""
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    topics = (TOPIC, TOPIC + "2")
    origin, peer = topics[source], topics[1 - source]
    await _report(hass, "external", topic=topics[1], target=19.5)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": PLAN}
    )
    await hass.async_block_till_done()
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, wednesday, 9)
    assert sorted(setpoints(mqtt_mock)) == sorted([expected(21), expected(21, "2")])
    mqtt_mock.async_publish.reset_mock()
    # Away interrupts the interval before the two setpoint reports arrive.
    for topic in (origin, peer):
        await _report(hass, "external", topic=topic, preset="away", target=8)
    assert _commands(mqtt_mock) == [(f"{peer}/set/preset", "away", 0, False)]
    mqtt_mock.async_publish.reset_mock()
    for topic in (origin, peer):
        await _report(hass, "external", topic=topic, preset="manual", target=21)
        assert _commands(mqtt_mock) == [(f"{peer}/set/preset", "manual", 0, False)]
    assert await hass.config_entries.async_unload(entry.entry_id)
