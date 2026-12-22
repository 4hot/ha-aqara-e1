"""Preserve detector commands throughout a full room unload and removal."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.core import Context
from homeassistant.helpers import label_registry

from custom_components.aqara_e1.window_detection import FIELD, _store
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _discover
from tests.test_window_detection import _answers, _issue, _managed, _sent

_PRIMARY = f"{TOPICS[0]}/set/{FIELD}"
_OTHER = f"{TOPICS[1]}/set/{FIELD}"


async def _prepare(hass, mqtt_mock, freezer, registry):
    entry, name = await _managed(hass, mqtt_mock, freezer)
    label = label_registry.async_get(hass).async_create("detector").label_id
    registry.async_update_entity(name, labels={label})
    await hass.async_block_till_done()
    _answers(hass, mqtt_mock)
    return entry, name, {"direct": {"entity_id": name}, "label": {"label_id": label}}


async def _off(hass, user, target):
    await hass.services.async_call(
        "switch",
        "turn_off",
        target=target,
        blocking=True,
        context=Context(user_id=user.id),
    )


async def _removed(hass, entry, freezer, response):
    assert not response["require_restart"]
    await hass.async_block_till_done()
    await _advance(hass, freezer, 90)
    assert hass.config_entries.async_get_entry(entry.entry_id) is None
    assert await _store(hass, entry.entry_id).async_load() is None
    assert not _issue(hass, entry.entry_id)


@pytest.mark.parametrize("offset", range(20))
@pytest.mark.parametrize("kind", ["direct", "label"])
async def test_off_during_removal(
    hass, hass_admin_user, mqtt_mock, freezer, entity_registry, offset, kind
):
    """Sample different orderings without assuming a specific event loop speed."""
    entry, name, targets = await _prepare(hass, mqtt_mock, freezer, entity_registry)
    remove = asyncio.create_task(hass.config_entries.async_remove(entry.entry_id))
    try:
        for _ in range(offset):
            await asyncio.sleep(0)
        await _off(hass, hass_admin_user, targets[kind])
    finally:
        response = await remove
    await _removed(hass, entry, freezer, response)
    # A return already dispatched before OFF is legitimate, a later ON is not.
    assert _sent(mqtt_mock) in (
        [(_PRIMARY, "off")],
        [(_PRIMARY, "on"), (_PRIMARY, "off")],
    )
    assert hass.states.is_state(name, "off")


@pytest.mark.parametrize("kind", ["direct", "label", "other", "none"])
async def test_off_after_last_flush(
    hass, hass_admin_user, mqtt_mock, freezer, entity_registry, kind
):
    """Complete an OFF after the real snapshot flush but before unload returns."""
    entry, name, targets = await _prepare(hass, mqtt_mock, freezer, entity_registry)
    targets["other"] = {"entity_id": await _discover(hass, 1, FIELD, "on")}
    detector = next(iter(entry.runtime_data.controllers.values())).recovery.detector
    flush = detector.async_flush
    paused, resume = asyncio.Event(), asyncio.Event()

    async def pause_after_flush():
        await flush()
        if not paused.is_set():
            paused.set()
            await resume.wait()

    with patch.object(detector, "async_flush", pause_after_flush):
        remove = asyncio.create_task(hass.config_entries.async_remove(entry.entry_id))
        try:
            async with asyncio.timeout(10):
                await paused.wait()
                assert entry.runtime_data.stopped
                assert not _sent(mqtt_mock)
                saved = await _store(hass, entry.entry_id).async_load()
                assert saved["uid"] == entry.unique_id
                manual = []
                if kind != "none":
                    await _off(hass, hass_admin_user, targets[kind])
                    manual = [(_OTHER if kind == "other" else _PRIMARY, "off")]
                    assert _sent(mqtt_mock) == manual
                    assert hass.states.is_state(name, "off")
        finally:
            resume.set()
            response = await remove

    await _removed(hass, entry, freezer, response)
    restore = kind in ("other", "none")
    assert _sent(mqtt_mock) == manual + ([(_PRIMARY, "on")] if restore else [])
    assert hass.states.is_state(name, "on" if restore else "off")
