"""One-second window contact between heat at the minimum and delayed Off."""

import pytest

from tests.test_disable import WINDOW, _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_valve_faults import _pair


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("kind", ["heat", "bundle", "self"])
@pytest.mark.parametrize("lag", [12, 29, 31])
async def test_window_frost(hass, mqtt_mock, freezer, which, kind, lag):
    async with _pair(hass, mqtt_mock) as entry:
        source, peer = TOPICS[which], TOPICS[1 - which]
        if kind == "bundle":
            for topic in (source, peer):
                await _report(hass, "external", topic=topic, mode="off", target=23.5)
            await _advance(hass, freezer, 31)
            mqtt_mock.async_publish.reset_mock()
            await _report(hass, "external", topic=peer, mode="heat", target=23.5)
            assert _heating_writes(mqtt_mock) == [(f"{source}/set/system_mode", "heat")]
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=source, mode="heat", target=5)
        await _advance(hass, freezer, 2)
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 1)
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, lag - 3)
        assert all(
            v.windows.phase == "idle" for v in entry.runtime_data.controllers.values()
        )
        assert not _heating_writes(mqtt_mock)
        await _report(hass, "external", topic=source, mode="off", target=5)
        if lag >= 30:
            assert _heating_writes(mqtt_mock) == [(f"{peer}/set/system_mode", "off")]
            return
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 15)
        if kind == "self":
            await _report(hass, "external", topic=source, mode="off", target=23.5)
        await _advance(hass, freezer, 14)
        assert not _heating_writes(mqtt_mock)
        await _advance(hass, freezer, 1)
        expected = (
            []
            if kind == "self"
            else [(f"{source}/set/occupied_heating_setpoint", "23.5")]
        )
        assert _heating_writes(mqtt_mock) == expected
        await _advance(hass, freezer, 10)
        await _report(hass, "external", topic=source, mode="off", target=23.5)
        await _advance(hass, freezer, 31)
        assert _heating_writes(mqtt_mock) == expected
        assert hass.states.get(CLIMATES[which]).state == "off"
        assert hass.states.get(CLIMATES[1 - which]).state == "heat"
