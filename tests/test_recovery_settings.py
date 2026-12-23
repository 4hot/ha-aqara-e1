"""Per-valve recovery against HA's actual MQTT switch and selector entities."""

import json
from contextlib import asynccontextmanager
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context

from custom_components.aqara_e1.recovery import recovery_store
from tests.ha import async_fire_mqtt_message
from tests.test_calibration_safety import _button
from tests.test_card_bindings import _register
from tests.test_mqtt import _advance, _commands, _report, _respond, _setup_room
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_schedule_pair_gap import _plan, _start
from tests.test_valve_faults import FAULTS

_NOTICE = "custom_components.aqara_e1.recovery.persistent_notification.async_create"


def _controller(entry, index=0):
    return entry.runtime_data.controllers[CLIMATES[index]]


def _status(entry, index=0):
    return _controller(entry, index).recovery.diagnostics()


@asynccontextmanager
async def _room(hass, mqtt_mock, policy=None, **options):
    entry = await _setup_room(hass, mqtt_mock, initial_target=22.5)
    try:
        if policy is not None or options:
            protection = {"members": {entry.unique_id: policy or {}}, **options}
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "protection": protection}
            )
            await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        yield entry
    finally:
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)


async def _state(hass, index, field, value):
    async_fire_mqtt_message(hass, f"{TOPICS[index]}/{field}", value)
    await hass.async_block_till_done()


async def _discover(hass, index, field, value):
    """Late Zigbee2MQTT discovery, non-optimistic with distinct state and command topics."""
    ieee = f"0x{index + 1:016x}"
    entity_id = f"switch.e1_{index}_{field}"
    config = {
        "unique_id": f"{ieee}_switch_{field}_zigbee2mqtt",
        "device": {"identifiers": [f"zigbee2mqtt_{ieee}"]},
        "default_entity_id": entity_id,
        "state_topic": f"{TOPICS[index]}/{field}",
        "command_topic": f"{TOPICS[index]}/set/{field}",
        "payload_on": "on",
        "payload_off": "off",
    }
    async_fire_mqtt_message(
        hass, f"homeassistant/switch/{ieee}/{field}/config", json.dumps(config)
    )
    await hass.async_block_till_done()
    await _state(hass, index, field, value)
    assert hass.states.is_state(entity_id, value)
    return entity_id


def _writes(mqtt_mock):
    return [
        (topic, value)
        for topic, value, *_ in _commands(mqtt_mock)
        if "/set/" in topic and not topic.endswith("/external_temperature_input")
    ]


@pytest.mark.parametrize("index", [0, 1], ids=["t2", "t3"])
@pytest.mark.parametrize("field", ["child_lock", "valve_detection"])
async def test_per_head_memory_survives_reload(hass, mqtt_mock, freezer, index, field):
    """A retained factory default cannot replace the last confirmed value."""
    async with _room(hass, mqtt_mock) as entry:
        await _discover(hass, index, field, "on")
        await _discover(hass, 1 - index, field, "off")
        assert await hass.config_entries.async_unload(entry.entry_id)
        await _state(hass, index, field, "off")
        assert await hass.config_entries.async_setup(entry.entry_id)
        await _advance(hass, freezer, 29)
        assert not _writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        assert _writes(mqtt_mock) == [(f"{TOPICS[index]}/set/{field}", "on")]
        assert _status(entry, index)["status"] == "recovering"
        assert _status(entry, 1 - index)["status"] == "ok"
        await _state(hass, index, field, "on")
        assert _status(entry, index)["status"] == "ok"
        await _advance(hass, freezer, 60)
        assert len(_writes(mqtt_mock)) == 1


@pytest.mark.parametrize("field", FAULTS)
async def test_delayed_fault_cannot_replace_real_edit(
    hass, mqtt_mock, freezer, entity_registry, field
):
    """Record a stable user edit, then discard a reset that precedes a warning."""
    async with _room(hass, mqtt_mock) as entry:
        await _discover(hass, 0, "child_lock", "off")
        await _state(hass, 0, "child_lock", "on")
        await _advance(hass, freezer, 31)
        await _state(hass, 0, "child_lock", "off")
        await _advance(hass, freezer, 10)
        name = _register(hass, entity_registry, CLIMATES[0], field, "warning")
        normal, fault = FAULTS[field]
        hass.states.async_set(name, fault)
        await _advance(hass, freezer, 65)
        assert not _writes(mqtt_mock)
        assert _status(entry)["status"] == "attention"
        hass.states.async_set(name, normal)
        await _advance(hass, freezer, 29)
        assert not _writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        assert _writes(mqtt_mock) == [(f"{TOPICS[0]}/set/child_lock", "on")]


@patch(_NOTICE)
async def test_only_unconfirmed_fields_retry(notify, hass, mqtt_mock, freezer):
    """A service call is not a device acknowledgement. Stop after a bounded retry."""
    async with _room(
        hass,
        mqtt_mock,
        {"child_lock": "on", "valve_detection": "off"},
        delay=15,
        retries=1,
        retry_delay=5,
        notify_success=True,
    ) as entry:
        await _discover(hass, 0, "child_lock", "off")
        await _discover(hass, 0, "valve_detection", "on")
        await _advance(hass, freezer, 14)
        assert not _writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        lock = (f"{TOPICS[0]}/set/child_lock", "on")
        valve = (f"{TOPICS[0]}/set/valve_detection", "off")
        assert _writes(mqtt_mock) == [lock, valve]
        await _state(hass, 0, "child_lock", "on")
        await _advance(hass, freezer, 6)
        assert _writes(mqtt_mock) == [lock, valve, valve]
        await _advance(hass, freezer, 6)
        await _advance(hass, freezer, 120)
        assert _writes(mqtt_mock) == [lock, valve, valve]
        assert _status(entry) == {"status": "attention", "reason": "failed"}
        assert notify.call_count == 1
        await _state(hass, 0, "valve_detection", "off")
        assert _status(entry) == {"status": "ok", "reason": "ok"}
        assert notify.call_count == 2


@pytest.mark.parametrize(
    "case", ["disabled", "ignore", "replaced", "restored", "offline"]
)
async def test_never_write_unsafe_settings(
    hass, mqtt_mock, freezer, entity_registry, case
):
    """An old name, cached state or disconnected broker grants no write permission."""
    policy = {"child_lock": "ignore" if case == "ignore" else "on"}
    async with _room(hass, mqtt_mock, policy, enabled=case != "disabled") as entry:
        name = await _discover(hass, 0, "child_lock", "off")
        if case == "replaced":
            entity_registry.async_update_entity(name, new_unique_id="foreign")
        elif case == "restored":
            hass.states.async_set(name, "off", {"restored": True})
        elif case == "offline":
            entry.runtime_data._connection(False)
            assert _status(entry) == {"status": "unavailable", "reason": "offline"}
        await _advance(hass, freezer, 65)
        assert not _writes(mqtt_mock)


@pytest.mark.parametrize("mode", ["indicator", "notify", "prompt"])
@patch(_NOTICE)
async def test_calibration_has_no_automatic_action(
    notify, hass, mqtt_mock, freezer, entity_registry, mode
):
    """No policy presses calibration, including the user-prompting mode."""
    async with _room(hass, mqtt_mock, {"calibration": mode}) as entry:
        await _button(hass, 0)
        name = _register(
            hass, entity_registry, CLIMATES[0], "calibrated", "needs_service"
        )
        hass.states.async_set(name, "off")
        await _advance(hass, freezer, 90)
        await _advance(hass, freezer, 90)
        assert _status(entry) == {"status": "attention", "reason": "uncalibrated"}
        assert _status(entry, 1)["status"] == "ok"
        assert notify.call_count == (0 if mode == "indicator" else 1)
        assert not _writes(mqtt_mock)


@pytest.mark.parametrize("policy", ["auto", "external", "ignore", "internal"])
async def test_sensor_policy(hass, mqtt_mock, freezer, policy):
    """A fixed external mode does not silently fall back or emit fictitious readings."""
    async with _room(hass, mqtt_mock, {"sensor": policy}) as entry:
        await _advance(hass, freezer, 31)
        selector = f"{TOPICS[0]}/set/sensor"
        if policy == "internal":
            assert _writes(mqtt_mock) == [(selector, "internal")]
            await _report(hass, "internal")
        hass.states.async_set("sensor.left", "unavailable")
        hass.states.async_set("sensor.right", "unavailable")
        await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        await _advance(hass, freezer, 421)
        own = [
            (t, v) for t, v, *_ in _commands(mqtt_mock) if t.startswith(TOPICS[0] + "/")
        ]
        assert own == ([(selector, "internal")] if policy == "auto" else [])
        if policy == "external":
            assert _status(entry)["status"] == "attention"
        assert (f"{TOPICS[1]}/set/sensor", "internal") in _writes(mqtt_mock)


@pytest.mark.parametrize("plan", [False, True])
async def test_native_switches_follow_active_features(hass, mqtt_mock, freezer, plan):
    """Native window detection yields to room contacts. Native timers yield to HA."""
    async with _room(hass, mqtt_mock) as entry:
        if plan:
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "schedule": _plan(22.5)}
            )
            await hass.async_block_till_done()
        await _report(hass, "external", schedule=True)
        await _discover(hass, 0, "window_detection", "on")
        await _advance(hass, freezer, 31)
        expected = [(f"{TOPICS[0]}/set/window_detection", "off")]
        if plan:
            expected.append((f"{TOPICS[0]}/set/schedule", "false"))
        assert sorted(_writes(mqtt_mock)) == sorted(expected)


async def test_recovery_store_deleted_on_remove(hass, mqtt_mock):
    """Detaching an E1 and deleting the room each clear only their own memory."""
    async with _room(hass, mqtt_mock) as entry:
        first, second = [_controller(entry, i).key for i in (0, 1)]

        # A fresh reader checks the persisted record, even on HA 2026.10
        # where the storage fixture caches each reader's first snapshot.
        async def read(key):
            return await recovery_store(hass, key).async_load()

        for index in (0, 1):
            await _discover(hass, index, "child_lock", "on")
        _respond(hass, mqtt_mock, channel=TOPICS[1])
        original = await read(first)
        assert original["child_lock"] == "on"
        assert (await read(second))["child_lock"] == "on"
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "extra_thermostats": []}
        )
        await hass.async_block_till_done()
        assert await read(first) == original
        assert await read(second) is None
        assert hass.states.is_state("select.radiator2", "internal")
        _respond(hass, mqtt_mock, channel=TOPICS[0])
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
        assert await read(first) is None
        assert hass.states.is_state("select.radiator", "internal")


@pytest.mark.parametrize("confirmed", [True, False], ids=["ack", "no-ack"])
async def test_user_toggle_followed_by_reboot(hass, mqtt_mock, freezer, confirmed):
    """Only MQTT-confirmed user intent survives a reboot inside the settle window."""
    async with _room(hass, mqtt_mock) as entry:
        name = await _discover(hass, 0, "child_lock", "off")
        await hass.services.async_call(
            "switch", "toggle", target={"entity_id": name}, blocking=True
        )
        await hass.async_block_till_done()
        assert _writes(mqtt_mock) == [(f"{TOPICS[0]}/set/child_lock", "on")]
        if confirmed:
            await _state(hass, 0, "child_lock", "on")
        await _advance(hass, freezer, 2)
        mqtt_mock.async_publish.reset_mock()
        room = entry.runtime_data
        room._connection(False)
        await _state(hass, 0, "child_lock", "off")
        room._connection(True)
        await _advance(hass, freezer, 29)
        assert not _writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        expected = [(f"{TOPICS[0]}/set/child_lock", "on")] if confirmed else []
        assert _writes(mqtt_mock) == expected


@pytest.mark.parametrize("mode", ["priority", "average"])
async def test_external_recovery_sends_fresh_reading_after_ack(
    hass, mqtt_mock, freezer, entity_registry, mode
):
    """An old refresh throttle cannot suppress the first post-reboot room reading."""
    async with _room(hass, mqtt_mock) as entry:
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "temperature_mode": mode}
        )
        await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        alarm = _register(hass, entity_registry, CLIMATES[0], "valve_alarm", "alarm")
        hass.states.async_set(alarm, "on")
        await hass.async_block_till_done()
        await _report(hass, "internal")
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 29)
        assert not _commands(mqtt_mock)
        await _advance(hass, freezer, 2)
        select = (f"{TOPICS[0]}/set/sensor", "external", 0, False)
        assert _commands(mqtt_mock) == [select]
        await _report(hass, "external")
        reading = "20" if mode == "priority" else "20.5"
        assert _commands(mqtt_mock) == [
            select,
            (f"{TOPICS[0]}/set/external_temperature_input", reading, 0, False),
        ]
        await _advance(hass, freezer, 65)
        assert len(_commands(mqtt_mock)) == 2


@pytest.mark.parametrize("policy", ["auto", "external"])
async def test_external_never_selected_without_writable_input(
    hass, mqtt_mock, freezer, entity_registry, policy
):
    """The reconnection path must also validate the unit of the MQTT number."""
    async with _room(hass, mqtt_mock, {"sensor": policy}):
        alarm = _register(hass, entity_registry, CLIMATES[0], "valve_alarm", "alarm")
        hass.states.async_set(alarm, "on")
        await hass.async_block_till_done()
        await _report(hass, "internal")
        hass.states.async_set("number.radiator", "20", {"unit_of_measurement": "%"})
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 31)
        await _advance(hass, freezer, 61)
        assert not _commands(mqtt_mock)


@pytest.mark.parametrize("sensor", ["external", "internal"])
async def test_stalled_selector_concludes_without_spam(
    hass, mqtt_mock, freezer, sensor
):
    """Only one initial command and two retries, despite repeated room timer ticks."""
    async with _room(hass, mqtt_mock, {"sensor": sensor}, retries=2) as entry:
        if sensor == "external":
            await _report(hass, "internal")
        for _ in range(18):
            await _advance(hass, freezer, 10)
        assert _writes(mqtt_mock) == [(f"{TOPICS[0]}/set/sensor", sensor)] * 3
        assert _status(entry)["status"] == "attention"
        await _report(hass, sensor)
        assert _status(entry)["status"] == "ok"
        await _advance(hass, freezer, 61)
        assert len(_writes(mqtt_mock)) == 3


async def test_user_change_during_reconnect(hass, hass_admin_user, mqtt_mock, freezer):
    """A confirmed HA edit supersedes an older remembered setting during the wait."""
    async with _room(hass, mqtt_mock) as entry:
        name = await _discover(hass, 0, "child_lock", "off")
        room = entry.runtime_data
        room._connection(False)
        room._connection(True)
        await _advance(hass, freezer, 2)
        await hass.services.async_call(
            "switch",
            "turn_on",
            target={"entity_id": name},
            blocking=True,
            context=Context(user_id=hass_admin_user.id),
        )
        await _state(hass, 0, "child_lock", "on")
        await _advance(hass, freezer, 35)
        assert _writes(mqtt_mock) == [(f"{TOPICS[0]}/set/child_lock", "on")]
        assert _status(entry)["status"] == "ok"


async def test_ack_lost_when_control_removed(hass, mqtt_mock, freezer, entity_registry):
    """Removed switches cannot acknowledge an outstanding fixed setting."""
    async with _room(hass, mqtt_mock, {"child_lock": "on"}, retries=1) as entry:
        name = await _discover(hass, 0, "child_lock", "off")
        await _advance(hass, freezer, 31)
        assert len(_writes(mqtt_mock)) == 1
        entity_registry.async_remove(name)
        await _advance(hass, freezer, 11)
        await _advance(hass, freezer, 11)
        assert len(_writes(mqtt_mock)) == 1
        assert _status(entry)["status"] == "attention"


@pytest.mark.parametrize("policy", ["auto", "remember"])
@pytest.mark.parametrize("reset_target", [5, 22.5])
async def test_native_reboot_preserves_active_schedule_baseline(
    hass, mqtt_mock, freezer, entity_registry, policy, reset_target
):
    """The E1's temporary native schedule must not erase a 23.5 °C manual baseline."""
    await _start(hass, freezer)
    async with _room(hass, mqtt_mock, {"schedule": policy}) as entry:
        await _report(hass, "external", target=23.5)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": _plan(22.5)}
        )
        await hass.async_block_till_done()
        await _report(hass, "external", target=22.5)
        assert entry.runtime_data.schedule_members()[0]["manual"] == 23.5
        mqtt_mock.async_publish.reset_mock()
        alarm = _register(hass, entity_registry, CLIMATES[0], "valve_alarm", "alarm")
        hass.states.async_set(alarm, "on")
        await hass.async_block_till_done()
        await _report(hass, "external", target=reset_target, schedule=True)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 31)
        assert _writes(mqtt_mock) == [(f"{TOPICS[0]}/set/schedule", "false")]
        assert entry.runtime_data.schedule_members()[0]["manual"] == 23.5
        await _report(hass, "external", target=reset_target, schedule=False)
        await _report(hass, "external", target=22.5)
        assert entry.runtime_data.schedule_members()[0]["manual"] == 23.5
        mqtt_mock.async_publish.reset_mock()
        await _advance(hass, freezer, 905)
        assert _writes(mqtt_mock) == [
            (f"{TOPICS[0]}/set/occupied_heating_setpoint", "23.5")
        ]


async def test_failed_lock_does_not_starve_later_switches(hass, mqtt_mock, freezer):
    """Exhausting one budget leaves the other E1 settings independently repairable."""
    async with _room(
        hass,
        mqtt_mock,
        {"child_lock": "on", "schedule": "off"},
        delay=15,
        retries=1,
        retry_delay=5,
    ) as entry:
        await _discover(hass, 0, "child_lock", "off")
        for dt in (16, 6, 6):
            await _advance(hass, freezer, dt)
        lock = (f"{TOPICS[0]}/set/child_lock", "on")
        assert _writes(mqtt_mock) == [lock, lock]
        assert _status(entry)["status"] == "attention"
        await _discover(hass, 0, "window_detection", "on")
        await _report(hass, "external", schedule=True)
        await _advance(hass, freezer, 16)
        assert _writes(mqtt_mock) == [
            lock,
            lock,
            (f"{TOPICS[0]}/set/window_detection", "off"),
            (f"{TOPICS[0]}/set/schedule", "false"),
        ]
        await _state(hass, 0, "window_detection", "off")
        await _report(hass, "external", schedule=False)
        await _advance(hass, freezer, 120)
        assert len(_writes(mqtt_mock)) == 4
        assert _status(entry)["status"] == "attention"
