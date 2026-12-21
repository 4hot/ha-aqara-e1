"""Verify per-valve native Schedule handoff through HA, WebSocket and MQTT."""

import asyncio
import json

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.aqara_e1 import schedule
from tests.ha import async_fire_mqtt_message
from tests.test_mqtt import TOPIC, _commands, _report, _setup_room
from tests.test_panel import _call, _command, _week

TOPICS = (TOPIC, TOPIC + "2")
CLIMATES = ("climate.radiator", "climate.radiator2")


def _reply(hass, index, enabled):
    """Reply without blocking the WebSocket request that is waiting for us."""
    async_fire_mqtt_message(
        hass,
        TOPICS[index],
        json.dumps(
            {
                "sensor": "external",
                "system_mode": "heat",
                "preset": "manual",
                "occupied_heating_setpoint": 23.5,
                "local_temperature": 23.8,
                "away_preset_temperature": 5,
                "schedule": enabled,
            }
        ),
    )


def _writes(mqtt_mock):
    return [
        (topic.removesuffix("/set/schedule"), value)
        for topic, value, *_ in _commands(mqtt_mock)
        if topic.endswith("/set/schedule")
    ]


@pytest.fixture
async def pair(hass, hass_ws_client, mqtt_mock, monkeypatch):
    """Both E1s start on their own schedules, with room control off."""
    monkeypatch.setattr(schedule, "_CONFIRM_SECONDS", 0.4)
    entry = await _setup_room(hass, mqtt_mock, initial_target=23.5)
    for topic in TOPICS:
        await _report(hass, "external", topic=topic, target=23.5, schedule=True)
    ws = await hass_ws_client()
    before = (await _call(ws, entry))["result"]
    assert [m["native"] for m in before["members"]] == [True, True]
    assert not before["schedule"]["enabled"]
    mqtt_mock.async_publish.reset_mock()
    yield entry, ws, before["version"]
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "confirm", [(0,), (1,), (0, 1)], ids=["first-only", "second-only", "both"]
)
async def test_partial_schedule(hass, pair, mqtt_mock, confirm):
    """The three v0.5.9 reproductions must leave no confirmed valve unscheduled."""
    entry, ws, version = pair
    await ws.send_json_auto_id(_command(entry, version=version, schedule=_week()))
    async with asyncio.timeout(3):
        while len(_writes(mqtt_mock)) < 2:
            await asyncio.sleep(0.005)
    assert sorted(_writes(mqtt_mock)) == [(topic, "false") for topic in TOPICS]
    for index in confirm:
        _reply(hass, index, False)
    if len(confirm) == 1:
        index = confirm[0]
        async with asyncio.timeout(3):
            while len(_writes(mqtt_mock)) < 3:
                await asyncio.sleep(0.005)
        assert _writes(mqtt_mock)[2] == (TOPICS[index], "true")
        _reply(hass, index, True)

    reply = await ws.receive_json()
    after = (await _call(ws, entry))["result"]
    if len(confirm) == 1:
        assert reply["error"]["code"] == "native_active"
        assert reply["error"]["members"] == {
            CLIMATES[index]: "restored",
            CLIMATES[1 - index]: "unconfirmed",
        }
        assert after["version"] == version
        assert after["schedule"] == schedule.empty_schedule()
        assert [m["native"] for m in after["members"]] == [True, True]
        assert len(_writes(mqtt_mock)) == 3
    else:
        assert reply["success"]
        assert after["schedule"] == _week()
        assert [m["native"] for m in after["members"]] == [False, False]
        assert len(_writes(mqtt_mock)) == 2
    assert not any("schedule_settings" in c[0] for c in _commands(mqtt_mock))


async def test_rollback_never_enables_initially_off(hass, pair, mqtt_mock):
    entry, ws, version = pair
    await _report(hass, "external", topic=TOPICS[0], target=23.5, schedule=False)
    reply = await _call(ws, entry, version=version, schedule=_week())
    assert reply["error"]["members"] == {
        CLIMATES[0]: "unchanged",
        CLIMATES[1]: "unconfirmed",
    }
    assert _writes(mqtt_mock) == [(TOPICS[1], "false")]


@pytest.mark.parametrize(
    ("entity", "value", "attrs"),
    [
        (CLIMATES[0], "unavailable", {}),
        ("switch.radiator", "on", {"restored": True}),
        ("switch.radiator", "on", {"assumed_state": True}),
    ],
)
async def test_preflight_names_unverified_member(
    hass, pair, mqtt_mock, entity, value, attrs
):
    entry, ws, version = pair
    hass.states.async_set(entity, value, attrs)
    reply = await _call(ws, entry, version=version, schedule=_week())
    assert reply["error"]["code"] == "unavailable"
    assert reply["error"]["members"] == {CLIMATES[0]: "unavailable"}
    assert not _writes(mqtt_mock)


@pytest.mark.parametrize("event", ["no_ack", "manual", "offline", "replaced"])
async def test_rollback_guards(hass, pair, mqtt_mock, entity_registry, event):
    entry, ws, version = pair

    async def send(topic, payload, *args, **kwargs):
        if topic == f"{TOPIC}/set/schedule" and payload == "false":
            _reply(hass, 0, False)

    mqtt_mock.async_publish.side_effect = send
    await ws.send_json_auto_id(_command(entry, version=version, schedule=_week()))
    async with asyncio.timeout(3):
        while schedule.native_state(hass, CLIMATES[0]) is not False:
            await asyncio.sleep(0.005)
    if event == "manual":
        _reply(hass, 0, True)
        _reply(hass, 0, False)
    elif event == "offline":
        hass.states.async_set("switch.radiator", "unavailable")
    elif event == "replaced":
        entity_registry.async_update_entity(
            "switch.radiator", new_unique_id="foreign_switch_schedule_zigbee2mqtt"
        )
    reply = await ws.receive_json()
    status = {
        "no_ack": "restore_failed",
        "manual": "changed",
        "offline": "unavailable",
        "replaced": "unavailable",
    }[event]
    assert reply["error"]["members"][CLIMATES[0]] == status
    assert _writes(mqtt_mock)[2:] == ([(TOPIC, "true")] if event == "no_ack" else [])
    assert "schedule" not in entry.options


async def test_rollback_on_config_conflict(hass, pair, mqtt_mock):
    entry, ws, version = pair

    async def send(topic, payload, *args, **kwargs):
        if not topic.endswith("/set/schedule"):
            return
        if topic == f"{TOPIC}/set/schedule" and payload == "false":
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "schedule": _week(False)}
            )
        index = TOPICS.index(topic.removesuffix("/set/schedule"))
        _reply(hass, index, payload == "true")

    mqtt_mock.async_publish.side_effect = send
    reply = await _call(ws, entry, version=version, schedule=_week())
    assert reply["error"]["code"] == "conflict"
    assert reply["error"]["members"] == dict.fromkeys(CLIMATES, "restored")
    assert entry.options["schedule"] == _week(False)
    assert sorted(_writes(mqtt_mock)[2:]) == [(topic, "true") for topic in TOPICS]


async def test_rollback_on_service_error(hass, pair, mqtt_mock, monkeypatch):
    entry, ws, version = pair
    registry = type(hass.services)
    call = registry.async_call

    async def fail_partial(self, domain, service, *args, **kwargs):
        if (domain, service) == ("switch", "turn_off"):
            _reply(hass, 0, False)
            raise HomeAssistantError("Second switch not reachable")
        if (domain, service) == ("switch", "turn_on"):
            _reply(hass, 0, True)
        return await call(self, domain, service, *args, **kwargs)

    monkeypatch.setattr(registry, "async_call", fail_partial)
    reply = await _call(ws, entry, version=version, schedule=_week())
    assert reply["error"]["code"] == "unavailable"
    assert reply["error"]["members"][CLIMATES[0]] == "restored"
    assert _writes(mqtt_mock) == [(TOPIC, "true")]
    assert "schedule" not in entry.options
