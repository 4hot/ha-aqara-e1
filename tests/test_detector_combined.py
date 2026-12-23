"""Preserve detector deadlines across two renames and an unavailable E1."""

import pytest

from tests.test_card_bindings import FIRST
from tests.test_handoff_regression import _finish
from tests.test_mqtt import _advance, _report, _respond
from tests.test_recovery_settings import _state
from tests.test_window_detection import FIELD, _issue, _managed, _sent


@pytest.mark.parametrize("exit_by", ["remove", "disable"])
@pytest.mark.parametrize("timeline", ["both74", "both76", "offline", "assumed"])
async def test_two_renames(
    hass, mqtt_mock, freezer, entity_registry, exit_by, timeline
):
    entry, switch = await _managed(hass, mqtt_mock, freezer)
    key = entry.entry_id
    _respond(hass, mqtt_mock)
    await _finish(hass, entry, exit_by)
    assert len(_sent(mqtt_mock)) == 1
    await _advance(hass, freezer, 18)
    assert _issue(hass, key)
    entity_registry.async_update_entity(switch, new_entity_id="switch.detector_renamed")
    entity_registry.async_update_entity(FIRST, new_entity_id="climate.valve_renamed")
    await _advance(hass, freezer, 4)
    hass.states.async_set("climate.valve_renamed", "unavailable")
    await _advance(hass, freezer, 4)
    await _state(hass, 0, FIELD, "on")
    assert hass.states.is_state("switch.detector_renamed", "on")
    assert _issue(hass, key)
    await _advance(hass, freezer, 50 if timeline == "both76" else 48)
    if timeline.startswith("both"):
        await _report(hass, "internal", target=24)
        assert hass.states.is_state("climate.valve_renamed", "heat")
    elif timeline == "assumed":
        hass.states.async_set("climate.valve_renamed", "heat", {"assumed_state": True})
    await _advance(hass, freezer, 90)
    assert len(_sent(mqtt_mock)) == 1
    # The 75-second window starts at dispatch, even across a rename.
    assert bool(_issue(hass, key)) == (timeline != "both74")
