"""A manual command can arrive while a room is releasing its window detector."""

import asyncio
from contextlib import nullcontext
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import label_registry
from homeassistant.helpers.storage import Store

from custom_components.aqara_e1.window_detection import FIELD, _store
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _discover
from tests.test_window_detection import _answers, _issue, _managed, _sent


@pytest.mark.parametrize("exit_by", ["disable", "last_contact", "ignore", "remove"])
@pytest.mark.parametrize("kind", ["direct", "label", "other_device", "denied"])
async def test_off_during_release(
    hass,
    hass_admin_user,
    hass_read_only_user,
    mqtt_mock,
    freezer,
    entity_registry,
    exit_by,
    kind,
):
    """Only a successful OFF addressed to this E1 supersedes its return to ON."""
    entry, name = await _managed(hass, mqtt_mock, freezer)
    label = label_registry.async_get(hass).async_create("detector").label_id
    entity_registry.async_update_entity(name, labels={label})
    await hass.async_block_till_done()
    target = {"label_id": label}
    if kind == "direct":
        target = {"entity_id": name}
    elif kind == "other_device":
        target = {"entity_id": await _discover(hass, 1, FIELD, "on")}
    _answers(hass, mqtt_mock)

    # Pause the real store operation after the baseline has been consumed and
    # before the integration can send ON. No assumption about event loop speed.
    key = _store(hass, entry.entry_id).key
    paused, resume = asyncio.Event(), asyncio.Event()
    remove = Store.async_remove

    async def pause_remove(store):
        await remove(store)
        if store.key == key and not paused.is_set():
            paused.set()
            await resume.wait()

    with patch.object(Store, "async_remove", pause_remove):
        task = None
        if exit_by == "disable":
            task = asyncio.create_task(
                hass.config_entries.async_set_disabled_by(
                    entry.entry_id, ConfigEntryDisabler.USER
                )
            )
        elif exit_by == "remove":
            task = asyncio.create_task(hass.config_entries.async_remove(entry.entry_id))
        else:
            changes = {
                "last_contact": {"windows": []},
                "ignore": {
                    "protection": {"members": {entry.unique_id: {FIELD: "ignore"}}}
                },
            }
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, **changes[exit_by]}
            )
        try:
            async with asyncio.timeout(10):
                await paused.wait()
                assert not _sent(mqtt_mock)
                denied = kind == "denied"
                user = hass_read_only_user if denied else hass_admin_user
                with pytest.raises(Unauthorized) if denied else nullcontext():
                    await hass.services.async_call(
                        "switch",
                        "turn_off",
                        target=target,
                        blocking=True,
                        context=Context(user_id=user.id),
                    )
                index = 1 if kind == "other_device" else 0
                manual = [] if denied else [(f"{TOPICS[index]}/set/{FIELD}", "off")]
                assert _sent(mqtt_mock) == manual
                assert hass.states.is_state(name, "off")
        finally:
            resume.set()
            if task is not None:
                await task
        await hass.async_block_till_done()

    await _advance(hass, freezer, 90)
    writes = _sent(mqtt_mock)
    state = hass.states.get(name).state
    if exit_by not in ("disable", "remove"):
        assert await hass.config_entries.async_unload(entry.entry_id)
    restore = kind in ("other_device", "denied")
    assert writes == manual + ([(f"{TOPICS[0]}/set/{FIELD}", "on")] if restore else [])
    assert state == ("on" if restore else "off")
    assert not _issue(hass, entry.entry_id)
    assert await _store(hass, entry.entry_id).async_load() is None
