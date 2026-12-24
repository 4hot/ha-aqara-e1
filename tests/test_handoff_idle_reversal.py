"""A dormant E1 with no ventilation cycle must still leave a warning on release."""

from unittest.mock import patch

import pytest
from freezegun import api as clocks

from tests import test_mqtt as e1
from tests.test_disable import _disable
from tests.test_disable import _issue as disable_issue
from tests.test_removal import _issue as remove_issue


@pytest.mark.parametrize(
    "event", ["retry_removal", "fallback_disable", "fallback_remove", "confirmed"]
)
async def test_release_idle_after_reversal(hass, mqtt_mock, freezer, event):
    entry = await e1._setup_e1(hass, mqtt_mock, "off", fallback_delay=5)
    assert e1._commands(mqtt_mock) == [(f"{e1.SET}/sensor", "external", 0, False)]
    if event == "confirmed":
        await e1._report(hass, "external")
        e1._respond(hass, mqtt_mock)
    elif event.startswith("fallback"):
        for _ in range(5):
            await e1._advance(hass, freezer, 61)
        assert e1._commands(mqtt_mock)[-1] == (f"{e1.SET}/sensor", "internal", 0, False)
        assert hass.states.is_state("select.radiator", "internal")
    with (
        patch.object(hass.loop, "time", clocks.real_monotonic),
        patch("custom_components.aqara_e1.removal._CONFIRM_SECONDS", 1),
    ):
        if event == "retry_removal":
            await _disable(hass, entry)
            assert disable_issue(hass, entry.entry_id)
        if event == "fallback_disable":
            await _disable(hass, entry)
            issue = disable_issue(hass, entry.entry_id)
        else:
            await hass.config_entries.async_remove(entry.entry_id)
            issue = remove_issue(hass, entry.entry_id)
    if event == "confirmed":
        assert not issue and hass.states.is_state("select.radiator", "internal")
    else:
        await e1._report(hass, "external")
        assert hass.states.is_state("select.radiator", "external")
        assert issue and issue.is_persistent
