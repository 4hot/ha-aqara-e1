"""Check whether Core retains an anomalous target with heating off using mocked MQTT."""

import pytest

from tests import test_mqtt as e1
from tests.test_schedule import setpoints


@pytest.mark.parametrize("target", [21, 31])
async def test_off_report(hass, mqtt_mock, climate_celsius, target):
    climate_celsius()
    await hass.config.async_update(unit_system="metric")
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        mqtt_mock.async_publish.reset_mock()
        await e1._report(hass, "external", mode="off", target=target)
        state = hass.states.get("climate.radiator")
        assert state.state == "off"
        assert state.attributes["temperature"] == target
        assert state.attributes["min_temp"] == 5
        assert state.attributes["max_temp"] == 30
        assert not setpoints(mqtt_mock)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
