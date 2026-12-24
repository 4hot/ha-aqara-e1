"""Outstanding sensor commands are still outstanding when a room is saved."""

import pytest

from tests.test_mqtt import TEMPERATURE, _advance, _commands, _report
from tests.test_recovery_settings import TOPICS, _room
from tests.test_room_api import _get, _save


def _messages(mqtt_mock, index=0):
    return [
        (t.rsplit("/", 1)[1], v)
        for t, v, *_ in _commands(mqtt_mock)
        if t.startswith(TOPICS[index] + "/set/")
        and t.endswith(("/sensor", "/external_temperature_input"))
    ]


async def _save_policy(hass, entry, policy, hass_ws_client):
    """Use the room editor so the test exercises the real settings reload."""
    previous = entry.runtime_data
    ws = await hass_ws_client()
    draft = await _get(ws, entry.entry_id)
    # Force a real reload even if the selected policy did not change.
    draft["settings"]["close_delay"] += 1
    draft["settings"]["protection"]["members"].setdefault(entry.unique_id, {})[
        "sensor"
    ] = policy
    result = await _save(ws, draft)
    assert result["success"], result
    await hass.async_block_till_done()
    assert entry.runtime_data is not previous
    saved = result["result"]["settings"]["protection"]["members"]
    assert saved[entry.unique_id]["sensor"] == policy


async def _after_save(hass, mqtt_mock, freezer, policy, expected):
    def readings():
        return [
            value
            for field, value in _messages(mqtt_mock)
            if field == "external_temperature_input"
        ]

    await _advance(hass, freezer, 1)
    assert not readings()
    if policy in ("external", "auto"):
        await _report(hass, "internal")
        assert not readings()
        await _report(hass, "external")
        await _advance(hass, freezer, 1)
        assert readings() == [expected]
    elif policy == "ignore":
        assert not _messages(mqtt_mock)


@pytest.mark.parametrize("new", ["auto", "external", "ignore", "internal"])
async def test_change_during_reversal(hass, mqtt_mock, freezer, new, hass_ws_client):
    """Automatic fallback, return of one source, then save before the selector replies."""
    async with _room(hass, mqtt_mock) as entry:
        for name in ("left", "right"):
            hass.states.async_set(f"sensor.{name}", "unavailable", TEMPERATURE)
        await _advance(hass, freezer, 421)
        assert _messages(mqtt_mock) == [("sensor", "internal")]
        hass.states.async_set("sensor.left", "21", TEMPERATURE)
        await _advance(hass, freezer, 1)
        assert _messages(mqtt_mock) == [("sensor", "internal"), ("sensor", "external")]
        assert hass.states.is_state("select.radiator", "external")
        mqtt_mock.async_publish.reset_mock()
        await _save_policy(hass, entry, new, hass_ws_client)
        await _after_save(hass, mqtt_mock, freezer, new, "21")


@pytest.mark.parametrize("new", ["auto", "external", "ignore", "internal"])
async def test_change_while_switching_to_internal(
    hass, mqtt_mock, freezer, new, hass_ws_client
):
    """Switch to Always internal, then change rule while its command is in flight."""
    async with _room(hass, mqtt_mock, {"sensor": "internal"}) as entry:
        await _advance(hass, freezer, 31)
        assert _messages(mqtt_mock) == [("sensor", "internal")]
        assert hass.states.is_state("select.radiator", "external")
        mqtt_mock.async_publish.reset_mock()
        await _save_policy(hass, entry, new, hass_ws_client)
        await _after_save(hass, mqtt_mock, freezer, new, "20.5")
