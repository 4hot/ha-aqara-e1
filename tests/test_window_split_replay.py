"""Short window pulse amid split MQTT reports, no actual ventilation pause."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_valve_faults import _pair


@pytest.mark.parametrize("which", [0, 1], ids=["t2_first", "t3_first"])
@pytest.mark.parametrize("pulse", ["none", "before_exit", "after_exit"])
@pytest.mark.parametrize("recovers", [True, False], ids=["both_return", "one_stuck"])
async def test_window_split(hass, mqtt_mock, freezer, which, pulse, recovers):
    async with _pair(hass, mqtt_mock) as entry:
        first, peer = TOPICS[which], TOPICS[1 - which]

        async def event(sec, topic, preset, temp):
            await _advance(hass, freezer, sec)
            await _report(hass, "external", topic=topic, preset=preset, target=temp)

        async def wait_two(when):
            if pulse == when:
                hass.states.async_set(WINDOW, "on")
                await _advance(hass, freezer, 1)
                hass.states.async_set(WINDOW, "off")
                await _advance(hass, freezer, 1)
            else:
                await _advance(hass, freezer, 2)
            assert all(
                v.windows.phase == "idle"
                for v in entry.runtime_data.controllers.values()
            )

        await event(0, first, "manual", 5)
        await event(1.196, first, "away", 5)
        await event(0.9, peer, "manual", 5)
        await event(1.196, peer, "away", 5)
        assert _heating_writes(mqtt_mock) == [(f"{peer}/set/preset", "away")]
        await wait_two("before_exit")
        await _advance(hass, freezer, 40)
        mqtt_mock.async_publish.reset_mock()
        await event(0, first, "away", 23.5)
        await event(1.196, first, "manual", 23.5)
        if recovers:
            await event(0.9, peer, "away", 23.5)
            await event(1.196, peer, "manual", 23.5)
        else:
            await event(2.096, peer, "manual", 5)
        await wait_two("after_exit")
        await _advance(hass, freezer, 2)
        assert not _setpoints(mqtt_mock)
        await _advance(hass, freezer, 1)
        await _advance(hass, freezer, 60)
        assert all(
            hass.states.get(x).attributes["preset_mode"] == "manual" for x in CLIMATES
        )
        targets = [hass.states.get(x).attributes["temperature"] for x in CLIMATES]
        assert targets[which] == 23.5 and targets[1 - which] == (
            23.5 if recovers else 5.0
        )
        assert _setpoints(mqtt_mock) == ([] if recovers else [(peer, 23.5)]), (
            targets,
            _heating_writes(mqtt_mock),
        )
