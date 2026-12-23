"""Late setpoint confirmation arriving after a full Away round-trip."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_valve_faults import _pair


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("away", [False, True])
@pytest.mark.parametrize("lag", [12, 29, 31])
async def test_late_reply(hass, mqtt_mock, freezer, which, away, lag):
    async with _pair(hass, mqtt_mock):
        source, peer = TOPICS[which], TOPICS[1 - which]
        for target in [24, 25]:
            await _report(hass, "external", topic=source, target=target)
            await _advance(hass, freezer, 1)
        assert _setpoints(mqtt_mock) == [(peer, 24), (peer, 25)]
        if away:
            for topic in (source, peer):
                await _report(hass, "external", topic=topic, preset="away", target=5)
                await _advance(hass, freezer, 1)
            for topic in (source, peer):
                await _report(hass, "external", topic=topic, preset="manual", target=25)
                await _advance(hass, freezer, 1)
        else:
            await _report(hass, "external", topic=peer, target=25)
            await _advance(hass, freezer, 4)
        assert all(
            hass.states.get(name).attributes["temperature"] == 25 for name in CLIMATES
        )
        await _advance(hass, freezer, lag - 6)
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=peer, target=24)
        assert _setpoints(mqtt_mock) == ([] if lag < 30 else [(source, 24.0)])
