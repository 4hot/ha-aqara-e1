"""When the 5 °C report comes after (not before) reconnect, a later Off must stay local."""

import pytest

from tests import test_mqtt as e1
from tests.sync_guards import check_delayed_off
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_resume_guard import _pair_with_availability
from tests.test_schedule_pair_gap import _available


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("gap", ["valve", "broker"])
@pytest.mark.parametrize("first", [2, 6])
@pytest.mark.parametrize("lag", [12, 29, 31])
async def test_min_during_rejoin(hass, mqtt_mock, freezer, which, lag, first, gap):
    """The minimum arrives either inside the five-second guard or just after it."""
    entry = await _pair_with_availability(hass, mqtt_mock, which)
    if gap == "valve":
        await _available(hass, False)
        assert hass.states.is_state(CLIMATES[which], "unavailable")
    else:
        entry.runtime_data._connection(False)
    await e1._advance(hass, freezer, 60)
    if gap == "valve":
        await _available(hass, True)
    else:
        entry.runtime_data._connection(True)
    await e1._advance(hass, freezer, first)
    assert hass.states.get(CLIMATES[which]).attributes["temperature"] == 23.5
    source = TOPICS[which]
    mqtt_mock.async_publish.reset_mock()
    await e1._report(hass, "external", topic=source, target=5)
    assert hass.states.get(CLIMATES[which]).attributes["temperature"] == 5
    await e1._advance(hass, freezer, lag)
    await check_delayed_off(hass, mqtt_mock, freezer, entry, which, lag)
