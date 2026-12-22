"""Protect a paired E1 when its peer acknowledges Heat at the frost minimum."""

import pytest

from tests.test_disable import _heating_writes
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_valve_faults import _pair


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("delay", [12, 31])
@pytest.mark.parametrize("bundled", [True, False])
async def test_drop_during_heat_ack(hass, mqtt_mock, freezer, which, delay, bundled):
    """The same 30-second Off guard applies to bundled and split reports."""
    async with _pair(hass, mqtt_mock):
        source, peer = TOPICS[which], TOPICS[1 - which]
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, mode="off", target=23.5)
        await _advance(hass, freezer, 31)
        mqtt_mock.async_publish.reset_mock()

        await _report(hass, "external", topic=source, target=23.5)
        heat = [(f"{peer}/set/system_mode", "heat")]
        assert _heating_writes(mqtt_mock) == heat
        if not bundled:
            await _report(hass, "external", topic=peer, target=23.5)
            await _advance(hass, freezer, 1)
        await _report(hass, "external", topic=peer, target=5)
        valve = hass.states.get(CLIMATES[1 - which])
        assert valve.state == "heat" and valve.attributes["temperature"] == 5

        await _advance(hass, freezer, delay)
        # A minimum bundled with the Heat reply must never become a dial edit.
        if bundled or delay < 30:
            assert _heating_writes(mqtt_mock) == heat
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=peer, mode="off", target=5)
        await _advance(hass, freezer, 1)
        expected = [] if delay < 30 else [(f"{source}/set/system_mode", "off")]
        assert _heating_writes(mqtt_mock) == expected
