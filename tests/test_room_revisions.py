"""Only devices involved in a room edit can invalidate that edit."""

import pytest

from tests import test_mqtt as e1
from tests.test_panel import _week
from tests.test_room_api import _get, _save

PROBE = "sensor.study"
CONTACT = "binary_sensor.study"


def _add(hass, name):
    if name == PROBE:
        hass.states.async_set(name, "20", e1.TEMPERATURE)
    else:
        hass.states.async_set(name, "off")


@pytest.mark.parametrize("name", [CONTACT, PROBE])
@pytest.mark.parametrize("change", ["add", "remove", "reading", "owner"])
async def test_unrelated_device(
    hass, hass_ws_client, mqtt_mock, entity_registry, name, change
):
    """The picker can change while only the room fallback delay is edited."""
    entry = await e1._setup_room(hass, mqtt_mock)
    try:
        ws = await hass_ws_client()
        if change == "owner":
            entity_registry.async_get_or_create(
                name.split(".")[0], "test", "original", suggested_object_id="study"
            )
        if change != "add":
            _add(hass, name)
        await hass.async_block_till_done()
        draft = await _get(ws, entry.entry_id)
        draft["settings"]["fallback_delay"] = 12
        if change == "add":
            _add(hass, name)
        elif change == "remove":
            hass.states.async_remove(name)
        elif change == "reading":
            if name == PROBE:
                hass.states.async_set(name, "22", e1.TEMPERATURE)
            else:
                hass.states.async_set(name, "on")
        else:
            entity_registry.async_update_entity(name, new_unique_id="replacement")
        await hass.async_block_till_done()
        fresh = await _get(ws, entry.entry_id)
        assert fresh["version"] == draft["version"]
        assert (name in fresh["candidate_versions"]) == (change != "remove")
        saved = await _save(ws, draft)
        assert saved["success"], saved
        assert entry.options["fallback_delay"] == 12
        assert entry.options["windows"] == ["binary_sensor.window"]
        assert entry.options["temperature_sensors"] == ["sensor.left", "sensor.right"]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("field", "name"),
    [
        ("temperature_sensors", PROBE),
        ("windows", CONTACT),
        ("thermostats", "climate.radiator2"),
    ],
)
@pytest.mark.parametrize("change", ["none", "replaced", "missing_token", "wrong_token"])
async def test_candidate_changed(
    hass, hass_ws_client, mqtt_mock, entity_registry, field, name, change
):
    """An addition must still be the same candidate the user picked."""
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        if field == "thermostats":
            await e1._discover_e1(hass, "2")
            await e1._report(hass, "external", topic=e1.TOPIC + "2")
        else:
            entity_registry.async_get_or_create(
                name.split(".")[0], "test", "original", suggested_object_id="study"
            )
            _add(hass, name)
        await hass.async_block_till_done()
        ws = await hass_ws_client()
        draft = await _get(ws, entry.entry_id)
        assert name in draft["candidate_versions"]
        draft["settings"][field].append(name)
        if change == "replaced":
            entity_registry.async_update_entity(name, new_unique_id="replacement")
        elif change == "missing_token":
            del draft["candidate_versions"][name]
        elif change == "wrong_token":
            draft["candidate_versions"][name] = "stale"
        await hass.async_block_till_done()
        before = dict(entry.options)
        mqtt_mock.async_publish.reset_mock()
        result = await _save(ws, draft)
        if change == "none":
            assert result["success"], result
            assert name in result["result"]["settings"][field]
            assert name not in result["result"]["candidate_versions"]
        else:
            assert result["error"]["code"] == "conflict", result
            assert not e1._commands(mqtt_mock)
            assert before == entry.options
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("related", [True, False])
async def test_handoff_selection(
    hass, hass_ws_client, mqtt_mock, entity_registry, related
):
    """Only a change to the new probe must roll back a pending native switch."""
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        await e1._report(hass, "external", schedule=True)
        entity_registry.async_get_or_create(
            "sensor", "test", "original", suggested_object_id="study"
        )
        _add(hass, PROBE)
        ws = await hass_ws_client()
        draft = await _get(ws, entry.entry_id)
        draft["settings"]["temperature_sensors"].append(PROBE)
        e1._respond(hass, mqtt_mock)
        reply = mqtt_mock.async_publish.side_effect

        async def publish(topic, payload, *args, **kwargs):
            if topic.endswith("/schedule") and payload == "false":
                if related:
                    entity_registry.async_update_entity(
                        PROBE, new_unique_id="replacement"
                    )
                else:
                    _add(hass, CONTACT)
            await reply(topic, payload, *args, **kwargs)

        mqtt_mock.async_publish.side_effect = publish
        result = await _save(ws, draft, schedule=_week())
        commands = [
            v for topic, v, *_ in e1._commands(mqtt_mock) if topic.endswith("/schedule")
        ]
        if related:
            assert result["error"]["code"] == "conflict", result
            assert commands == ["false", "true"]
            assert PROBE not in entry.options["temperature_sensors"]
        else:
            assert result["success"], result
            assert commands == ["false"]
            assert PROBE in entry.options["temperature_sensors"]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
