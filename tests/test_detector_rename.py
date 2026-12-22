"""One real HA registry move must not make a confirmed restoration look missing."""

import pytest

from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _state
from tests.test_window_detection import FIELD, _issue, _managed, _sent


@pytest.mark.parametrize("which", ["last_contact", "ignore"])
@pytest.mark.parametrize("timing", ["control", "before_release", "during", "after"])
async def test_detector_rename(
    hass, mqtt_mock, freezer, entity_registry, which, timing
):
    entry, name = await _managed(hass, mqtt_mock, freezer)
    old = entity_registry.async_get(name)

    async def rename():
        nonlocal name
        entity_registry.async_update_entity(
            name, new_entity_id="switch.renamed_detector"
        )
        name = "switch.renamed_detector"
        await hass.async_block_till_done()
        current = entity_registry.async_get(name)
        assert (old.id, old.unique_id, old.device_id) == (
            current.id,
            current.unique_id,
            current.device_id,
        )

    try:
        if timing == "before_release":
            await rename()
        changes = (
            {"windows": []}
            if which == "last_contact"
            else {"protection": {"members": {entry.unique_id: {FIELD: "ignore"}}}}
        )
        mqtt_mock.async_publish.reset_mock()
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **changes}
        )
        await hass.async_block_till_done()
        assert _sent(mqtt_mock) == [(f"{TOPICS[0]}/set/{FIELD}", "on")]
        await _advance(hass, freezer, 2)
        if timing == "during":
            await rename()
        await _advance(hass, freezer, 5)
        await _state(hass, 0, FIELD, "on")
        assert hass.states.is_state(name, "on")
        if timing == "after":
            await rename()
        await _advance(hass, freezer, 10)
        await _advance(hass, freezer, 70)
        assert _sent(mqtt_mock) == [(f"{TOPICS[0]}/set/{FIELD}", "on")]
        assert not _issue(hass, entry.entry_id)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
