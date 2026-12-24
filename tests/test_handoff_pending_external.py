"""A cached internal reading cannot cancel a queued external request at handoff."""

from unittest.mock import patch

import pytest
from freezegun import api as clocks

from tests.test_disable import _disable, _heating_writes
from tests.test_disable import _issue as disable_issue
from tests.test_mqtt import (
    SET,
    TEMPERATURE,
    TOPIC,
    _advance,
    _commands,
    _report,
    _respond,
    _setup_e1,
    _setup_room,
)
from tests.test_removal import WINDOW
from tests.test_removal import _issue as removal_issue


@pytest.mark.parametrize("action", ["disable", "remove"])
@pytest.mark.parametrize("phase", ["external_ack", "pending", "ventilation"])
async def test_release_while_selecting(hass, mqtt_mock, freezer, action, phase):
    """The first selector request is still in flight while HA displays internal."""
    entry = await _setup_e1(hass, mqtt_mock, "off")
    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "external", 0, False)]
    if phase == "external_ack":
        await _report(hass, "external")
        _respond(hass, mqtt_mock)
    elif phase == "ventilation":
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 181)
        assert (f"{SET}/system_mode", "off") in _heating_writes(mqtt_mock)
        await _report(hass, "internal", mode="off")
        hass.states.async_set(WINDOW, "off")
        await hass.async_block_till_done()
    if phase != "external_ack":
        assert hass.states.is_state("select.radiator", "internal")
    mqtt_mock.async_publish.reset_mock()
    # The MQTT acknowledgment timeout needs a running clock under freezer.
    with (
        patch.object(hass.loop, "time", clocks.real_monotonic),
        patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 1),
    ):
        if action == "disable":
            await _disable(hass, entry)
        else:
            await hass.config_entries.async_remove(entry.entry_id)
    issue = (disable_issue if action == "disable" else removal_issue)(
        hass, entry.entry_id
    )
    if phase != "external_ack":
        await _report(hass, "external")
    modes = [v for k, v, *_ in _commands(mqtt_mock) if k == f"{SET}/sensor"]
    heat = _heating_writes(mqtt_mock)
    if phase == "external_ack":
        assert modes == ["internal"] and not issue
    else:
        assert not heat and modes == ["internal"] and issue and issue.is_persistent


async def test_drop_member_while_selecting(hass, mqtt_mock, freezer):
    """After a fallback, remove only the E1 for which external remains pending."""
    entry = await _setup_room(hass, mqtt_mock)
    try:
        topic = TOPIC + "2"
        key = entry.runtime_data.controllers["climate.radiator2"].key
        for name in ("left", "right"):
            hass.states.async_set(f"sensor.{name}", "unavailable", TEMPERATURE)
        await _advance(hass, freezer, 421)
        await _report(hass, "internal", topic=topic)
        mqtt_mock.async_publish.reset_mock()
        hass.states.async_set("sensor.left", "21", TEMPERATURE)
        await _advance(hass, freezer, 1)
        assert (f"{topic}/set/sensor", "external", 0, False) in _commands(mqtt_mock)
        assert hass.states.is_state("select.radiator2", "internal")
        mqtt_mock.async_publish.reset_mock()
        with (
            patch.object(hass.loop, "time", clocks.real_monotonic),
            patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 1),
        ):
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "extra_thermostats": []}
            )
            await hass.async_block_till_done()
        await _report(hass, "external", topic=topic)
        issue = removal_issue(hass, key)
        modes = [v for k, v, *_ in _commands(mqtt_mock) if k == f"{topic}/set/sensor"]
        assert modes == ["internal"] and issue and issue.is_persistent
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
