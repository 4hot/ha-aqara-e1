"""Observe manual detector edits while a room reloads its snapshots."""

import asyncio
from unittest.mock import patch

import pytest

from custom_components.aqara_e1.window_detection import WindowOverride
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _discover, _room, _state
from tests.test_window_detection import _answers, _sent
from tests.test_window_remove_commands import _off


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("timing", ["control", "before", "during", "after"])
async def test_detector_edit_during_reload(
    hass, hass_admin_user, freezer, mqtt_mock, entity_registry, which, timing
):
    """Only an untouched E1 should have its detector re-enabled on exit."""
    field = "window_detection"
    async with _room(hass, mqtt_mock) as entry:
        names = [await _discover(hass, i, field, "on") for i in [0, 1]]
        await _advance(hass, freezer, 35)
        for i in [0, 1]:
            await _state(hass, i, field, "off")
        _answers(hass, mqtt_mock)
        paused = asyncio.Event()
        resume = asyncio.Event()
        load = WindowOverride.async_load

        async def wait_after_load(self):
            await load(self)
            paused.set()
            await resume.wait()

        async def send():
            await _off(hass, hass_admin_user, {"entity_id": names[which]})
            assert _sent(mqtt_mock) == [(f"{TOPICS[which]}/set/{field}", "off")]

        if timing == "before":
            await send()
        old = entry.runtime_data
        with patch.object(WindowOverride, "async_load", wait_after_load):
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "fallback_delay": 9}
            )
            try:
                async with asyncio.timeout(10):
                    await paused.wait()
                    assert entry.runtime_data is not old
                    if timing == "during":
                        await send()
            finally:
                resume.set()
            await hass.async_block_till_done()
        if timing == "after":
            await send()
        await hass.async_block_till_done()
        await _advance(hass, freezer, 70)
        mqtt_mock.async_publish.reset_mock()
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "windows": []}
        )
        await hass.async_block_till_done()
        await _advance(hass, freezer, 20)
        expected = [
            (f"{TOPICS[i]}/set/{field}", "on")
            for i in (0, 1)
            if i != which or timing == "control"
        ]
        assert sorted(_sent(mqtt_mock)) == sorted(expected)
