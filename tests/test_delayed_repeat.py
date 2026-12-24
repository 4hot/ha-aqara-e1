"""Only an outstanding schedule reply can suppress a later dial report."""

import pytest

from tests import test_mqtt as e1
from tests import test_simple_16
from tests.test_manual_reselect import _select
from tests.test_simple_16 import _confirmed, _finish, _manual, _report, _write

wednesday = test_simple_16.wednesday
scheduled_pair = test_simple_16.scheduled_pair


@pytest.mark.parametrize("origin", [0, 1])
@pytest.mark.parametrize("last_on_peer", [False, True])
@pytest.mark.parametrize(
    "mode", ["late", "normal", "other", "explicit", "expired", "no_repeat"]
)
async def test_reply(
    hass,
    hass_admin_user,
    mqtt_mock,
    wednesday,
    scheduled_pair,
    origin,
    last_on_peer,
    mode,
):
    """A deliberate edit can repeat an outstanding value from either E1."""
    peer = 1 - origin
    await _report(hass, wednesday, origin, 16)
    if mode == "normal":
        await _report(hass, wednesday, peer, 16)
    steps = [(origin, 25), (origin, 16), (peer if last_on_peer else origin, 23)]
    if mode == "no_repeat":
        steps.pop(1)
    for index, value in steps:
        await _confirmed(
            hass, hass_admin_user, mqtt_mock, wednesday, scheduled_pair, index, value
        )
    if mode == "expired":
        # t=13 now. The next report at t=61 is past the original deadline,
        # but inside a fresh minute measured from the repeated choice.
        await e1._advance(hass, wednesday, 47)
    if mode == "explicit":
        await _select(hass, hass_admin_user, mqtt_mock, wednesday, peer, 16)
        await _report(hass, wednesday, origin, 16)
        expected = 16
        writes = []
        assert _manual(scheduled_pair) == [16, 16]
    else:
        value = 19 if mode == "other" else 16
        await _report(hass, wednesday, peer, value)
        if mode in ("late", "no_repeat"):
            expected = 23
            writes = [_write(peer, expected)]
            assert _manual(scheduled_pair) == [23, 23]
        else:
            expected = value
            writes = [_write(origin, expected)]
            manual = _manual(scheduled_pair)
            assert manual[peer] == expected
            assert manual[origin] == 23
    await _finish(hass, mqtt_mock, wednesday, scheduled_pair, expected, writes)
