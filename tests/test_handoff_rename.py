"""Registry changes while the same E1 is confirming an automatic detector command."""

import pytest

from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _state
from tests.test_window_detection import FIELD, _issue, _managed, _sent, _store


@pytest.mark.parametrize("release", ["last_contact", "ignore"])
@pytest.mark.parametrize(
    "move", ["none", "switch", "climate", "select", "number", "save"]
)
@pytest.mark.parametrize("stage", ["off", "on"])
async def test_handoff_rename(
    hass, mqtt_mock, freezer, entity_registry, release, move, stage
):
    entry, switch = await _managed(hass, mqtt_mock, freezer, ack=False)
    key = entry.entry_id
    climate = next(iter(entry.runtime_data.controllers))
    controller = entry.runtime_data.controllers[climate]
    topic = f"{TOPICS[0]}/set/{FIELD}"
    allowed = [(topic, "off")]

    async def change():
        nonlocal switch, climate
        if move == "none":
            return
        if move == "save":
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "fallback_delay": 9}
            )
            await hass.async_block_till_done()
            return
        original = {
            "climate": climate,
            "switch": switch,
            "select": controller.feed.select,
            "number": controller.feed.number,
        }[move]
        new_id = f"{move}.renamed"
        old = entity_registry.async_get(original)
        entity_registry.async_update_entity(original, new_entity_id=new_id)
        await hass.async_block_till_done()
        current = entity_registry.async_get(new_id)
        assert (old.id, old.unique_id, old.device_id) == (
            current.id,
            current.unique_id,
            current.device_id,
        )
        assert hass.states.get(new_id) is not None
        if move != "number":
            assert hass.states.get(new_id).state not in ("unknown", "unavailable")
        if move == "switch":
            switch = new_id
        if move == "climate":
            climate = new_id

    try:
        await _advance(hass, freezer, 2)
        if stage == "off":
            await change()
        await _advance(hass, freezer, 3)
        await _state(hass, 0, FIELD, "off")
        assert hass.states.is_state(switch, "off")
        assert _sent(mqtt_mock) == allowed
        stored = await _store(hass, key).async_load()
        await _advance(hass, freezer, 40)
        changes = (
            {"windows": []}
            if release == "last_contact"
            else {"protection": {"members": {entry.unique_id: {FIELD: "ignore"}}}}
        )
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **changes}
        )
        await hass.async_block_till_done()
        if stage == "on":
            await _advance(hass, freezer, 2)
            await change()
        allowed.append((topic, "on"))
        assert _sent(mqtt_mock) == allowed, ("did not restore detector", stored)
        await _advance(hass, freezer, 4)
        await _state(hass, 0, FIELD, "on")
        assert hass.states.is_state(switch, "on")
        await _advance(hass, freezer, 12)
        await _advance(hass, freezer, 70)
        assert _sent(mqtt_mock) == allowed
        assert not _issue(hass, key), ("false detector warning", climate, switch)
    finally:
        await hass.config_entries.async_unload(key)
