"""Only a fresh, explicit admin confirmation can move a single E1 motor."""

import pytest

from custom_components.aqara_e1.const import DOMAIN
from tests.test_calibration_safety import _button, _diagnostics, _status
from tests.test_mqtt import _commands, _setup_room
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_switch import _members


async def request(ws, entry, index, revision, mounted=True):
    await ws.send_json_auto_id(
        {
            "type": f"{DOMAIN}/calibrate",
            "entry_id": entry.entry_id,
            "climate": CLIMATES[index],
            "revision": revision,
            "mounted": mounted,
        }
    )
    return await ws.receive_json()


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("feature", ["calibrate", "button_calibrate"])
async def test_card_calibrate_one_valve_only(
    hass,
    hass_ws_client,
    hass_read_only_access_token,
    mqtt_mock,
    entity_registry,
    index,
    feature,
):
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    try:
        valve = CLIMATES[index]
        ws = await hass_ws_client()
        readonly = await hass_ws_client(access_token=hass_read_only_access_token)
        await _button(hass, index, feature)
        diagnostics = _diagnostics(hass, entity_registry, index)
        await _status(hass, diagnostics, setup=True)
        members = _members(hass, entity_registry, entry)
        assert members[valve]["health"] == "attention"
        assert members[CLIMATES[1 - index]]["health"] == "ok"
        rev = members[valve]["calibration_revision"]
        mqtt_mock.async_publish.reset_mock()
        assert (await request(readonly, entry, index, rev))["error"][
            "code"
        ] == "unauthorized"
        assert not (await request(ws, entry, index, rev, False))["success"]
        assert not (await request(ws, entry, 1 - index, rev))["success"]
        assert not (await request(ws, entry, index, "expired"))["success"]
        assert not _commands(mqtt_mock)
        response = await request(ws, entry, index, rev)
        assert response["success"], response
        assert not (await request(ws, entry, index, rev))["success"]
        await hass.async_block_till_done()
        assert _commands(mqtt_mock) == [
            (f"{TOPICS[index]}/set/calibrate", "START", 0, False)
        ]
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "case",
    [
        "alarm",
        "unlinked_alarm",
        "recovered",
        "unavailable",
        "removed",
        "notify",
        "indicator",
    ],
)
async def test_stale_confirmation_blocked(
    hass, hass_ws_client, mqtt_mock, entity_registry, case
):
    entry = await _setup_room(hass, mqtt_mock)
    try:
        ws = await hass_ws_client()
        button = await _button(hass, 0)
        diagnostics = _diagnostics(hass, entity_registry, 0)
        await _status(hass, diagnostics, setup=False)
        hass.states.async_set(diagnostics["calibrated"], "off")
        await hass.async_block_till_done()
        member = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert member["health_reason"] == "uncalibrated"
        rev = member["calibration_revision"]
        if case == "alarm":
            await _status(hass, diagnostics, setup=True, alarm=True)
        elif case == "unlinked_alarm":
            entity_registry.async_remove(diagnostics["valve_alarm"])
        elif case == "recovered":
            await _status(hass, diagnostics, setup=False)
        elif case == "unavailable":
            hass.states.async_set(button, "unavailable")
        elif case == "removed":
            entity_registry.async_remove(button)
        else:
            policy = {"members": {entry.unique_id: {"calibration": case}}}
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "protection": policy}
            )
        await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        assert not (await request(ws, entry, 0, rev))["success"]
        assert not _commands(mqtt_mock)
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("value", "attributes", "allowed"),
    [
        ("off", {"restored": True}, False),
        ("off", {"assumed_state": True}, False),
        ("off", {}, True),
        ("on", {}, False),
        ("unavailable", {}, False),
        ("unknown", {}, False),
        (None, {}, False),
    ],
)
async def test_alarm_before_confirm(
    hass, hass_ws_client, mqtt_mock, entity_registry, value, attributes, allowed
):
    """Check both the card permission and a direct request with a previous revision."""
    entry = await _setup_room(hass, mqtt_mock)
    try:
        ws = await hass_ws_client()
        await _button(hass, 0)
        diagnostics = _diagnostics(hass, entity_registry, 0)
        await _status(hass, diagnostics, setup=True)
        rev = _members(hass, entity_registry, entry)[CLIMATES[0]][
            "calibration_revision"
        ]
        alarm = diagnostics["valve_alarm"]
        if value is None:
            hass.states.async_remove(alarm)
        else:
            hass.states.async_set(alarm, value, attributes)
        await hass.async_block_till_done()
        current = _members(hass, entity_registry, entry)[CLIMATES[0]]
        assert ("calibration_revision" in current) is allowed
        mqtt_mock.async_publish.reset_mock()
        response = await request(ws, entry, 0, rev)
        await hass.async_block_till_done()
        assert response["success"] is allowed
        assert _commands(mqtt_mock) == (
            [(f"{TOPICS[0]}/set/calibrate", "START", 0, False)] if allowed else []
        )
        if value == "off" and not allowed:
            hass.states.async_set(alarm, "off")
            await hass.async_block_till_done()
            assert _members(hass, entity_registry, entry)[CLIMATES[0]].get(
                "calibration_revision"
            )
            assert not _commands(mqtt_mock)
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)
