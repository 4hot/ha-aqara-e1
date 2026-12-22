"""E1 calibration can report a cold setpoint and Off before the valve alarm."""

import json

import pytest

from tests.ha import async_fire_mqtt_message
from tests.test_card_bindings import _register
from tests.test_mqtt import _advance, _commands, _report, _setup_room
from tests.test_pair_sync import CLIMATES, TOPICS

_BOTH_WAYS = pytest.mark.parametrize("index", [1, 0], ids=["t3-to-t2", "t2-to-t3"])


async def _button(hass, index, uid_key="calibrate"):
    """Discover a calibration button on the same MQTT device as the source."""
    ieee = f"0x{index + 1:016x}"
    entity_id = f"button.valve_{index}_service"
    config = {
        "device": {
            "identifiers": [f"zigbee2mqtt_{ieee}"],
            "model_id": "SRTS-A01",
        },
        "unique_id": f"{ieee}_{uid_key}_zigbee2mqtt",
        "default_entity_id": entity_id,
        "command_topic": f"{TOPICS[index]}/set/calibrate",
        "payload_press": "START",
    }
    async_fire_mqtt_message(
        hass, f"homeassistant/button/{ieee}/calibrate/config", json.dumps(config)
    )
    await hass.async_block_till_done()
    return entity_id


async def _press(hass, mqtt_mock, index, button):
    mqtt_mock.async_publish.reset_mock()
    await hass.services.async_call(
        "button", "press", {}, target={"entity_id": button}, blocking=True
    )
    await hass.async_block_till_done()
    assert _commands(mqtt_mock) == [
        (f"{TOPICS[index]}/set/calibrate", "START", 0, False)
    ]
    mqtt_mock.async_publish.reset_mock()


def _diagnostics(hass, registry, index):
    return {
        key: _register(hass, registry, CLIMATES[index], key, f"valve_{index}_{key}")
        for key in ("setup", "calibrated", "valve_alarm")
    }


async def _status(hass, entities, *, setup, alarm=False):
    for key, active in (
        ("setup", setup),
        ("calibrated", not setup),
        ("valve_alarm", alarm),
    ):
        hass.states.async_set(entities[key], "on" if active else "off")
    await hass.async_block_till_done()


def _assert_schedule(hass, entry, climates):
    assert [item["manual"] for item in entry.runtime_data.schedule_members()] == [
        23.5,
        23.5,
    ]
    for climate in climates:
        state = hass.states.get(climate)
        assert state.state == "heat"
        assert state.attributes["temperature"] == 22.5
        assert state.attributes["preset_mode"] == "manual"


@pytest.mark.parametrize(
    "mode_sync", [False, True], ids=["mode-sync-disabled", "mode-sync-enabled"]
)
@_BOTH_WAYS
@pytest.mark.parametrize(
    "off_first", [False, True], ids=["diagnostics-first", "off-first"]
)
async def test_calibration_must_not_turn_off_peer(
    hass, mqtt_mock, entity_registry, freezer, index, off_first, mode_sync
):
    """Replay the measured report gaps, including an alarm after apparent success."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-12-22 07:29:00+00:00")
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=mode_sync, sync_temperature=True
    )
    try:
        schedule = {"enabled": True, "week": [[[480, 540, 22.5]] for _ in range(7)]}
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "schedule": schedule}
        )
        await hass.async_block_till_done()
        for topic in TOPICS:
            await _report(hass, "external", target=22.5, topic=topic)
        _assert_schedule(hass, entry, CLIMATES)
        entities = _diagnostics(hass, entity_registry, index)
        await _status(hass, entities, setup=True)
        button = await _button(hass, index)
        await _advance(hass, freezer, 27)
        await _press(hass, mqtt_mock, index, button)
        await _advance(hass, freezer, 6.478)
        await _report(hass, "external", target=5, topic=TOPICS[index])
        assert not _commands(mqtt_mock)
        await _advance(hass, freezer, 2.690)
        if not off_first:
            await _status(hass, entities, setup=False)
        await _report(hass, "external", mode="off", target=5, topic=TOPICS[index])
        if off_first:
            await _status(hass, entities, setup=False)
        writes = _commands(mqtt_mock)
        await _advance(hass, freezer, 6.482)
        # Reproduce the peer reply only if the integration actually ordered Off.
        peer = 1 - index
        if (f"{TOPICS[peer]}/set/system_mode", "off", 0, False) in writes:
            await _report(hass, "external", mode="off", target=22.5, topic=TOPICS[peer])
        await _advance(hass, freezer, 3.624)
        await _status(hass, entities, setup=False, alarm=True)
        assert not writes, "calibration sent a heating command before the alarm"
        assert not _commands(mqtt_mock)
        _assert_schedule(hass, entry, [CLIMATES[peer]])
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@_BOTH_WAYS
@pytest.mark.parametrize(
    "diagnostics", [False, True], ids=["button-only", "late-clear"]
)
async def test_calibration_guard_expires(
    hass, mqtt_mock, entity_registry, freezer, index, diagnostics
):
    """A long reset must not leak 5 °C. Normal operation resumes after 30 seconds."""
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
    )
    try:
        button = await _button(hass, index)
        if diagnostics:
            entities = _diagnostics(hass, entity_registry, index)
            await _status(hass, entities, setup=True)
        await _press(hass, mqtt_mock, index, button)
        source, peer = TOPICS[index], TOPICS[1 - index]
        await _advance(hass, freezer, 6)
        await _report(hass, "external", target=5, topic=source)
        # This exceeds the usual five-second split Away report window.
        await _advance(hass, freezer, 7)
        assert not _commands(mqtt_mock)
        if diagnostics:
            # Setup still active when the original button timer expires.
            await _advance(hass, freezer, 21)
            await _report(hass, "external", target=19, topic=source)
            assert not _commands(mqtt_mock)
            await _status(hass, entities, setup=False)
            await _advance(hass, freezer, 29)
        else:
            await _advance(hass, freezer, 16)
        await _report(hass, "external", mode="off", target=5, topic=source)
        assert not _commands(mqtt_mock)
        assert hass.states.is_state(CLIMATES[1 - index], "heat")
        await _advance(hass, freezer, 2)
        assert _commands(mqtt_mock) == [
            (f"{source}/set/occupied_heating_setpoint", "23.5", 0, False)
        ]
        assert hass.states.is_state(CLIMATES[index], "off")
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", target=23.5, topic=source)
        assert not _commands(mqtt_mock)
        await _report(hass, "external", target=23, topic=source)
        assert _commands(mqtt_mock) == [
            (f"{peer}/set/occupied_heating_setpoint", "23.0", 0, False)
        ]
        await _report(hass, "external", target=23, topic=peer)
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", mode="off", target=23, topic=source)
        assert _commands(mqtt_mock) == [(f"{peer}/set/system_mode", "off", 0, False)]
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@_BOTH_WAYS
async def test_idle_calibration_button_keeps_mode_sync(hass, mqtt_mock, index):
    """E1s without optional diagnostics remain usable before any button press."""
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
    )
    try:
        await _button(hass, index)
        await _report(hass, "external", mode="off", target=23.5, topic=TOPICS[index])
        assert _commands(mqtt_mock) == [
            (f"{TOPICS[1 - index]}/set/system_mode", "off", 0, False)
        ]
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@_BOTH_WAYS
@pytest.mark.parametrize("uid_key", ["calibrate", "button_calibrate"])
async def test_second_press_extends_calibration_guard(
    hass, mqtt_mock, freezer, index, uid_key
):
    """A second calibration starts its own quiet period, even without sensors."""
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
    )
    try:
        button = await _button(hass, index, uid_key)
        await _press(hass, mqtt_mock, index, button)
        await _advance(hass, freezer, 20)
        await _press(hass, mqtt_mock, index, button)
        await _advance(hass, freezer, 12)
        # Keep the setpoint constant so frost detection cannot mask an
        # unrecognized button or an expired first timer.
        await _report(hass, "external", mode="off", target=23.5, topic=TOPICS[index])
        assert not _commands(mqtt_mock)
        await _advance(hass, freezer, 19)
        await _report(hass, "external", target=23.5, topic=TOPICS[index])
        await _report(hass, "external", mode="off", target=23.5, topic=TOPICS[index])
        assert _commands(mqtt_mock) == [
            (f"{TOPICS[1 - index]}/set/system_mode", "off", 0, False)
        ]
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@_BOTH_WAYS
@pytest.mark.parametrize("split", [False, True], ids=["combined", "split"])
@pytest.mark.parametrize("away", [5, 8])
async def test_frost_drop_and_off_without_diagnostics(
    hass, mqtt_mock, freezer, index, split, away
):
    """The E1 can report the reset before any calibration entity exists."""
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=22.5, sync_mode=True, sync_temperature=True
    )
    try:
        source, peer = TOPICS[index], CLIMATES[1 - index]
        await _report(hass, "external", target=22.5, topic=source, away_target=away)
        if split:
            await _report(hass, "external", target=5, topic=source, away_target=away)
            await _advance(hass, freezer, 2.690)
            assert not _commands(mqtt_mock)
        await _report(hass, "external", mode="off", target=5, topic=source)
        # A pending split-Away timer must not forward the reset later either.
        await _advance(hass, freezer, 31)
        assert _commands(mqtt_mock) == [
            (f"{source}/set/occupied_heating_setpoint", "22.5", 0, False)
        ]
        assert hass.states.is_state(CLIMATES[index], "off")
        assert hass.states.is_state(peer, "heat")
        assert hass.states.get(peer).attributes["temperature"] == 22.5
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@_BOTH_WAYS
async def test_explicit_off_at_established_minimum(hass, mqtt_mock, freezer, index):
    """A steady 5 °C setting is a valid user choice on a healthy E1."""
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=5, sync_mode=True, sync_temperature=True
    )
    try:
        await _advance(hass, freezer, 31)
        await hass.services.async_call(
            "climate",
            "set_hvac_mode",
            {"hvac_mode": "off"},
            target={"entity_id": CLIMATES[index]},
            blocking=True,
        )
        await hass.async_block_till_done()
        source, peer = TOPICS[index], TOPICS[1 - index]
        command = (f"{source}/set/system_mode", "off", 0, False)
        assert _commands(mqtt_mock) == [command]
        await _report(hass, "external", mode="off", target=5, topic=source)
        await _report(hass, "external", mode="off", target=5, topic=peer)
        assert _commands(mqtt_mock) == [
            command,
            (f"{peer}/set/system_mode", "off", 0, False),
        ]
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)
