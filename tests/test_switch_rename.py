"""HA registry rename of the same switch while its confirmed edit is pending."""

import pytest
from homeassistant.core import Context

from tests.test_memory_manual_override import _reconnect
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import (
    _controller,
    _discover,
    _room,
    _state,
    _writes,
    recovery_store,
)


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("timing", ["peer", "during", "after"])
@pytest.mark.parametrize("field", ["child_lock", "valve_detection"])
@pytest.mark.parametrize("choice", ["on", "off"])
async def test_switch_renamed(
    hass,
    hass_admin_user,
    freezer,
    mqtt_mock,
    entity_registry,
    which,
    timing,
    field,
    choice,
):
    old = "off" if choice == "on" else "on"
    async with _room(hass, mqtt_mock) as entry:
        names = [await _discover(hass, i, field, old) for i in [0, 1]]
        await _advance(hass, freezer, 35)
        await _reconnect(hass, freezer, entry)
        mqtt_mock.async_publish.reset_mock()
        expected = [(f"{TOPICS[which]}/set/{field}", choice)]
        await hass.services.async_call(
            "switch",
            f"turn_{choice}",
            target={"entity_id": names[which]},
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        await hass.async_block_till_done()
        assert _writes(mqtt_mock) == expected
        await _advance(hass, freezer, 1)
        if timing == "after":
            await _state(hass, which, field, choice)
        renamed = 1 - which if timing == "peer" else which
        original = entity_registry.async_get(names[renamed])
        entity_registry.async_update_entity(
            names[renamed], new_entity_id="switch.renamed"
        )
        names[renamed] = "switch.renamed"
        await hass.async_block_till_done()
        current = entity_registry.async_get(names[renamed])
        assert (original.id, original.unique_id, original.device_id) == (
            current.id,
            current.unique_id,
            current.device_id,
        )
        await _advance(hass, freezer, 1)
        if timing != "after":
            await _state(hass, which, field, choice)
        assert hass.states.is_state(names[which], choice)
        await _advance(hass, freezer, 35)
        assert _writes(mqtt_mock) == expected
        remembered = await recovery_store(
            hass, _controller(entry, which).key
        ).async_load()
        assert remembered[field] == choice
