"""An intermediate reply must not send an older manual choice back to the valve."""

import pytest

from tests import test_mqtt as e1
from tests import test_simple_16
from tests.test_check_away_fraction import target_writes
from tests.test_manual_reselect import _select
from tests.test_simple_16 import _finish, _manual, _report

wednesday = test_simple_16.wednesday
scheduled_pair = test_simple_16.scheduled_pair


@pytest.mark.parametrize("origin", [0, 1])
@pytest.mark.parametrize("previous", [25, 28])
async def test_superseded(
    hass, hass_admin_user, mqtt_mock, wednesday, scheduled_pair, origin, previous
):
    """Acknowledge both mirrors in order after the sender has moved on."""
    peer = 1 - origin
    await _report(hass, wednesday, origin, 16)

    async def select(value):
        await e1._advance(hass, wednesday, 1)
        assert not target_writes(mqtt_mock)
        await _select(hass, hass_admin_user, mqtt_mock, wednesday, origin, value)

    await select(previous)
    await _report(hass, wednesday, peer, previous)
    assert _manual(scheduled_pair) == [previous, previous]
    await select(16)
    await select(23)
    await _report(hass, wednesday, peer, 16)
    assert not target_writes(mqtt_mock)
    manual = _manual(scheduled_pair)
    assert manual[origin] == 23
    assert manual[peer] == previous
    await _report(hass, wednesday, peer, 23)
    assert _manual(scheduled_pair) == [23, 23]
    await _finish(hass, mqtt_mock, wednesday, scheduled_pair, 23, [])
