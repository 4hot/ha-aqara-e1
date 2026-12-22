"""Closing before the ventilation delay should not weaken reset protection."""

import pytest

from tests import test_mqtt as e1
from tests.sync_guards import check_delayed_off
from tests.test_disable import WINDOW
from tests.test_pair_sync import CLIMATES, TOPICS


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("pulse", ["before", "during", "after"])
@pytest.mark.parametrize("lag", [12, 29, 31])
async def test_min_short_window(hass, mqtt_mock, freezer, which, lag, pulse):
    """A short opening before, during or after the minimum never reaches Away."""
    entry = await e1._setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
    )
    source = TOPICS[which]
    assert entry.options["open_delay"] == 4
    if pulse in ("before", "during"):
        hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, freezer, 2)
    if pulse == "before":
        hass.states.async_set(WINDOW, "off")
        await e1._advance(hass, freezer, 2)
    await e1._report(hass, "external", topic=source, target=5)
    assert hass.states.get(CLIMATES[which]).attributes["temperature"] == 5
    await e1._advance(hass, freezer, 2)
    if pulse == "after":
        hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, freezer, 2)
    if pulse in ("during", "after"):
        hass.states.async_set(WINDOW, "off")
    await e1._advance(hass, freezer, lag - (4 if pulse == "after" else 2))
    assert all(
        v.windows.phase == "idle" for v in entry.runtime_data.controllers.values()
    )
    await check_delayed_off(hass, mqtt_mock, freezer, entry, which, lag)
