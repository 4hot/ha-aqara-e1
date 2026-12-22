"""Authenticated switch commands during the unloading half of a real settings save."""

import asyncio

import pytest
from homeassistant.core import Context

from tests.ha import async_fire_mqtt_message
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import (
    _controller,
    _discover,
    _room,
    _writes,
    recovery_store,
)
from tests.test_room_api import _get, _save


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("timing", ["before", "stopping", "stopping_delayed", "after"])
@pytest.mark.parametrize("field", ["child_lock", "valve_detection"])
@pytest.mark.parametrize("choice", ["on", "off"])
async def test_user_toggle_while_stopping(
    hass,
    hass_admin_user,
    freezer,
    mqtt_mock,
    hass_ws_client,
    which,
    timing,
    field,
    choice,
):
    """Observe the old Room.stopped flag, without patching any HA calls."""
    old_value = "off" if choice == "on" else "on"
    async with _room(hass, mqtt_mock) as entry:
        names = [await _discover(hass, i, field, old_value) for i in [0, 1]]
        await _advance(hass, freezer, 35)
        mqtt_mock.async_publish.reset_mock()
        ws = await hass_ws_client()
        draft = await _get(ws, entry.entry_id)
        draft["settings"]["fallback_delay"] = 9
        expected = [(f"{TOPICS[which]}/set/{field}", choice)]

        def ack():
            async_fire_mqtt_message(hass, f"{TOPICS[which]}/{field}", choice)

        async def send():
            await hass.services.async_call(
                "switch",
                f"turn_{choice}",
                target={"entity_id": names[which]},
                context=Context(user_id=hass_admin_user.id),
                blocking=True,
            )
            assert _writes(mqtt_mock) == expected
            if timing != "stopping_delayed":
                ack()

        if timing == "before":
            await send()
            await hass.async_block_till_done()
        old = entry.runtime_data
        save = asyncio.create_task(_save(ws, draft))
        try:
            if timing.startswith("stopping"):
                async with asyncio.timeout(10):
                    while not old.stopped:
                        await asyncio.sleep(0)
                    assert getattr(entry, "runtime_data", None) is old
                    await send()
        finally:
            result = await save
        assert result["success"], result
        await hass.async_block_till_done()
        if timing == "after":
            await send()
        elif timing == "stopping_delayed":
            await _advance(hass, freezer, 5)
            ack()
        await hass.async_block_till_done()
        assert hass.states.is_state(names[which], choice)
        await _advance(hass, freezer, 35)
        assert _writes(mqtt_mock) == expected
        remembered = await recovery_store(
            hass, _controller(entry, which).key
        ).async_load()
        assert remembered[field] == choice
