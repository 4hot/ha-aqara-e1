"""Late peer feedback must not write to either valve or swallow the next dial edit."""

import pytest

from tests import test_mqtt as e1
from tests import test_schedule
from tests.boundary_feedback import settle_after_interval
from tests.test_check_away_fraction import target_writes
from tests.test_pair_sync import TOPICS

wednesday = test_schedule.wednesday


@pytest.mark.parametrize("slot", [None, 21])
@pytest.mark.parametrize("reverse", [False, True])
async def test_quick_changes(hass, mqtt_mock, wednesday, slot, reverse):
    entry = await e1._setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=22.5
    )
    try:
        if slot:
            hass.config_entries.async_update_entry(
                entry,
                options={
                    **entry.options,
                    "schedule": test_schedule.wed([600, 840, slot]),
                },
            )
            await hass.async_block_till_done()
            await e1._advance(hass, wednesday, 9)
            for topic in TOPICS:
                await e1._report(hass, "external", target=slot, topic=topic)
            await e1._advance(hass, wednesday, 75)
        mqtt_mock.async_publish.reset_mock()
        for value in (24, 25):
            await e1._report(hass, "external", target=value, topic=TOPICS[0])
            await e1._advance(hass, wednesday, 1)
        assert [x[1] for x in target_writes(mqtt_mock)] == [24, 25]
        mqtt_mock.async_publish.reset_mock()
        for value in (25, 24) if reverse else (24, 25):
            await e1._report(hass, "external", target=value, topic=TOPICS[1])
            await e1._advance(hass, wednesday, 1)
        final = await settle_after_interval(hass, mqtt_mock, wednesday, entry)
        # With no user context, 24 may be the first ACK or a real dial turn.
        # Do not force 25 back onto the reporting E1 or roll its peer back to 24.
        assert final == ([25, 24] if reverse else [25, 25])
        assert not target_writes(mqtt_mock)
        await e1._report(hass, "external", target=23, topic=TOPICS[1])
        await e1._advance(hass, wednesday, 1)
        assert target_writes(mqtt_mock) == [
            (TOPICS[0] + "/set/occupied_heating_setpoint", 23)
        ]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
