"""Preserve a user's OFF command when automatic window detection control ends."""

import pytest
from homeassistant.const import EntityCategory
from homeassistant.core import Context
from homeassistant.helpers import label_registry

from custom_components.aqara_e1.window_detection import FIELD
from tests.test_disable import _disable
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_window_detection import _answers, _issue, _managed, _sent


@pytest.mark.parametrize("exit_by", ["disable", "last_contact", "ignore"])
@pytest.mark.parametrize("kind", ["entity_id", "device_id", "all", "label_id"])
@pytest.mark.parametrize(
    "category", [None, EntityCategory.CONFIG], ids=["normal", "config"]
)
async def test_manual_off_dispatch(
    hass, hass_admin_user, mqtt_mock, freezer, entity_registry, kind, exit_by, category
):
    """Only an OFF that reached this detector should prevent restoring ON."""
    entry, name = await _managed(hass, mqtt_mock, freezer)
    label_id = label_registry.async_get(hass).async_create("detector").label_id
    entity_registry.async_update_entity(
        name, labels={label_id}, entity_category=category
    )
    await hass.async_block_till_done()
    switch = entity_registry.async_get(name)
    assert switch.entity_category == category
    assert switch.device_id
    target = {
        "entity_id": {"entity_id": name},
        "device_id": {"device_id": switch.device_id},
        "all": {"entity_id": "all"},
        "label_id": {"label_id": label_id},
    }[kind]

    # The detector already reports OFF. Check actual MQTT dispatch, not just state.
    _answers(hass, mqtt_mock)
    assert not _sent(mqtt_mock)
    await hass.services.async_call(
        "switch",
        "turn_off",
        target=target,
        blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    await hass.async_block_till_done()
    topic = f"{TOPICS[0]}/set/{FIELD}"
    # Core excludes config entities when expanding a device target.
    excluded = kind == "device_id" and category == EntityCategory.CONFIG
    assert _sent(mqtt_mock) == ([] if excluded else [(topic, "off")])
    assert hass.states.is_state(name, "off")

    mqtt_mock.async_publish.reset_mock()
    if exit_by == "disable":
        await _disable(hass, entry)
    else:
        changes = {
            "last_contact": {"windows": []},
            "ignore": {"protection": {"members": {entry.unique_id: {FIELD: "ignore"}}}},
        }
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **changes[exit_by]}
        )
        await hass.async_block_till_done()
    await _advance(hass, freezer, 90)
    after = _sent(mqtt_mock)
    state = hass.states.get(name).state
    if exit_by != "disable":
        assert await hass.config_entries.async_unload(entry.entry_id)
    assert after == ([(topic, "on")] if excluded else [])
    assert state == ("on" if excluded else "off")
    assert not _issue(hass, entry.entry_id)
