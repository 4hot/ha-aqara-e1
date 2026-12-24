"""Both a normal setback and a 5 °C setback should remain temporary."""

import pytest

from tests import test_mqtt as e1
from tests import test_schedule
from tests.test_check_bound import writes

# Register the existing async fixture in this module.
wednesday = test_schedule.wednesday


@pytest.mark.parametrize("lag", [44, 50])
@pytest.mark.parametrize("low", [5, 16])
async def test_setback_ack(hass, mqtt_mock, wednesday, lag, low):
    entry = await e1._setup_e1(
        hass, mqtt_mock, "off", schedule=test_schedule.wed([600, 840, low])
    )
    try:
        await e1._report(hass, "external", target=22.5)
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert writes(mqtt_mock) == [low]
        await e1._advance(hass, wednesday, lag)
        await e1._report(hass, "external", target=low)
        await e1._advance(hass, wednesday, 31)
        remembered = entry.runtime_data.schedule_members()[0]["manual"]
        await e1._advance(hass, wednesday, 14400 - lag - 31)
        actual = writes(mqtt_mock)
        assert remembered == 22.5
        assert actual == [low, 22.5]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
