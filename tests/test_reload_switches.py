"""Keep pending user confirmations independent for each E1 during setup."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.core import Context

from custom_components.aqara_e1.recovery import ValveRecovery
from tests.ha import async_fire_mqtt_message
from tests.test_memory_manual_override import _reconnect
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _discover, _room, _state, _writes
from tests.test_room_api import _get, _save


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("timing", ["before", "during", "after"])
@pytest.mark.parametrize("field", ["child_lock", "valve_detection"])
async def test_switch_reply_during_reload(
    hass, hass_admin_user, freezer, mqtt_mock, hass_ws_client, which, timing, field
):
    """Deliver the reply before, during or after a real settings save."""
    async with _room(hass, mqtt_mock) as entry:
        names = [await _discover(hass, i, field, "off") for i in [0, 1]]
        await _advance(hass, freezer, 35)
        await _reconnect(hass, freezer, entry)
        mqtt_mock.async_publish.reset_mock()
        ws = await hass_ws_client()
        draft = await _get(ws, entry.entry_id)
        draft["settings"]["fallback_delay"] = 9
        await hass.services.async_call(
            "switch",
            "turn_on",
            target={"entity_id": names[which]},
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        await hass.async_block_till_done()
        sent = [(f"{TOPICS[which]}/set/{field}", "on")]
        assert _writes(mqtt_mock) == sent
        await _advance(hass, freezer, 1)
        if timing == "before":
            await _state(hass, which, field, "on")
        paused = asyncio.Event()
        resume = asyncio.Event()
        load = ValveRecovery.async_load

        async def wait_after_load(self):
            await load(self)
            paused.set()
            await resume.wait()

        old = entry.runtime_data
        with patch.object(ValveRecovery, "async_load", wait_after_load):
            save = asyncio.create_task(_save(ws, draft))
            try:
                async with asyncio.timeout(10):
                    await paused.wait()
                    assert entry.runtime_data is not old
                    if timing == "during":
                        async_fire_mqtt_message(hass, f"{TOPICS[which]}/{field}", "on")
                        for _ in range(25):
                            if hass.states.is_state(names[which], "on"):
                                break
                            await asyncio.sleep(0)
                        assert hass.states.is_state(names[which], "on")
            finally:
                resume.set()
            res = await save
            assert res["success"], res
            await hass.async_block_till_done()
        if timing == "after":
            await _state(hass, which, field, "on")
        await hass.async_block_till_done()
        await _advance(hass, freezer, 35)
        assert _writes(mqtt_mock) == sent
