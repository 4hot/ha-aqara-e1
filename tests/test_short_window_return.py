"""Both E1s report 5°C after Away, despite no physical ventilation intervention."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_valve_faults import _pair


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("pulse", ["none", "before", "during", "after"])
@pytest.mark.parametrize("preset", ["manual", "auto"])
async def test_return(hass, mqtt_mock, freezer, which, pulse, preset):
    async with _pair(hass, mqtt_mock) as entry:
        source, peer = TOPICS[which], TOPICS[1 - which]

        async def open_close():
            hass.states.async_set(WINDOW, "on")
            await _advance(hass, freezer, 1)
            hass.states.async_set(WINDOW, "off")
            await _advance(hass, freezer, 1)
            assert all(
                v.windows.phase == "idle"
                for v in entry.runtime_data.controllers.values()
            )

        if pulse == "before":
            await open_close()
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, preset="away", target=5)
        await _advance(hass, freezer, 1)
        if pulse == "during":
            await open_close()
        await _advance(hass, freezer, 40)
        assert _heating_writes(mqtt_mock) == [(f"{peer}/set/preset", "away")]
        mqtt_mock.async_publish.reset_mock()
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, preset=preset, target=5)
        if pulse == "after":
            await open_close()
        await _advance(hass, freezer, 4 - (2 if pulse == "after" else 0))
        assert not _setpoints(mqtt_mock)
        await _advance(hass, freezer, 1)
        first = _setpoints(mqtt_mock)
        await _advance(hass, freezer, 60)
        assert (
            sorted(first)
            == sorted(_setpoints(mqtt_mock))
            == sorted([(source, 23.5), (peer, 23.5)])
        ), (
            _heating_writes(mqtt_mock),
            [hass.states.get(x).attributes["temperature"] for x in CLIMATES],
        )
