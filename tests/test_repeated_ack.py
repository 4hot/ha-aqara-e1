"""A separate confirmation is possible for each change sent to a linked E1."""

import pytest

from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_valve_faults import _pair


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("repeated", [True, False])
@pytest.mark.parametrize("mode", [True, False])
async def test_paused_echo(hass, mqtt_mock, freezer, which, repeated, mode):
    """Delayed replies must not send earlier choices back to the first valve."""
    async with _pair(hass, mqtt_mock):
        source, peer = TOPICS[which], TOPICS[1 - which]
        if mode:
            field = "system_mode"
            values = ["off", "heat"] * (2 if repeated else 1)
            reports = [{"mode": v, "target": 23.5} for v in values]
        else:
            field = "occupied_heating_setpoint"
            values = ["24.0", "25.0", "24.0" if repeated else "25.5", "26.0"]
            reports = [{"target": float(v)} for v in values]

        async def wave(topic):
            for report in reports:
                await _report(hass, "external", topic=topic, **report)
                await _advance(hass, freezer, 1)

        mqtt_mock.async_publish.reset_mock()
        await wave(source)
        assert _heating_writes(mqtt_mock) == [
            (f"{peer}/set/{field}", value) for value in values
        ]
        latest = hass.states.get(CLIMATES[which])
        assert latest.state == "heat"
        assert latest.attributes["temperature"] == (23.5 if mode else 26)

        mqtt_mock.async_publish.reset_mock()
        await wave(peer)
        assert not _heating_writes(mqtt_mock)

        # Once the replies are consumed, a real return to the first value
        # must take effect even before the original timeout.
        await _report(hass, "external", topic=peer, **reports[0])
        assert _heating_writes(mqtt_mock) == [(f"{source}/set/{field}", values[0])]
