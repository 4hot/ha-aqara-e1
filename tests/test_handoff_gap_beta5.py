"""Simulate back-to-back release and repeated calls after an unconfirmed reversal."""

from unittest.mock import patch

import pytest
from freezegun import api as clocks

from tests import test_mqtt as e1
from tests.test_disable import WINDOW, _disable, _heating_writes
from tests.test_disable import _issue as disable_issue
from tests.test_removal import _issue as remove_issue


@pytest.mark.parametrize(
    "event", ["retry_removal", "fallback_disable", "fallback_remove", "control"]
)
async def test_release_after_reversal(hass, mqtt_mock, freezer, event):
    entry = await e1._setup_e1(hass, mqtt_mock, "off", fallback_delay=5)
    assert e1._commands(mqtt_mock) == [(f"{e1.SET}/sensor", "external", 0, False)]
    hass.states.async_set(WINDOW, "on")
    await e1._advance(hass, freezer, 181)
    assert (f"{e1.SET}/system_mode", "off") in _heating_writes(mqtt_mock)
    await e1._report(hass, "internal", mode="off")
    hass.states.async_set(WINDOW, "off")
    await e1._advance(hass, freezer, 121 if event.startswith("fallback") else 1)
    if event.startswith("fallback"):
        assert (f"{e1.SET}/sensor", "internal", 0, False) in e1._commands(mqtt_mock)
    assert hass.states.is_state("select.radiator", "internal")
    mqtt_mock.async_publish.reset_mock()
    with (
        patch.object(hass.loop, "time", clocks.real_monotonic),
        patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 1),
    ):
        if event == "retry_removal":
            await _disable(hass, entry)
            assert not _heating_writes(mqtt_mock) and disable_issue(
                hass, entry.entry_id
            )
            mqtt_mock.async_publish.reset_mock()
        if event == "fallback_disable":
            await _disable(hass, entry)
            issue = disable_issue(hass, entry.entry_id)
        else:
            await hass.config_entries.async_remove(entry.entry_id)
            issue = remove_issue(hass, entry.entry_id)
    assert not _heating_writes(mqtt_mock) and issue and issue.is_persistent
