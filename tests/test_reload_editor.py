"""Protect each E1 through room reloads and resume after confirmed recovery."""

import pytest

from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_room_api import _get, _save
from tests.test_valve_faults import _alarm, _pair


@pytest.mark.parametrize("index", [0, 1], ids=["first", "second"])
@pytest.mark.parametrize(
    "event", ["minimum", "alarm_cleared", "alarm_unavailable", "alarm_on"]
)
@pytest.mark.parametrize("change", ["control", "settings", "rename"])
async def test_guard_during_edit(
    hass, mqtt_mock, entity_registry, freezer, hass_ws_client, index, event, change
):
    """Neither an editor save nor an MQTT rename may make a late Off trustworthy."""
    async with _pair(hass, mqtt_mock) as entry:
        source, peer = TOPICS[index], TOPICS[1 - index]
        name = CLIMATES[index]
        if event == "minimum":
            await _report(hass, "external", topic=source, target=5)
            assert entry.runtime_data.sync.waiting(name)
        else:
            alarm = await _alarm(hass, entity_registry, entry, mqtt_mock, index)
            hass.states.async_set(alarm, "on")
            await _advance(hass, freezer, 1)
            hass.states.async_set(
                alarm,
                {
                    "alarm_cleared": "off",
                    "alarm_unavailable": "unavailable",
                    "alarm_on": "on",
                }[event],
            )
        await _advance(hass, freezer, 4)
        assert not _heating_writes(mqtt_mock)
        room = entry.runtime_data
        if change == "settings":
            assert entry.options["fallback_delay"] == 7
            ws = await hass_ws_client()
            draft = await _get(ws, entry.entry_id)
            draft["settings"]["fallback_delay"] = 9
            res = await _save(ws, draft)
            assert res["success"], res
            await hass.async_block_till_done()
            assert room is not entry.runtime_data
        elif change == "rename":
            entity_registry.async_update_entity(
                "number.radiator", new_entity_id="number.renamed"
            )
            await hass.async_block_till_done()
            assert room is not entry.runtime_data
        await _advance(hass, freezer, 8)
        await _report(
            hass,
            "external",
            topic=source,
            target=5 if event == "minimum" else 23.5,
            mode="off",
        )
        await _advance(hass, freezer, 1)
        assert not _heating_writes(mqtt_mock)
        sync = entry.runtime_data.sync
        assert sync.isolated(name)

        # The clock starts on clearance or on the second reset report.
        # Neither an edit nor unavailable diagnostics count as a clearance.
        if event in ("alarm_unavailable", "alarm_on"):
            await _advance(hass, freezer, 60)
            assert sync.isolated(name)
            hass.states.async_set(alarm, "off")
            await hass.async_block_till_done()
            remaining = 30
        else:
            remaining = 29 if event == "minimum" else 17
        await _advance(hass, freezer, remaining - 1)
        assert sync.isolated(name)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 2)
        assert not sync.isolated(name)
        expected = (
            [(f"{source}/set/occupied_heating_setpoint", "23.5")]
            if event == "minimum"
            else []
        )
        assert _heating_writes(mqtt_mock) == expected
        await _report(hass, "external", topic=source, target=23.5, mode="off")
        await _report(hass, "external", topic=source, target=23.5, mode="heat")
        await _report(hass, "external", topic=source, target=23.5, mode="off")
        assert _heating_writes(mqtt_mock) == [
            *expected,
            (f"{peer}/set/system_mode", "off"),
        ]
