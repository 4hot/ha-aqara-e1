"""Preserve authorized, confirmed user edits during an E1 recovery window."""

import pytest
from homeassistant.const import EntityCategory
from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import label_registry

from custom_components.aqara_e1.recovery import recovery_store
from custom_components.aqara_e1.schedule import native_switch
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_recovery_settings import (
    _controller,
    _discover,
    _room,
    _state,
    _status,
    _writes,
)


async def _reconnect(hass, freezer, entry):
    entry.runtime_data._connection(False)
    entry.runtime_data._connection(True)
    await _advance(hass, freezer, 2)


def _commands(mqtt_mock, field):
    return [v for topic, v in _writes(mqtt_mock) if topic == f"{TOPICS[0]}/set/{field}"]


async def _saved(hass, entry, field):
    data = await recovery_store(hass, _controller(entry).key).async_load()
    return data[field]


@pytest.mark.parametrize("field", ["child_lock", "valve_detection", "window_detection"])
# Device/all also addresses the room schedule. Use OFF for these two targets
# since a room with no heating intervals must reject turning its schedule on.
@pytest.mark.parametrize(
    ("target", "value"),
    [
        ("direct", "on"),
        ("direct", "off"),
        ("label", "on"),
        ("label", "off"),
        ("config_label", "on"),
        ("config_label", "off"),
        ("device", "off"),
        ("all", "off"),
    ],
)
async def test_remember_selected_switch(
    hass, hass_admin_user, mqtt_mock, freezer, entity_registry, field, target, value
):
    """The selected E1 must keep the new value and never send the old one back."""
    before = "off" if value == "on" else "on"
    async with _room(hass, mqtt_mock, {field: "remember"}) as entry:
        name = await _discover(hass, 0, field, before)
        label = label_registry.async_get(hass).async_create("selected").label_id
        entity_registry.async_update_entity(
            name,
            labels={label},
            entity_category=EntityCategory.CONFIG if target == "config_label" else None,
        )
        await hass.async_block_till_done()
        device = entity_registry.async_get(name).device_id
        selection = {
            "direct": {"entity_id": name},
            "label": {"label_id": label},
            "config_label": {"label_id": label},
            "device": {"device_id": device},
            "all": {"entity_id": "all"},
        }[target]
        await _reconnect(hass, freezer, entry)
        await hass.services.async_call(
            "switch",
            f"turn_{value}",
            target=selection,
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        await hass.async_block_till_done()
        assert _commands(mqtt_mock, field) == [value]
        assert await _saved(hass, entry, field) == before
        await _state(hass, 0, field, value)
        await _advance(hass, freezer, 35)
        assert _commands(mqtt_mock, field) == [value]
        assert await _saved(hass, entry, field) == value
        assert _status(entry)["status"] == "ok"


@pytest.mark.parametrize("case", ["config", "denied", "unrelated", "missing_ack"])
async def test_unconfirmed_edit_does_not_replace_memory(
    hass,
    hass_admin_user,
    hass_read_only_user,
    mqtt_mock,
    freezer,
    entity_registry,
    case,
):
    """Only the actual recipient of an accepted command can confirm a new setting."""
    field = "child_lock"
    async with _room(hass, mqtt_mock) as entry:
        name = await _discover(hass, 0, field, "on")
        label = label_registry.async_get(hass).async_create("lock").label_id
        if case != "unrelated":
            entity_registry.async_update_entity(
                name,
                labels={label},
                entity_category=EntityCategory.CONFIG if case == "config" else None,
            )
        await _reconnect(hass, freezer, entry)
        target = {"label_id": label}
        if case == "config":
            target = {"device_id": entity_registry.async_get(name).device_id}
        user = hass_read_only_user if case == "denied" else hass_admin_user
        call = hass.services.async_call(
            "switch",
            "turn_off",
            target=target,
            context=Context(user_id=user.id),
            blocking=True,
        )
        if case == "denied":
            with pytest.raises(Unauthorized):
                await call
        else:
            await call
        if case == "missing_ack":
            assert _commands(mqtt_mock, field) == ["off"]
        else:
            assert not _commands(mqtt_mock, field)
            # A reset report just happens to match the rejected or unrelated OFF.
            await _state(hass, 0, field, "off")
        await _advance(hass, freezer, 35)
        assert await _saved(hass, entry, field) == "on"
        assert _commands(mqtt_mock, field) == (
            ["off"] if case == "missing_ack" else ["on"]
        )


async def test_remember_native_toggle(
    hass, hass_admin_user, mqtt_mock, freezer, entity_registry
):
    """When the room schedule is inactive the user can edit the E1's own schedule."""
    async with _room(hass, mqtt_mock, {"schedule": "remember"}) as entry:
        name = native_switch(hass, CLIMATES[0])
        label = label_registry.async_get(hass).async_create("schedule").label_id
        entity_registry.async_update_entity(name, labels={label})
        await _reconnect(hass, freezer, entry)
        await hass.services.async_call(
            "switch",
            "toggle",
            target={"label_id": label},
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        assert _commands(mqtt_mock, "schedule") == ["true"]
        await _report(hass, "external", schedule=True)
        await _advance(hass, freezer, 35)
        assert _commands(mqtt_mock, "schedule") == ["true"]
        assert await _saved(hass, entry, "schedule") == "on"
