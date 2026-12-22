"""Verify the per-valve switches and Lovelace bindings against HA's registry."""

from homeassistant.helpers.entity_registry import (
    RegistryEntryDisabler,
    async_entries_for_config_entry,
)

from custom_components.aqara_e1.const import DOMAIN
from tests.test_mqtt import TOPIC, _commands, _respond, _setup_room
from tests.test_panel import _week
from tests.test_switch import _members, _switch

FIRST = "climate.radiator"
SECOND = "climate.radiator2"

# Home Assistant entity IDs are user-editable. Zigbee2MQTT includes "switch_"
# in the discovery unique ID for writable binary fields, but not for sensors.
SIBLINGS = {
    "battery": ("sensor", "battery"),
    "local_temperature": ("sensor", "local_temperature"),
    "child_lock": ("switch", "switch_child_lock"),
    "window_detection": ("switch", "switch_window_detection"),
    "valve_detection": ("switch", "switch_valve_detection"),
    "window_open": ("binary_sensor", "window_open"),
    "valve_alarm": ("binary_sensor", "valve_alarm"),
    "setup": ("binary_sensor", "setup"),
    "calibrated": ("binary_sensor", "calibrated"),
}
IGNORED = {
    "local_temperature",
    "window_detection",
    "window_open",
    "setup",
    "calibrated",
}


def _register(hass, registry, climate, field, name, *, owner=None, disabled=False):
    """Create an optional MQTT sibling with an unrelated, customized entity ID."""
    thermostat = registry.async_get(climate)
    prefix, _, suffix = thermostat.unique_id.partition("_climate_")
    domain, key = SIBLINGS[field]
    return registry.async_get_or_create(
        domain,
        "mqtt",
        f"{prefix}_{key}_{suffix}",
        device_id=registry.async_get(owner or climate).device_id,
        config_entry=hass.config_entries.async_get_entry(thermostat.config_entry_id),
        suggested_object_id=name,
        disabled_by=RegistryEntryDisabler.USER if disabled else None,
    ).entity_id


def _switch_id(registry, entry, climate):
    key = entry.runtime_data.controllers[climate].key
    entity_id = registry.async_get_entity_id("switch", DOMAIN, f"{key}_schedule")
    assert entity_id
    return entity_id


def _attributes(hass, registry, entry, climate=FIRST):
    entity_id = _switch_id(registry, entry, climate)
    assert hass.states.is_state(entity_id, "off")
    return hass.states.get(entity_id).attributes


async def test_card_switch_on_each_valve(hass, mqtt_mock, entity_registry):
    """Each E1 advertises its own controls and only the size of the room."""
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=False)
    registry = entity_registry
    expected = {}
    for climate, side in ((FIRST, "left"), (SECOND, "right")):
        expected[climate] = {
            field: _register(hass, registry, climate, field, f"{side}_{i}")
            for i, field in enumerate(SIBLINGS)
        }
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    switches = {
        item.entity_id
        for item in async_entries_for_config_entry(registry, entry.entry_id)
        if item.domain == "switch"
    }
    assert len(switches) == 2
    for climate, controls in expected.items():
        switch = _switch_id(registry, entry, climate)
        assert switch in switches
        device_id = registry.async_get(climate).device_id
        assert device_id and registry.async_get(switch).device_id == device_id
        attrs = _attributes(hass, registry, entry, climate)
        assert attrs["climate_entity"] == climate
        assert attrs["aqara_e1"] is True
        assert attrs["entry_id"] == entry.entry_id
        assert attrs["has_intervals"] is False
        assert attrs["can_enable"] is True
        assert attrs["sync_temperature"] is True
        assert attrs["sync_mode"] is False
        assert "windows" not in attrs
        assert attrs["member_count"] == 2
        assert set(attrs["members"]) == {climate}
        member = attrs["members"][climate]
        other = SECOND if climate == FIRST else FIRST
        assert set(expected[other].values()).isdisjoint(member.values())
        assert member["phase"] == "disabled"
        assert member["sensor"] == climate.replace("climate.", "select.")
        # A dashboard must never treat Zigbee2MQTT's native schedule as ours.
        assert climate.replace("climate.", "switch.") not in member.values()
        # Ignore native window flags even on devices where HA exposes them.
        assert IGNORED.isdisjoint(member)
        for field in controls.keys() - IGNORED:
            assert member[field] == controls[field]
        key = entry.runtime_data.controllers[climate].key
        for field in ("mean", "ventilation"):
            sensor = registry.async_get_entity_id("sensor", DOMAIN, f"{key}_{field}")
            assert sensor and member[field] == sensor
            assert registry.async_get(sensor).device_id == device_id
            assert hass.states.get(sensor) is not None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_attach_customized_legacy_switch(hass, mqtt_mock, entity_registry):
    """Recreate a 0.5.0 registry with just the user's ungrouped room switch."""
    entry = await _setup_room(hass, mqtt_mock)
    registry = entity_registry
    primary = _switch_id(registry, entry, FIRST)
    peer = _switch_id(registry, entry, SECOND)
    assert await hass.config_entries.async_unload(entry.entry_id)
    registry.async_remove(peer)
    custom = "switch.my_weekly_plan"
    legacy = registry.async_update_entity(primary, new_entity_id=custom, device_id=None)
    assert legacy.device_id is None and legacy.unique_id == f"{entry.entry_id}_schedule"
    await hass.async_block_till_done()

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _switch_id(registry, entry, FIRST) == custom
    assert registry.async_get(custom).id == legacy.id
    assert registry.async_get(custom).device_id == registry.async_get(FIRST).device_id
    assert _attributes(hass, registry, entry)["climate_entity"] == FIRST
    assert _attributes(hass, registry, entry, SECOND)["climate_entity"] == SECOND
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_removed_peer_drops_only_its_integration_switch(
    hass, mqtt_mock, entity_registry
):
    """Removing a peer must preserve both its MQTT device and the primary switch."""
    entry = await _setup_room(hass, mqtt_mock)
    registry = entity_registry
    primary = _switch_id(registry, entry, FIRST)
    peer = _switch_id(registry, entry, SECOND)
    peer_uid = registry.async_get(peer).unique_id
    _respond(hass, mqtt_mock, channel=TOPIC + "2", preset="auto", target=19.5)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "extra_thermostats": []}
    )
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("switch", DOMAIN, peer_uid) is None
    assert hass.states.get(peer) is None
    assert registry.async_get(SECOND).platform == "mqtt"
    assert hass.states.is_state("switch.radiator2", "off")
    assert primary == _switch_id(registry, entry, FIRST)
    attrs = _attributes(hass, registry, entry)
    assert attrs["member_count"] == 1
    assert set(attrs["members"]) == {FIRST}
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_shared_schedule_from_either_device(
    hass, mqtt_mock, entity_registry, freezer
):
    """Both switches mirror the same plan, independently of thermostat sync."""
    freezer.move_to("2026-01-05 12:00:00+00:00")  # Monday, outside Wednesday's slots
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=False, sync_mode=False)
    primary = _switch_id(entity_registry, entry, FIRST)
    peer = _switch_id(entity_registry, entry, SECOND)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": _week(False)}
    )
    await hass.async_block_till_done()
    for switch in (primary, peer):
        assert hass.states.get(switch).attributes["has_intervals"] is True
        assert hass.states.is_state(switch, "off")
    for source in (peer, primary):
        for enabled in (True, False):
            await _switch(hass, source, enabled)
            assert entry.options["schedule"] == _week(enabled)
            for switch in (primary, peer):
                assert hass.states.is_state(switch, "on" if enabled else "off")
                assert hass.states.get(switch).attributes["has_intervals"] is True
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_skip_missing_disabled_and_cross_device_controls(
    hass, mqtt_mock, entity_registry
):
    """Even a matching discovery unique ID cannot authorize a different valve."""
    entry = await _setup_room(hass, mqtt_mock)
    registry = entity_registry
    _register(hass, registry, FIRST, "child_lock", "foreign", owner=SECOND)
    _register(hass, registry, FIRST, "battery", "hidden", disabled=True)
    proper = _register(hass, registry, SECOND, "child_lock", "proper")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    members = _members(hass, registry, entry)
    assert "child_lock" not in members[FIRST]
    assert "child_lock_ref" not in members[FIRST]
    assert members[SECOND]["child_lock"] == proper
    for member in members.values():
        assert "battery" not in member
        assert "valve_detection" not in member
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_card_tracks_registry_changes(hass, mqtt_mock, entity_registry):
    """A card must not keep writing to stale control IDs after an HA rename."""
    entry = await _setup_room(hass, mqtt_mock)
    registry = entity_registry
    lock = _register(hass, registry, SECOND, "child_lock", "old_name")
    valve = _register(hass, registry, FIRST, "valve_detection", "valve")
    await hass.async_block_till_done()
    before = _members(hass, registry, entry)
    assert before[SECOND]["child_lock"] == lock
    assert before[FIRST]["valve_detection"] == valve
    assert before[SECOND]["valve_ref"] != before[FIRST]["valve_ref"]
    assert before[SECOND]["child_lock_ref"] != before[FIRST]["valve_detection_ref"]
    registry.async_update_entity(lock, new_entity_id="switch.kids_room")
    registry.async_update_entity(valve, disabled_by=RegistryEntryDisabler.USER)
    registry.async_update_entity(
        before[SECOND]["ventilation"], new_entity_id="sensor.airing"
    )
    await hass.async_block_till_done()
    after = _members(hass, registry, entry)
    assert after[SECOND]["child_lock"] == "switch.kids_room"
    assert after[SECOND]["valve_ref"] == before[SECOND]["valve_ref"]
    assert after[SECOND]["child_lock_ref"] == before[SECOND]["child_lock_ref"]
    assert after[SECOND]["ventilation"] == "sensor.airing"
    assert "valve_detection" not in after[FIRST]
    assert "valve_detection_ref" not in after[FIRST]
    # HA restores the same registry entry on rediscovery of a known UID.
    # Retire this UID first so another entry can reuse the display name.
    registry.async_update_entity("switch.kids_room", new_unique_id="retired_lock")
    registry.async_remove("switch.kids_room")
    await hass.async_block_till_done()
    assert "child_lock" not in _members(hass, registry, entry)[SECOND]
    assert "child_lock_ref" not in _members(hass, registry, entry)[SECOND]
    replacement = _register(hass, registry, SECOND, "child_lock", "kids_room")
    await hass.async_block_till_done()
    current = _members(hass, registry, entry)[SECOND]
    assert current["child_lock"] == replacement == "switch.kids_room"
    assert current["child_lock_ref"] != before[SECOND]["child_lock_ref"]
    assert current["valve_ref"] == before[SECOND]["valve_ref"]
    assert await hass.config_entries.async_unload(entry.entry_id)
