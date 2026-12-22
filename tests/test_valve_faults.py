"""Only trustworthy E1 reports may participate in paired heating changes."""

import asyncio
from contextlib import asynccontextmanager

import pytest

from tests.test_card_bindings import _register
from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _discover_e1, _report, _setup_room
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_schedule_pair_gap import _plan, _start
from tests.test_switch import _members
from tests.test_sync_reconnect import _rejoin

FAULTS = {
    "setup": ("off", "on"),
    "calibrated": ("on", "off"),
    "valve_alarm": ("off", "on"),
}


@asynccontextmanager
async def _pair(hass, mqtt_mock):
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
    )
    try:
        yield entry
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


async def _reload(hass, entry, mqtt_mock):
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    mqtt_mock.async_publish.reset_mock()


@pytest.mark.parametrize("index", [0, 1], ids=["t2", "t3"])
@pytest.mark.parametrize("field", FAULTS)
async def test_isolate_fault_and_clear(
    hass, mqtt_mock, entity_registry, freezer, index, field
):
    """Both directions stay isolated until the cleared E1 settles. Never replay."""
    async with _pair(hass, mqtt_mock) as entry:
        diagnostic = _register(hass, entity_registry, CLIMATES[index], field, "custom")
        normal, fault = FAULTS[field]
        hass.states.async_set(diagnostic, normal)
        await _reload(hass, entry, mqtt_mock)
        source, peer = TOPICS[index], TOPICS[1 - index]
        hass.states.async_set(diagnostic, fault)
        await _advance(hass, freezer, 35)
        await _report(hass, "external", topic=source, mode="off", target=23.5)
        await _report(hass, "external", topic=source, preset="auto", target=19)
        await _report(hass, "external", topic=source, target=18)
        await _report(hass, "external", topic=peer, target=24)
        assert not _heating_writes(mqtt_mock)
        hass.states.async_set(diagnostic, normal)
        await _advance(hass, freezer, 29)
        await _report(hass, "external", topic=source, target=22)
        await _advance(hass, freezer, 2)
        assert not _heating_writes(mqtt_mock)
        await _report(hass, "external", topic=source, mode="off", target=22)
        assert _heating_writes(mqtt_mock) == [(f"{peer}/set/system_mode", "off")]


@pytest.mark.parametrize("field", FAULTS)
async def test_fault_present_during_load(
    hass, mqtt_mock, entity_registry, freezer, field
):
    """A retained fault counts even when no diagnostic changes after startup."""
    async with _pair(hass, mqtt_mock) as entry:
        name = _register(hass, entity_registry, CLIMATES[0], field, "retained")
        hass.states.async_set(name, FAULTS[field][1])
        await _reload(hass, entry, mqtt_mock)
        await _advance(hass, freezer, 40)
        await _report(hass, "external", topic=TOPICS[0], target=19)
        assert not _heating_writes(mqtt_mock)


@pytest.mark.parametrize("field", FAULTS)
async def test_stale_target_preserves_schedule_baseline(
    hass, mqtt_mock, entity_registry, freezer, field
):
    """An old heating target during a fault cannot become a manual override."""
    await _start(hass, freezer)
    async with _pair(hass, mqtt_mock) as entry:
        name = _register(hass, entity_registry, CLIMATES[1], field, "unrelated_name")
        normal, fault = FAULTS[field]
        hass.states.async_set(name, normal)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(22.5)}
        )
        await hass.async_block_till_done()
        for topic in TOPICS:
            await _report(hass, "external", target=22.5, topic=topic)

        def baselines():
            return [m["manual"] for m in entry.runtime_data.schedule_members()]

        assert baselines() == [23.5, 23.5]
        mqtt_mock.async_publish.reset_mock()
        hass.states.async_set(name, fault)
        await hass.async_block_till_done()
        await _report(hass, "external", topic=TOPICS[1], target=18.5)
        assert baselines() == [23.5, 23.5]
        assert not _heating_writes(mqtt_mock)


@pytest.mark.parametrize("index", [0, 1], ids=["t2", "t3"])
@pytest.mark.parametrize("gap", [False, True], ids=["continuous", "via-unknown"])
async def test_power_cycle_without_availability(
    hass, mqtt_mock, entity_registry, freezer, index, gap
):
    """A real outage increments the counter even with cached HA climate states."""
    async with _pair(hass, mqtt_mock) as entry:
        climate = entity_registry.async_get(CLIMATES[index])
        counter = entity_registry.async_get_or_create(
            "sensor",
            "mqtt",
            climate.unique_id.replace("_climate_", "_power_outage_count_"),
            config_entry=hass.config_entries.async_get_entry(climate.config_entry_id),
            device_id=climate.device_id,
            suggested_object_id="mains_events",
        ).entity_id
        hass.states.async_set(counter, "894")
        await _reload(hass, entry, mqtt_mock)
        source, peer = TOPICS[index], TOPICS[1 - index]
        hass.states.async_set(counter, "894", {"friendly_name": "Power failures"})
        await hass.async_block_till_done()
        await _report(hass, "external", topic=source, target=24)
        assert _heating_writes(mqtt_mock) == [
            (f"{peer}/set/occupied_heating_setpoint", "24.0")
        ]
        await _report(hass, "external", topic=peer, target=24)
        mqtt_mock.async_publish.reset_mock()
        if gap:
            hass.states.async_set(counter, "unknown")
            await hass.async_block_till_done()
        hass.states.async_set(counter, "895")
        await hass.async_block_till_done()
        await _report(hass, "external", topic=source, mode="off", target=24)
        await _advance(hass, freezer, 29)
        await _report(hass, "external", topic=source, target=17)
        await _advance(hass, freezer, 2)
        assert not _heating_writes(mqtt_mock)
        await _report(hass, "external", topic=source, target=21)
        assert _heating_writes(mqtt_mock) == [
            (f"{peer}/set/occupied_heating_setpoint", "21.0")
        ]


@pytest.mark.parametrize("case", ["missing", "wrong-device", "disabled", "reused"])
async def test_unrelated_diagnostic_never_blocks_genuine_commands(
    hass, mqtt_mock, entity_registry, case
):
    """Entity names alone do not prove a diagnostic belongs to the E1."""
    async with _pair(hass, mqtt_mock) as entry:
        name = "binary_sensor.radiator_valve_alarm"
        if case != "missing":
            name = _register(
                hass,
                entity_registry,
                CLIMATES[0],
                "valve_alarm",
                "radiator_valve_alarm",
                owner=CLIMATES[1] if case == "wrong-device" else None,
                disabled=case == "disabled",
            )
        await _reload(hass, entry, mqtt_mock)
        if case == "reused":
            entity_registry.async_update_entity(name, new_unique_id="foreign")
        hass.states.async_set(name, "on")
        await hass.async_block_till_done()
        await _report(hass, "external", topic=TOPICS[0], mode="off", target=23.5)
        assert _heating_writes(mqtt_mock) == [(f"{TOPICS[1]}/set/system_mode", "off")]


async def test_diagnostic_renamed_during_use(hass, mqtt_mock, entity_registry):
    """A registry rename does not turn a genuine alarm into a blind spot."""
    async with _pair(hass, mqtt_mock) as entry:
        old = _register(
            hass, entity_registry, CLIMATES[1], "valve_alarm", "before_rename"
        )
        hass.states.async_set(old, "off")
        await _reload(hass, entry, mqtt_mock)
        new = "binary_sensor.after_rename"
        entity_registry.async_update_entity(old, new_entity_id=new)
        hass.states.async_remove(old)
        await hass.async_block_till_done()
        hass.states.async_set(new, "on")
        await hass.async_block_till_done()
        await _report(hass, "external", topic=TOPICS[1], mode="off", target=23.5)
        assert not _heating_writes(mqtt_mock)


async def _alarm(hass, entity_registry, entry, mqtt_mock, index=0):
    name = _register(hass, entity_registry, CLIMATES[index], "valve_alarm", "fault")
    hass.states.async_set(name, "off")
    await _reload(hass, entry, mqtt_mock)
    return name


@pytest.mark.parametrize("index", [0, 1], ids=["source", "destination"])
async def test_fault_discards_queued_command(
    hass, mqtt_mock, entity_registry, freezer, index
):
    """The fault arrives after queuing, before the destination can publish."""
    async with _pair(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
        room = entry.runtime_data
        async with room.controllers[CLIMATES[1]]._lock:
            source = hass.states.get(CLIMATES[0])
            hass.states.async_set(
                source.entity_id, source.state, {**source.attributes, "temperature": 26}
            )
            await asyncio.sleep(0)
            assert room.sync._pending[CLIMATES[1]]
            hass.states.async_set(alarm, "on")
            await asyncio.sleep(0)
        await hass.async_block_till_done()
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 31)
        assert not _heating_writes(mqtt_mock)
        await _report(hass, "external", topic=TOPICS[0], target=21)
        assert _heating_writes(mqtt_mock) == [
            (f"{TOPICS[1]}/set/occupied_heating_setpoint", "21.0")
        ]


async def test_alarm_cancels_pending_frost_report(
    hass, mqtt_mock, entity_registry, freezer
):
    """An incomplete Away report must never be replayed as a 5 °C dial edit."""
    async with _pair(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock)
        await _report(hass, "external", topic=TOPICS[0], target=5)
        assert entry.runtime_data.sync.waiting(CLIMATES[0])
        assert not _heating_writes(mqtt_mock)
        hass.states.async_set(alarm, "on")
        await _advance(hass, freezer, 7)
        assert not entry.runtime_data.sync.waiting(CLIMATES[0])
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 31)
        assert _heating_writes(mqtt_mock) == [
            (f"{TOPICS[0]}/set/occupied_heating_setpoint", "23.5")
        ]


@pytest.mark.parametrize("lost", ["unknown", "unavailable"])
async def test_alarm_requires_confirmed_clear(
    hass, mqtt_mock, entity_registry, freezer, lost
):
    """Silence after a reported alarm is not proof of recovery."""
    async with _pair(hass, mqtt_mock) as entry:
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock)
        hass.states.async_set(alarm, "on")
        await hass.async_block_till_done()
        hass.states.async_set(alarm, lost)
        await _advance(hass, freezer, 65)
        await _report(hass, "external", topic=TOPICS[0], target=18)
        await _report(hass, "external", topic=TOPICS[1], target=24)
        assert not _heating_writes(mqtt_mock)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 31)
        await _report(hass, "external", topic=TOPICS[0], target=21)
        assert _heating_writes(mqtt_mock) == [
            (f"{TOPICS[1]}/set/occupied_heating_setpoint", "21.0")
        ]


async def test_three_healthy_members_keep_syncing(hass, mqtt_mock, entity_registry):
    """One alarm in a four-head room must not pause healthy neighbours."""
    async with _pair(hass, mqtt_mock) as entry:
        extras = list(entry.options["extra_thermostats"])
        for suffix in ("3", "4"):
            await _discover_e1(hass, suffix)
            await _report(hass, "external", topic=TOPICS[0] + suffix, target=23.5)
            name = f"climate.radiator{suffix}"
            extras.append(
                {
                    "climate": name,
                    "sensor_select": f"select.radiator{suffix}",
                    "temperature_input": f"number.radiator{suffix}",
                    "unique_id": entity_registry.async_get(name).unique_id,
                }
            )
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "extra_thermostats": extras}
        )
        await hass.async_block_till_done()
        alarm = await _alarm(hass, entity_registry, entry, mqtt_mock)
        hass.states.async_set(alarm, "on")
        await hass.async_block_till_done()
        await _report(hass, "external", topic=TOPICS[1], target=24)
        assert sorted(_heating_writes(mqtt_mock)) == [
            (f"{TOPICS[0]}{suffix}/set/occupied_heating_setpoint", "24.0")
            for suffix in ("3", "4")
        ]


@pytest.mark.parametrize("index", [0, 1], ids=["t2", "t3"])
async def test_alarm_during_reconnect_preserves_manual(
    hass, mqtt_mock, entity_registry, freezer, index
):
    """The recovery timer must not interpret a reset as a new manual setting."""
    entry = await _rejoin(hass, mqtt_mock, freezer, index, active=True)
    try:
        alarm = _register(
            hass, entity_registry, CLIMATES[index], "valve_alarm", "fault"
        )
        hass.states.async_set(alarm, "on")
        await hass.async_block_till_done()

        def phase(which):
            return _members(hass, entity_registry, entry)[CLIMATES[which]]["phase"]

        assert phase(index) == "paused"
        assert phase(1 - index) == "active"
        await _report(hass, "external", target=5, topic=TOPICS[index])
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 29)
        assert not _heating_writes(mqtt_mock)
        assert phase(index) == "paused"
        await _advance(hass, freezer, 2)
        await _advance(hass, freezer, 6)
        assert [m["manual"] for m in entry.runtime_data.schedule_members()] == [
            23.5,
            23.5,
        ]
        assert phase(index) == "active"
        assert _heating_writes(mqtt_mock) == [
            (f"{TOPICS[index]}/set/occupied_heating_setpoint", "23.0")
        ]
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_staggered_warnings(hass, mqtt_mock, entity_registry, freezer):
    """Only the final clear starts recovery, even when the first one was long ago."""
    async with _pair(hass, mqtt_mock):
        setup, alarm = [
            _register(hass, entity_registry, CLIMATES[0], key, key)
            for key in ("setup", "valve_alarm")
        ]
        for name in (setup, alarm):
            hass.states.async_set(name, "on")
        await hass.async_block_till_done()
        hass.states.async_set(setup, "off")
        await _advance(hass, freezer, 40)
        await _report(hass, "external", target=18)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 29)
        await _report(hass, "external", target=19)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        await _report(hass, "external", target=21)
        assert _heating_writes(mqtt_mock) == [
            (f"{TOPICS[1]}/set/occupied_heating_setpoint", "21.0")
        ]
