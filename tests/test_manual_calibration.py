"""Exercise the wrench's status and signed-in manual action via HA and MQTT."""

import asyncio

import pytest

from tests.test_calibration_safety import _button, _diagnostics, _status
from tests.test_confirm_calibration import request
from tests.test_mqtt import _advance, _commands
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_recovery_settings import _room
from tests.test_switch import _members


@pytest.mark.parametrize(
    ("index", "feature"), [(0, "button_calibrate"), (1, "calibrate")]
)
async def test_manual_calibration_of_healthy_valve(
    hass,
    hass_ws_client,
    hass_read_only_access_token,
    mqtt_mock,
    entity_registry,
    index,
    feature,
):
    """Mount confirmation, requester and target must all match the chosen E1."""
    async with _room(hass, mqtt_mock) as entry:
        ws = await hass_ws_client()
        readonly = await hass_ws_client(access_token=hass_read_only_access_token)
        for i in range(2):
            await _status(hass, _diagnostics(hass, entity_registry, i), setup=False)
            await _button(hass, i, feature)
        member = _members(hass, entity_registry, entry)[CLIMATES[index]]
        assert member["health"] == "ok"
        assert member["calibration_state"] == "on"
        assert member["calibration_button"] == f"button.valve_{index}_service"
        assert hass.states.is_state(member["calibration_button"], "unknown")
        rev = member["calibration_revision"]
        assert not (await request(readonly, entry, index, rev))["success"]
        assert not (await request(ws, entry, index, rev, mounted=False))["success"]
        assert not (await request(ws, entry, 1 - index, rev))["success"]
        assert not _commands(mqtt_mock)
        assert (await request(ws, entry, index, rev))["success"]
        await hass.async_block_till_done()
        assert (
            "calibration_revision"
            not in _members(hass, entity_registry, entry)[CLIMATES[index]]
        )
        assert not (await request(ws, entry, index, rev))["success"]
        assert _commands(mqtt_mock) == [
            (f"{TOPICS[index]}/set/calibrate", "START", 0, False)
        ]


@pytest.mark.parametrize(
    ("key", "value", "attrs", "status"),
    [
        ("calibrated", "unknown", {}, "unknown"),
        ("calibrated", "unavailable", {}, "unavailable"),
        ("calibrated", "on", {"restored": True}, "unknown"),
        ("calibrated", "off", {"assumed_state": True}, "unknown"),
        ("calibrated", None, {}, "missing"),
        ("setup", "on", {}, "on"),
        ("setup", "unknown", {}, "on"),
        ("setup", "off", {"assumed_state": True}, "on"),
        ("setup", None, {}, "on"),
        ("valve_alarm", "on", {}, "on"),
        ("valve_alarm", "unavailable", {}, "on"),
        ("valve_alarm", "off", {"restored": True}, "on"),
        ("valve_alarm", None, {}, "on"),
        ("button", "unavailable", {}, "on"),
        ("button", "unknown", {"restored": True}, "on"),
        ("button", None, {}, "on"),
    ],
)
async def test_live_diagnostics_required_for_recalibration(
    hass, hass_ws_client, mqtt_mock, entity_registry, key, value, attrs, status
):
    """An old open confirmation cannot start a cycle after losing evidence."""
    async with _room(hass, mqtt_mock) as entry:
        ws = await hass_ws_client()
        entities = _diagnostics(hass, entity_registry, 0)
        await _status(hass, entities, setup=False)
        entities["button"] = await _button(hass, 0)
        rev = _members(hass, entity_registry, entry)[CLIMATES[0]][
            "calibration_revision"
        ]
        if value is None:
            entity_registry.async_remove(entities[key])
        else:
            hass.states.async_set(entities[key], value, attrs)
        await hass.async_block_till_done()
        member = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert member["calibration_state"] == status
        assert "calibration_revision" not in member
        if key == "button" and value is None:
            assert "calibration_button" not in member
            # Removing the MQTT entity clears its retained discovery config.
            assert all(
                topic.endswith("/config") and not payload
                for topic, payload, *_ in _commands(mqtt_mock)
            )
            mqtt_mock.async_publish.reset_mock()
        assert not (await request(ws, entry, 0, rev))["success"]
        assert not _commands(mqtt_mock)


@pytest.mark.parametrize("policy", ["indicator", "notify"])
async def test_status_only_calibration_policy(hass, mqtt_mock, entity_registry, policy):
    async with _room(hass, mqtt_mock, {"calibration": policy}) as entry:
        button = await _button(hass, 0)
        diagnostics = _diagnostics(hass, entity_registry, 0)
        for setup, status in ((False, "on"), (True, "off")):
            await _status(hass, diagnostics, setup=setup)
            member = _members(hass, entity_registry, entry)[CLIMATES[0]]
            assert member["calibration_state"] == status
            assert member["calibration_button"] == button
            assert "calibration_revision" not in member
        assert not _commands(mqtt_mock)


async def test_lost_calibration_invalidates_healthy_confirmation(
    hass, hass_ws_client, mqtt_mock, entity_registry, freezer
):
    """A later incident requires fresh consent even where the target stays the same."""
    async with _room(hass, mqtt_mock) as entry:
        ws = await hass_ws_client()
        await _button(hass, 0)
        diagnostics = _diagnostics(hass, entity_registry, 0)
        await _status(hass, diagnostics, setup=False)
        rev = _members(hass, entity_registry, entry)[CLIMATES[0]][
            "calibration_revision"
        ]
        hass.states.async_set(diagnostics["calibrated"], "off")
        await hass.async_block_till_done()
        current = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert current["calibration_state"] == "off"
        assert current["calibration_revision"] != rev
        assert not (await request(ws, entry, 0, rev))["success"]
        await _advance(hass, freezer, 1)
        await _status(hass, diagnostics, setup=False)
        assert (
            "calibration_revision"
            not in _members(hass, entity_registry, entry)[CLIMATES[0]]
        )
        await _advance(hass, freezer, 31)
        current = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert current["calibration_revision"] != rev
        assert not (await request(ws, entry, 0, rev))["success"]
        assert not _commands(mqtt_mock)


async def test_muted_alert_preserves_manual_confirmation(
    hass, hass_ws_client, mqtt_mock, entity_registry
):
    """Muting a red wrench cannot send a command or hide the real state."""
    async with _room(hass, mqtt_mock, calibration_alerts=False) as entry:
        ws = await hass_ws_client()
        await _button(hass, 0)
        diagnostics = _diagnostics(hass, entity_registry, 0)
        await _status(hass, diagnostics, setup=False)
        hass.states.async_set(diagnostics["calibrated"], "off")
        await hass.async_block_till_done()
        member = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert member["calibration_state"] == "off"
        assert member["health"] != "attention"
        assert not _commands(mqtt_mock)
        assert (await request(ws, entry, 0, member["calibration_revision"]))["success"]
        await hass.async_block_till_done()
        assert _commands(mqtt_mock) == [
            (f"{TOPICS[0]}/set/calibrate", "START", 0, False)
        ]


async def test_renamed_button_needs_new_confirmation(
    hass, hass_ws_client, mqtt_mock, entity_registry
):
    """The actual MQTT button can have a customized name, never guess from climate."""
    async with _room(hass, mqtt_mock) as entry:
        ws = await hass_ws_client()
        original = await _button(hass, 0)
        await _status(hass, _diagnostics(hass, entity_registry, 0), setup=False)
        rev = _members(hass, entity_registry, entry)[CLIMATES[0]][
            "calibration_revision"
        ]
        moved = "button.new_calibration_name"
        entity_registry.async_update_entity(original, new_entity_id=moved)
        await hass.async_block_till_done()
        member = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert member["calibration_button"] == moved
        assert member["calibration_revision"] != rev
        assert not (await request(ws, entry, 0, rev))["success"]
        assert not _commands(mqtt_mock)
        assert (await request(ws, entry, 0, member["calibration_revision"]))["success"]
        await hass.async_block_till_done()
        assert _commands(mqtt_mock) == [
            (f"{TOPICS[0]}/set/calibrate", "START", 0, False)
        ]


async def test_two_confirmations_only_start_one_cycle(
    hass, hass_ws_client, mqtt_mock, entity_registry, freezer
):
    """Two admin clients can open the same dialog before the E1 receives a press."""
    async with _room(hass, mqtt_mock) as entry:
        first, second = await hass_ws_client(), await hass_ws_client()
        await _button(hass, 0)
        await _status(hass, _diagnostics(hass, entity_registry, 0), setup=False)
        revision = _members(hass, entity_registry, entry)[CLIMATES[0]][
            "calibration_revision"
        ]
        replies = await asyncio.gather(
            request(first, entry, 0, revision),
            request(second, entry, 0, revision),
        )
        assert sum(reply["success"] for reply in replies) == 1
        await _advance(hass, freezer, 31)
        current = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert current["calibration_revision"] != revision
        assert not (await request(first, entry, 0, revision))["success"]
        assert _commands(mqtt_mock) == [
            (f"{TOPICS[0]}/set/calibrate", "START", 0, False)
        ]
