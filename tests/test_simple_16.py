"""One report for each 16 °C command while both reply timers are still live."""

import pytest

from tests import test_mqtt as e1
from tests import test_schedule
from tests.boundary_feedback import settle_after_interval
from tests.test_check_away_fraction import target_writes
from tests.test_manual_reselect import _select
from tests.test_pair_sync import TOPICS

wednesday = test_schedule.wednesday


def _write(index, value):
    return TOPICS[index] + "/set/occupied_heating_setpoint", value


@pytest.fixture
async def scheduled_pair(hass, mqtt_mock, wednesday):
    """Start the 16 °C interval without confirming either thermostat yet."""
    entry = await e1._setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=22.5
    )
    try:
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, "schedule": test_schedule.wed([600, 840, 16])},
        )
        await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert sorted(target_writes(mqtt_mock)) == sorted(_write(n, 16) for n in (0, 1))
        mqtt_mock.async_publish.reset_mock()
        yield entry
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


async def _report(hass, clock, index, value):
    await e1._advance(hass, clock, 1)
    await e1._report(hass, "external", target=value, topic=TOPICS[index])


def _manual(entry):
    return [member["manual"] for member in entry.runtime_data.schedule_members()]


async def _confirmed(hass, user, mqtt_mock, clock, entry, index, value):
    """Check both publishes and both replies before making another choice."""
    await e1._advance(hass, clock, 2)
    assert not target_writes(mqtt_mock)
    await _select(hass, user, mqtt_mock, clock, index, value)
    await _report(hass, clock, 1 - index, value)
    assert not target_writes(mqtt_mock)
    assert _manual(entry) == [value, value]


async def _finish(hass, mqtt_mock, clock, entry, expected, writes):
    """Check the direction of every correction and rule out a second write."""
    assert target_writes(mqtt_mock) == writes
    assert await settle_after_interval(hass, mqtt_mock, clock, entry) == [expected] * 2
    assert target_writes(mqtt_mock) == writes
    assert _manual(entry) == [expected] * 2


@pytest.mark.parametrize("origin", [0, 1])
@pytest.mark.parametrize("latest_on_peer", [False, True])
async def test_two_pending_16(
    hass, hass_admin_user, mqtt_mock, wednesday, scheduled_pair, origin, latest_on_peer
):
    """The second report of 16 °C can only trigger a local correction to 23 °C."""
    peer = 1 - origin
    for index, value in [(origin, 16), (peer if latest_on_peer else origin, 23)]:
        await _confirmed(
            hass, hass_admin_user, mqtt_mock, wednesday, scheduled_pair, index, value
        )
    await _report(hass, wednesday, peer, 16)
    assert _manual(scheduled_pair) == [23, 23]
    await _finish(hass, mqtt_mock, wednesday, scheduled_pair, 23, [_write(peer, 23)])
