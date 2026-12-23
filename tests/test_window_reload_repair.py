"""Loss of contact during the opening delay should remain a pause across a room reload."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_card_bindings import _register
from tests.test_disable import WINDOW
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_room_api import _get, _save
from tests.test_valve_faults import _pair


@pytest.mark.parametrize(
    "change,which", [("control", 0), ("settings", 0), ("rename", 1)]
)
@pytest.mark.parametrize("contact", ["normal", "unavailable", "assumed", "still_open"])
@pytest.mark.parametrize("elapsed", [25, 32])
async def test_window_reload_repair(
    hass,
    mqtt_mock,
    entity_registry,
    freezer,
    contact,
    which,
    elapsed,
    change,
    hass_ws_client,
):
    async with _pair(hass, mqtt_mock) as entry:
        source = TOPICS[which]
        alarm = _register(
            hass, entity_registry, CLIMATES[which], "valve_alarm", "custom"
        )
        hass.states.async_set(alarm, "on")
        await _advance(hass, freezer, 2)
        assert entry.runtime_data.sync.isolated(CLIMATES[which])
        await _report(hass, "external", topic=source, preset="manual", target=5)
        hass.states.async_set(alarm, "off")
        await _advance(hass, freezer, 22)
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 1)
        if contact == "unavailable":
            hass.states.async_set(WINDOW, "unavailable")
        elif contact != "still_open":
            attrs = {"assumed_state": True} if contact == "assumed" else {}
            hass.states.async_set(WINDOW, "off", attrs)
        await _advance(hass, freezer, elapsed - 23)
        expected = [(source, 23.5)]
        assert _setpoints(mqtt_mock) == (
            expected if contact == "normal" and elapsed > 30 else []
        )
        room = entry.runtime_data
        if change == "settings":
            ws = await hass_ws_client()
            draft = await _get(ws, entry.entry_id)
            draft["settings"]["fallback_delay"] = 9
            result = await _save(ws, draft)
            assert result["success"], result
        elif change == "rename":
            entity_registry.async_update_entity(
                "number.radiator", new_entity_id="number.renamed"
            )
        await hass.async_block_till_done()
        assert (entry.runtime_data is room) == (change == "control")
        await _advance(hass, freezer, 10)
        before = _setpoints(mqtt_mock)
        phases = [v.windows.phase for v in entry.runtime_data.controllers.values()]
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, 2)
        after = _setpoints(mqtt_mock)
        assert before == (expected if contact == "normal" else []), (
            phases,
            before,
            after,
        )
        assert after == expected, (phases, before, after)
