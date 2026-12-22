"""One E1 switch may come back while another is acknowledging a user edit."""

import json

import pytest
from homeassistant.core import Context
from homeassistant.helpers import label_registry

from tests.ha import async_fire_mqtt_message
from tests.test_memory_manual_override import _commands, _reconnect, _saved
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _discover, _room, _state, _status

_IEEE = "0x0000000000000001"
_CONFIG = f"homeassistant/switch/{_IEEE}/valve_detection/config"
_AVAILABILITY = f"{TOPICS[0]}/availability"


async def _availability(hass, value):
    async_fire_mqtt_message(hass, _AVAILABILITY, value)
    await hass.async_block_till_done()


async def _discover_valve_switch(hass, source):
    """Provide an independent availability topic for the availability cases."""
    if source == "discovery":
        return await _discover(hass, 0, "valve_detection", "off")

    name = "switch.e1_0_valve_detection"
    config = {
        "unique_id": f"{_IEEE}_switch_valve_detection_zigbee2mqtt",
        "device": {"identifiers": [f"zigbee2mqtt_{_IEEE}"]},
        "default_entity_id": name,
        "state_topic": f"{TOPICS[0]}/valve_detection",
        "command_topic": f"{TOPICS[0]}/set/valve_detection",
        "payload_on": "on",
        "payload_off": "off",
        "availability_topic": _AVAILABILITY,
    }
    async_fire_mqtt_message(hass, _CONFIG, json.dumps(config))
    await hass.async_block_till_done()
    await _availability(hass, "online")
    await _state(hass, 0, "valve_detection", "off")
    return name


@pytest.mark.parametrize("source", ["discovery", "availability"])
@pytest.mark.parametrize("timing", ["normal", "before_ack", "after_ack"])
@pytest.mark.parametrize("choice", ["on", "off"])
@pytest.mark.parametrize("target", ["direct", "label"])
async def test_sibling_confirmation(
    hass,
    entity_registry,
    hass_admin_user,
    mqtt_mock,
    freezer,
    source,
    timing,
    choice,
    target,
):
    """Keep the confirmed child lock regardless of when Valve detection returns."""
    before = "off" if choice == "on" else "on"
    async with _room(hass, mqtt_mock) as entry:
        name = await _discover(hass, 0, "child_lock", before)
        sibling = await _discover_valve_switch(hass, source)
        label = label_registry.async_get(hass).async_create("selected").label_id
        entity_registry.async_update_entity(name, labels={label})
        await hass.async_block_till_done()
        assert await _saved(hass, entry, "valve_detection") == "off"
        assert await _saved(hass, entry, "child_lock") == before

        async def restore_sibling():
            if source == "discovery":
                await _discover_valve_switch(hass, source)
            else:
                await _availability(hass, "online")
            assert hass.states.is_state(sibling, "off")

        if timing != "normal":
            if source == "discovery":
                async_fire_mqtt_message(hass, _CONFIG, "")
                await hass.async_block_till_done()
                assert hass.states.get(sibling) is None
            else:
                await _availability(hass, "offline")
                assert hass.states.is_state(sibling, "unavailable")

        await _reconnect(hass, freezer, entry)
        await hass.services.async_call(
            "switch",
            f"turn_{choice}",
            target={"entity_id": name} if target == "direct" else {"label_id": label},
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        await hass.async_block_till_done()
        assert _commands(mqtt_mock, "child_lock") == [choice]
        await _advance(hass, freezer, 1)
        if timing == "before_ack":
            await restore_sibling()
        await _advance(hass, freezer, 1)
        assert await _saved(hass, entry, "child_lock") == before
        await _state(hass, 0, "child_lock", choice)
        if timing == "after_ack":
            await restore_sibling()
        await _advance(hass, freezer, 35)
        assert _commands(mqtt_mock, "child_lock") == [choice]
        assert hass.states.is_state(name, choice)
        assert await _saved(hass, entry, "child_lock") == choice
        assert await _saved(hass, entry, "valve_detection") == "off"
        assert _status(entry)["status"] == "ok"
