"""Repair a reset E1 from a healthy peer without replaying power or presets."""

from contextlib import asynccontextmanager
from unittest.mock import patch

import pytest

from tests import test_mqtt as e1
from tests.test_card_bindings import _register
from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _discover_e1, _report, _setup_room
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_schedule_pair_gap import _plan, _start
from tests.test_valve_faults import FAULTS, _alarm, _pair, _reload

_BOTH_WAYS = pytest.mark.parametrize("index", [1, 0], ids=["repair-t3", "repair-t2"])


def _setpoint(index, target):
    return [(f"{TOPICS[index]}/set/occupied_heating_setpoint", str(target))]


@asynccontextmanager
async def _room(hass, mqtt_mock, *, sync=True):
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=22.5, sync_mode=True, sync_temperature=sync
    )
    try:
        yield entry
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def _reset(hass, index, diagnostic, *, mode="heat", field="valve_alarm"):
    normal, fault = FAULTS[field]
    hass.states.async_set(diagnostic, fault)
    await hass.async_block_till_done()
    await _report(hass, "external", topic=TOPICS[index], target=5, mode=mode)
    assert hass.states.get(CLIMATES[index]).attributes["temperature"] == 5
    hass.states.async_set(diagnostic, normal)
    await hass.async_block_till_done()


@_BOTH_WAYS
@pytest.mark.parametrize("mode", ["off", "heat"])
@pytest.mark.parametrize("field", FAULTS)
async def test_repair_only_reset_head(
    hass, mqtt_mock, entity_registry, freezer, index, mode, field
):
    """The healthy head stays at 22.5 °C. Both power states survive the repair."""
    async with _room(hass, mqtt_mock) as entry:
        if mode == "off":
            for topic in TOPICS:
                await _report(hass, "external", mode="off", topic=topic)
        diagnostic = _register(hass, entity_registry, CLIMATES[index], field, "valve")
        hass.states.async_set(diagnostic, FAULTS[field][0])
        await _reload(hass, entry, mqtt_mock)

        await _reset(hass, index, diagnostic, mode=mode, field=field)
        await _advance(hass, freezer, 29)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)
        await _report(hass, "external", topic=TOPICS[index], mode=mode)
        await _advance(hass, freezer, 65)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)
        for climate in CLIMATES:
            state = hass.states.get(climate)
            assert state.state == mode
            assert state.attributes["preset_mode"] == "manual"
            assert state.attributes["temperature"] == 22.5


@_BOTH_WAYS
async def test_newest_healthy_dial_wins(
    hass, mqtt_mock, entity_registry, freezer, index
):
    """Never replay the pre-fault temperature after a live edit on the other E1."""
    async with _room(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        await _reset(hass, index, alarm)
        await _advance(hass, freezer, 25)
        await _report(hass, "external", topic=TOPICS[1 - index], target=24)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 6)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 24.0)
        await _report(hass, "external", topic=TOPICS[index], target=24)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 24.0)
        await _report(hass, "external", topic=TOPICS[index], target=21)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 24.0) + _setpoint(
            1 - index, 21.0
        )


@_BOTH_WAYS
async def test_schedule_repairs_before_sync(
    hass, mqtt_mock, entity_registry, freezer, index
):
    """While heating, an active interval owns the affected E1 and its baseline."""
    await _start(hass, freezer)
    async with _pair(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(22.5)}
        )
        await hass.async_block_till_done()
        for topic in TOPICS:
            await _report(hass, "external", topic=topic)
        mqtt_mock.async_publish.reset_mock()

        await _reset(hass, index, alarm)
        await _report(hass, "external", topic=TOPICS[1 - index], target=24)
        await _advance(hass, freezer, 29)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        await _advance(hass, freezer, 6)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)
        await _report(hass, "external", topic=TOPICS[index])
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)
        assert hass.states.get(CLIMATES[1 - index]).attributes["temperature"] == 24
        assert entry.runtime_data.schedule_members()[index]["manual"] == 23.5


@pytest.mark.parametrize(
    "case",
    [
        "sync-disabled",
        "peer-away",
        "peer-unavailable",
        "peer-restored",
        "peer-out-of-range",
        "peer-replaced",
        "window-open",
        "peer-alarm",
        "peer-minimum",
        "target-away",
        "self-recovered",
    ],
)
async def test_no_unsafe_repair(hass, mqtt_mock, entity_registry, freezer, case):
    """Never guess an unsafe source or overwrite a recovered head or Away target."""
    async with _room(hass, mqtt_mock, sync=case != "sync-disabled") as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, 1)
        await _reset(hass, 1, alarm)
        if case == "peer-away":
            await _report(hass, "external", preset="away", target=5)
        elif case == "peer-unavailable":
            hass.states.async_set(CLIMATES[0], "unavailable")
        elif case == "peer-restored":
            attrs = hass.states.get(CLIMATES[0]).attributes
            hass.states.async_set(CLIMATES[0], "heat", {**attrs, "restored": True})
        elif case == "peer-out-of-range":
            await _report(hass, "external", target=35)
            assert hass.states.get(CLIMATES[0]).attributes["temperature"] == 35
        elif case == "peer-replaced":
            entity_registry.async_update_entity(CLIMATES[0], new_unique_id="foreign")
        elif case == "window-open":
            hass.states.async_set("binary_sensor.window", "on")
        elif case == "peer-alarm":
            peer = _register(hass, entity_registry, CLIMATES[0], "valve_alarm", "peer")
            hass.states.async_set(peer, "on")
        elif case == "peer-minimum":
            await _report(hass, "external", target=5)
        elif case == "target-away":
            await _report(hass, "external", topic=TOPICS[1], preset="away", target=5)
        elif case == "self-recovered":
            await _report(hass, "external", topic=TOPICS[1], target=21)
        await _advance(hass, freezer, 31)
        await _advance(hass, freezer, 65)
        assert not _heating_writes(mqtt_mock)


async def test_repeated_alarm_delays_repair(hass, mqtt_mock, entity_registry, freezer):
    """A second alarm invalidates the first recovery deadline."""
    async with _room(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, 1)
        await _reset(hass, 1, alarm)
        await _advance(hass, freezer, 27)
        hass.states.async_set(alarm, "on")
        await _advance(hass, freezer, 35)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 29)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        assert _heating_writes(mqtt_mock) == _setpoint(1, 22.5)


@pytest.mark.parametrize("third_target", [22.5, 24], ids=["agreement", "disagreement"])
async def test_repair_requires_consensus(
    hass, mqtt_mock, entity_registry, freezer, third_target
):
    """The order of healthy neighbours must never break a tie."""
    async with _room(hass, mqtt_mock) as entry:
        await _discover_e1(hass, "3")
        await _report(hass, "external", topic=TOPICS[0] + "3", target=third_target)
        third = {
            "climate": "climate.radiator3",
            "sensor_select": "select.radiator3",
            "temperature_input": "number.radiator3",
            "unique_id": entity_registry.async_get("climate.radiator3").unique_id,
        }
        extras = [*entry.options["extra_thermostats"], third]
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "extra_thermostats": extras}
        )
        await hass.async_block_till_done()
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, 1)
        await _reset(hass, 1, alarm)
        await _advance(hass, freezer, 31)
        expected = _setpoint(1, 22.5) if third_target == 22.5 else []
        assert _heating_writes(mqtt_mock) == expected


@_BOTH_WAYS
async def test_off_at_minimum_on_install_is_not_a_fault(
    hass, mqtt_mock, freezer, index
):
    """Neither initial configuration nor a reload proves why two Off targets differ."""

    async def initial_report(ha, source, *, topic, target):
        await _report(
            ha,
            source,
            mode="off",
            topic=topic,
            target=5 if topic == TOPICS[index] else target,
        )

    with patch.object(e1, "_report", initial_report):
        async with _room(hass, mqtt_mock) as entry:
            await _advance(hass, freezer, 65)
            assert not _heating_writes(mqtt_mock)
            assert await hass.config_entries.async_reload(entry.entry_id)
            await _advance(hass, freezer, 65)
            assert not _heating_writes(mqtt_mock)
            for i, climate in enumerate(CLIMATES):
                state = hass.states.get(climate)
                assert state.state == "off"
                assert state.attributes["temperature"] == (5 if i == index else 22.5)


@_BOTH_WAYS
async def test_alarm_after_off_minimum(
    hass, mqtt_mock, entity_registry, freezer, index
):
    """The first reset report can arrive with both radiators already Off."""
    async with _room(hass, mqtt_mock) as entry:
        for topic in TOPICS:
            await _report(hass, "external", mode="off", topic=topic)
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        await _report(hass, "external", mode="off", target=5, topic=TOPICS[index])
        await _advance(hass, freezer, 12)
        hass.states.async_set(alarm, "on")
        await _advance(hass, freezer, 19)
        assert not _heating_writes(mqtt_mock)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 30)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)
        assert all(hass.states.is_state(name, "off") for name in CLIMATES)


@_BOTH_WAYS
async def test_new_slot_during_reset(hass, mqtt_mock, entity_registry, freezer, index):
    """The first slot after a reset must not persist 5 °C as the manual choice."""
    await _start(hass, freezer)
    async with _pair(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        await _reset(hass, index, alarm)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(22.5)}
        )
        await hass.async_block_till_done()
        assert _heating_writes(mqtt_mock) == _setpoint(1 - index, 22.5)
        await _report(hass, "external", topic=TOPICS[1 - index])
        mqtt_mock.async_publish.reset_mock()
        await _advance(hass, freezer, 31)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)
        await _report(hass, "external", topic=TOPICS[index])
        assert entry.runtime_data.schedule_members()[index]["manual"] == 23.5
        mqtt_mock.async_publish.reset_mock()
        await _advance(hass, freezer, 901)
        assert sorted(_heating_writes(mqtt_mock)) == sorted(
            _setpoint(0, 23.5) + _setpoint(1, 23.5)
        )


@_BOTH_WAYS
@pytest.mark.parametrize(
    "case", ["peer-native", "head-native", "peer-auto", "head-auto"]
)
async def test_program_owns_target(
    hass, mqtt_mock, entity_registry, freezer, index, case
):
    """Do not interfere with an E1's own heating program."""
    async with _room(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        await _reset(hass, index, alarm)
        which = 1 - index if case.startswith("peer") else index
        await _report(
            hass,
            "external",
            topic=TOPICS[which],
            target=5 if which == index else 22.5,
            preset="auto" if case.endswith("auto") else "manual",
            schedule=case.endswith("native"),
        )
        await _advance(hass, freezer, 31)
        assert not _heating_writes(mqtt_mock)


@_BOTH_WAYS
@pytest.mark.parametrize("alarm_first", [False, True])
async def test_alarm_and_minimum_same_tick(
    hass, mqtt_mock, entity_registry, freezer, index, alarm_first
):
    """Both HA states can change before either event listener gets control."""
    async with _room(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        head = hass.states.get(CLIMATES[index])
        if alarm_first:
            hass.states.async_set(alarm, "on")
        hass.states.async_set(
            head.entity_id, "heat", {**head.attributes, "temperature": 5.0}
        )
        if not alarm_first:
            hass.states.async_set(alarm, "on")
        await _advance(hass, freezer, 32)
        assert not _heating_writes(mqtt_mock)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 31)
        assert _heating_writes(mqtt_mock) == _setpoint(index, 22.5)
