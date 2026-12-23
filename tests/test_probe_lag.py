"""An E1 can confirm the requested slot just before a retry becomes due."""

import pytest

from tests import test_mqtt as e1
from tests import test_schedule
from tests.test_check_bound import writes

# Register the existing async fixture in this module.
wednesday = test_schedule.wednesday


@pytest.mark.parametrize(
    "lag,reply", [(44, 21), (45, 21), (50, 21), (59, 21), (50, 23)]
)
async def test_schedule_ack_delay(hass, mqtt_mock, wednesday, lag, reply):
    entry = await e1._setup_e1(
        hass, mqtt_mock, "off", schedule=test_schedule.wed([600, 840, 21])
    )
    try:
        await e1._report(hass, "external", target=20)
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert writes(mqtt_mock) == [21]
        await e1._advance(hass, wednesday, lag)
        await e1._report(hass, "external", target=reply)
        remembered = entry.runtime_data.schedule_members()[0]["manual"]
        await e1._advance(hass, wednesday, 14400 - lag)
        actual = writes(mqtt_mock)
        assert remembered == (20 if reply == 21 else 23)
        assert actual == ([21, 20] if reply == 21 else [21])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
