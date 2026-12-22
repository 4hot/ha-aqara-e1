"""Retain the original minimum deadline, even through a short connection drop."""

import pytest

from tests import test_mqtt as e1
from tests.test_disable import _heating_writes
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_resume_guard import _pair_with_availability
from tests.test_schedule_pair_gap import _available


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("lag", [12, 29, 31])
@pytest.mark.parametrize("source", ["control", "valve", "broker"])
async def test_min_connection(hass, mqtt_mock, freezer, which, lag, source):
    """Off after a 5 °C reset stays local for 30 seconds from the first report."""
    entry = await _pair_with_availability(hass, mqtt_mock, which)
    await e1._report(hass, "external", topic=TOPICS[which], target=5)
    assert entry.runtime_data.sync.waiting(CLIMATES[which])

    # The outage starts at +2s and ends at +4s. The control stays online.
    await e1._advance(hass, freezer, 2)
    if source == "valve":
        await _available(hass, False)
        assert hass.states.is_state(CLIMATES[which], "unavailable")
    elif source == "broker":
        entry.runtime_data._connection(False)
    await e1._advance(hass, freezer, 2)
    if source == "valve":
        await _available(hass, True)
    elif source == "broker":
        entry.runtime_data._connection(True)

    await e1._advance(hass, freezer, lag - 4)
    state = hass.states.get(CLIMATES[which])
    assert state.state == "heat" and state.attributes["temperature"] == 5
    await e1._report(hass, "external", topic=TOPICS[which], mode="off", target=5)
    await e1._advance(hass, freezer, 1)
    writes = _heating_writes(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
    if lag < 30:
        assert not writes, writes
    else:
        assert (f"{TOPICS[1 - which]}/set/system_mode", "off") in writes, writes
