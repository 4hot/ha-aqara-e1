"""Exercise the room switch through real HA services and MQTT entities."""

import json

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.aqara_e1.const import DOMAIN
from tests.ha import async_fire_mqtt_message
from tests.test_mqtt import TOPIC, _advance, _commands, _report, _setup_e1, _setup_room
from tests.test_panel import _call, _week
from tests.test_schedule import FIRST, SECOND, expected, setpoints


def _entity(registry, entry):
    return registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_schedule")


def _members(hass, registry, entry):
    members = {}
    for climate, valve in entry.runtime_data.controllers.items():
        entity_id = registry.async_get_entity_id(
            "switch", DOMAIN, f"{valve.key}_schedule"
        )
        members[climate] = hass.states.get(entity_id).attributes["members"][climate]
    return members


async def _switch(hass, entity_id, enabled):
    await hass.services.async_call(
        "switch",
        "turn_on" if enabled else "turn_off",
        target={"entity_id": entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()


async def test_switch_and_editor_share_one_plan(
    hass, hass_ws_client, mqtt_mock, entity_registry, freezer
):
    """The editor and dashboard see the same saved plan and conflict token."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    entry = await _setup_room(hass, mqtt_mock)
    room = entry.runtime_data
    switch = _entity(entity_registry, entry)
    assert switch == "switch.e1_aqara_e1_schedule"
    assert entry.title in hass.states.get(switch).name
    before = dict(entry.options)
    ws = await hass_ws_client()
    freezer.move_to("2026-01-07 08:59:51+00:00")
    saved = (await _call(ws, entry))["result"]
    with pytest.raises(ServiceValidationError) as err:
        await _switch(hass, switch, True)
    assert err.value.translation_key == "empty_schedule"
    assert entry.options == before
    reply = await _call(ws, entry, version=saved["version"], schedule=_week(False))
    await hass.async_block_till_done()
    assert reply["success"] and hass.states.get(switch).attributes["has_intervals"]
    await _switch(hass, switch, True)
    assert hass.states.is_state(switch, "on")
    assert entry.options == {**before, "schedule": _week()}
    assert (await _call(ws, entry))["result"]["schedule"] == _week()
    stale = await _call(
        ws, entry, version=reply["result"]["version"], schedule=_week(False)
    )
    assert stale["error"]["code"] == "conflict"
    assert not _commands(mqtt_mock)

    def phases():
        return {
            key: member["phase"]
            for key, member in _members(hass, entity_registry, entry).items()
        }

    assert phases() == {FIRST: "manual", SECOND: "paused"}
    await _advance(hass, freezer, 9)
    assert phases() == {FIRST: "active", SECOND: "paused"}
    assert setpoints(mqtt_mock) == [expected(21)]
    await _report(hass, "external", target=21)
    await _report(hass, "external", topic=TOPIC + "2", target=19.5)
    assert setpoints(mqtt_mock)[-1] == expected(21, "2")
    await _report(hass, "external", topic=TOPIC + "2", target=21)
    assert phases() == {FIRST: "active", SECOND: "active"}
    await _report(hass, "external", target=24)
    assert phases() == {FIRST: "overridden", SECOND: "active"}
    mqtt_mock.async_publish.reset_mock()
    await _switch(hass, switch, False)
    assert phases() == {FIRST: "disabled", SECOND: "disabled"}
    assert setpoints(mqtt_mock) == [expected(19.5, "2")]
    assert len(_commands(mqtt_mock)) == 1
    assert entry.options == {**before, "schedule": _week(False)}
    await _report(hass, "external", topic=TOPIC + "2", target=19.5)
    current = (await _call(ws, entry))["result"]
    assert current["schedule"] == _week(False)
    assert (await _call(ws, entry, version=current["version"], schedule=_week()))[
        "success"
    ]
    await hass.async_block_till_done()
    assert hass.states.is_state(switch, "on")
    assert entry.runtime_data is room
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("blocked", ["on", "unavailable", "unknown", "disconnected"])
async def test_require_native_off_on_every_valve(
    hass, mqtt_mock, entity_registry, blocked
):
    """A card tap can never change the E1 device schedule or modify intervals."""
    entry = await _setup_room(hass, mqtt_mock)
    switch = _entity(entity_registry, entry)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": _week(False)}
    )
    await hass.async_block_till_done()
    if blocked == "disconnected":
        entry.runtime_data._connection(False)
    else:
        hass.states.async_set("switch.radiator2", blocked)
    await hass.async_block_till_done()
    assert not hass.states.get(switch).attributes["can_enable"]
    with pytest.raises(ServiceValidationError) as err:
        await _switch(hass, switch, True)
    assert err.value.translation_key == "native_schedule"
    assert not _commands(mqtt_mock)
    assert entry.options["schedule"] == _week(False)
    assert hass.states.is_state(switch, "off")
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_pause_resume_offline_disable_and_reload(
    hass, mqtt_mock, entity_registry, freezer
):
    """Changing the switch preserves the window deadline, even while offline."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 09:00:00+00:00")
    entry = await _setup_e1(hass, mqtt_mock, "away", schedule=_week())
    switch = _entity(entity_registry, entry)

    def phase():
        return hass.states.get(switch).attributes["members"][FIRST]["phase"]

    await _report(hass, "external", target=21)
    assert phase() == "active"
    hass.states.async_set("binary_sensor.window", "on")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", preset="away", target=5)
    assert phase() == "paused"
    hass.states.async_set("binary_sensor.window", "off")
    await _advance(hass, freezer, 5)
    assert phase() == "paused"
    room = entry.runtime_data
    deadline = room.controllers[FIRST].windows.deadline
    assert deadline
    room._connection(False)
    await hass.async_block_till_done()
    assert phase() == "unavailable"
    mqtt_mock.async_publish.reset_mock()
    await _switch(hass, switch, False)
    assert not _commands(mqtt_mock)
    assert entry.runtime_data is room
    assert room.controllers[FIRST].windows.deadline == deadline
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert hass.states.is_state(switch, "off")
    assert phase() == "disabled"
    assert entry.options["schedule"] == _week(False)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_live_lock_binding_on_second_thermostat(hass, mqtt_mock, entity_registry):
    """Pressing the lock acts on just one MQTT device, even with both sync flags."""
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    for index in (1, 2):
        ieee = f"0x{index:016x}"
        topic = TOPIC if index == 1 else f"{TOPIC}2"
        config = {
            "unique_id": f"{ieee}_switch_child_lock_zigbee2mqtt",
            "device": {"identifiers": [f"zigbee2mqtt_{ieee}"]},
            "default_entity_id": f"switch.lock_{index}",
            "state_topic": f"{topic}/child_lock",
            "command_topic": f"{topic}/set/child_lock",
            "payload_on": "LOCK",
            "payload_off": "UNLOCK",
        }
        async_fire_mqtt_message(
            hass, f"homeassistant/switch/{ieee}/lock/config", json.dumps(config)
        )
        await hass.async_block_till_done()
        async_fire_mqtt_message(hass, f"{topic}/child_lock", "LOCK")
        await hass.async_block_till_done()
    schedule = _entity(entity_registry, entry)
    members = _members(hass, entity_registry, entry)
    assert members[FIRST]["child_lock"] == "switch.lock_1"
    lock = members[SECOND]["child_lock"]
    assert lock == "switch.lock_2" and hass.states.is_state(lock, "on")
    mqtt_mock.async_publish.reset_mock()
    await _switch(hass, lock, False)
    assert _commands(mqtt_mock) == [(f"{TOPIC}2/set/child_lock", "UNLOCK", 0, False)]
    assert hass.states.is_state(lock, "on")
    async_fire_mqtt_message(hass, f"{TOPIC}2/child_lock", "UNLOCK")
    await hass.async_block_till_done()
    assert hass.states.is_state(lock, "off")
    assert hass.states.is_state(members[FIRST]["child_lock"], "on")
    assert hass.states.is_state(schedule, "off")
    assert len(_commands(mqtt_mock)) == 1
    assert await hass.config_entries.async_unload(entry.entry_id)
