"""A single late self-recovery must not make its own target an edit."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import _advance, _report, _setup_room
from tests.test_pair_sync import CLIMATES, TOPICS


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("pulse", ["none", "during", "after"])
@pytest.mark.parametrize("sync", [True, False])
async def test_window_one_recovers(hass, mqtt_mock, freezer, which, pulse, sync):
    entry = await _setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=sync
    )
    source, peer = TOPICS[which], TOPICS[1 - which]
    try:

        async def open_close():
            hass.states.async_set(WINDOW, "on")
            await _advance(hass, freezer, 1)
            hass.states.async_set(WINDOW, "off")
            await _advance(hass, freezer, 1)
            assert all(
                v.windows.phase == "idle"
                for v in entry.runtime_data.controllers.values()
            )

        for topic in (source, peer):
            await _report(hass, "external", topic=topic, preset="away", target=5)
        if pulse == "during":
            await open_close()
        await _advance(hass, freezer, 40)
        mqtt_mock.async_publish.reset_mock()
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, preset="manual", target=5)
        if pulse == "after":
            await open_close()
        await _advance(hass, freezer, 3 - (2 if pulse == "after" else 0))
        await _report(hass, "external", topic=source, target=23.5)
        await _advance(hass, freezer, 2)
        first = _setpoints(mqtt_mock)
        await _advance(hass, freezer, 60)
        assert sorted(first) == sorted(_setpoints(mqtt_mock)) == [(peer, 23.5)], (
            _heating_writes(mqtt_mock),
            [hass.states.get(x).attributes["temperature"] for x in CLIMATES],
        )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
