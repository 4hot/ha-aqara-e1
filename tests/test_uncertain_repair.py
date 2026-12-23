"""Automatic recovery after valve reset if contact drops before ventilation."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_card_bindings import _register
from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_uncertain_contact import CONTACTS, _observe_opening
from tests.test_valve_faults import _pair


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("contact", CONTACTS)
async def test_uncertain_repair(
    hass, mqtt_mock, entity_registry, freezer, contact, which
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
        await _advance(hass, freezer, 24)
        assert not _heating_writes(mqtt_mock)
        await _observe_opening(hass, freezer, contact)
        before = _setpoints(mqtt_mock)
        phases = [v.windows.phase for v in entry.runtime_data.controllers.values()]
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, 1)
        after = _setpoints(mqtt_mock)
        expected = [(source, 23.5)]
        assert after == expected, (phases, before, after)
        assert before == (expected if contact == "normal" else []), (phases, before)
