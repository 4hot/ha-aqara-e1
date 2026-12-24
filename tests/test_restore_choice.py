"""Simulate an HA service call on the first heat report after airing."""

import pytest
from homeassistant.core import Context, callback
from homeassistant.helpers.event import async_track_state_change_event

from custom_components.aqara_e1.windows import snapshot_store
from tests.test_disable import _disable
from tests.test_disable import _issue as disable_issue
from tests.test_mqtt import SET, _advance, _commands, _report, _respond, _setup_e1
from tests.test_removal import WINDOW
from tests.test_removal import _issue as removal_issue


@pytest.mark.parametrize("event", ["disable", "remove", "timer"])
@pytest.mark.parametrize("timing", ["immediate", "next_tick", "untouched"])
async def test_restore_choice(hass, mqtt_mock, freezer, hass_admin_user, event, timing):
    """Use the unmodified MQTT responder and native HA state notifications."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external", target=22.5)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", mode="off", target=22.5)
    hass.states.async_set(WINDOW, "off")
    await _advance(hass, freezer, 2)
    _respond(hass, mqtt_mock, mode="off", target=22.5)
    choices = []

    @callback
    def changed(change):
        new = change.data["new_state"]
        if new and new.state == "heat":
            choices.append(new.attributes.get("temperature"))
            if len(choices) == 1 and timing != "untouched":
                hass.async_create_task(
                    hass.services.async_call(
                        "climate",
                        "set_temperature",
                        {"temperature": 18.0},
                        target={"entity_id": "climate.radiator"},
                        context=Context(user_id=hass_admin_user.id),
                        blocking=True,
                    ),
                    eager_start=(timing == "immediate"),
                )

    stop = async_track_state_change_event(hass, ["climate.radiator"], changed)
    try:
        if event == "disable":
            await _disable(hass, entry)
        elif event == "remove":
            await hass.config_entries.async_remove(entry.entry_id)
        else:
            await _advance(hass, freezer, 1200)
        await hass.async_block_till_done()
        # A stale snapshot would retry the old setpoint after one minute.
        await _advance(hass, freezer, 121)
        assert await snapshot_store(hass, entry.entry_id).async_load() is None
    finally:
        stop()
        if event == "timer":
            await hass.config_entries.async_unload(entry.entry_id)
    if event != "timer":
        issue = disable_issue if event == "disable" else removal_issue
        assert issue(hass, entry.entry_id) is None
    final = hass.states.get("climate.radiator").attributes["temperature"]
    writes = [
        float(v)
        for k, v, *_ in _commands(mqtt_mock)
        if k == f"{SET}/occupied_heating_setpoint"
    ]
    if timing == "untouched":
        assert writes == [22.5]
        assert final == 22.5
    else:
        assert 18.0 in choices, choices
        assert writes == ([18.0] if timing == "immediate" else [22.5, 18.0])
        assert final == 18.0
