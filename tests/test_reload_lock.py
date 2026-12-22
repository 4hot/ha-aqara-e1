"""Remember a user request even if the room reloads before its reply."""

import pytest
from homeassistant.core import Context

from tests.test_memory_manual_override import _commands, _reconnect, _saved
from tests.test_mqtt import _advance
from tests.test_recovery_settings import _discover, _room, _state
from tests.test_room_api import _get, _save


@pytest.mark.parametrize("action", ["control", "settings", "rename"])
@pytest.mark.parametrize("timing", ["before_ack", "after_ack"])
@pytest.mark.parametrize("choice", ["on", "off"])
async def test_confirm_lock_across_reload(
    hass,
    hass_admin_user,
    mqtt_mock,
    freezer,
    entity_registry,
    hass_ws_client,
    action,
    timing,
    choice,
):
    """A second MQTT reconnect must not reverse the confirmed lock change."""
    field = "child_lock"
    before = "off" if choice == "on" else "on"
    async with _room(hass, mqtt_mock) as entry:
        name = await _discover(hass, 0, field, before)
        room = entry.runtime_data
        await _reconnect(hass, freezer, entry)
        await hass.services.async_call(
            "switch",
            f"turn_{choice}",
            target={"entity_id": name},
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        await hass.async_block_till_done()
        assert _commands(mqtt_mock, field) == [choice]
        await _advance(hass, freezer, 1)
        if timing == "after_ack":
            await _state(hass, 0, field, choice)
        if action == "settings":
            ws = await hass_ws_client()
            draft = await _get(ws, entry.entry_id)
            draft["settings"]["fallback_delay"] = 9
            res = await _save(ws, draft)
            assert res["success"], res
        if action == "rename":
            entity_registry.async_update_entity(
                "number.radiator", new_entity_id="number.renamed"
            )
        await hass.async_block_till_done()
        if action != "control":
            assert entry.runtime_data is not room
        await _advance(hass, freezer, 1)
        if timing == "before_ack":
            await _state(hass, 0, field, choice)
        await _advance(hass, freezer, 5)
        await _reconnect(hass, freezer, entry)
        await _advance(hass, freezer, 35)
        assert _commands(mqtt_mock, field) == [choice]
        assert await _saved(hass, entry, field) == choice
