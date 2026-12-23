"""Verify the card's service arguments against a Celsius MQTT thermostat."""

import json
from pathlib import Path

import pytest

from tests import test_mqtt as e1
from tests.test_schedule import setpoints

# Chromium independently checks the card against these same service arguments.
STEPS = json.loads(Path(__file__).with_name("dial-steps.json").read_text("utf-8"))


@pytest.mark.parametrize("scale", ["us_customary", "metric"])
@pytest.mark.parametrize("target", [21.0, 22.0, 23.0])
async def test_dial_step(hass, mqtt_mock, climate_celsius, target, scale):
    """Both directions on the card must change the E1 target by exactly 0.5 °C."""
    climate_celsius()
    await hass.config.async_update(unit_system=scale)
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        await e1._report(hass, "external", target=target)
        attrs = hass.states.get("climate.radiator").attributes
        unit = hass.config.units.temperature_unit
        (case,) = (s for s in STEPS if s["unit"] == unit and s["native"] == target)
        assert attrs["temperature"] == case["target"]
        assert attrs["target_temp_step"] == 0.5
        for direction, delta in (("next", 0.5), ("previous", -0.5)):
            mqtt_mock.async_publish.reset_mock()
            await hass.services.async_call(
                "climate",
                "set_temperature",
                {"entity_id": "climate.radiator", "temperature": case[direction]},
                blocking=True,
            )
            await hass.async_block_till_done()
            [(topic, value)] = setpoints(mqtt_mock)
            assert topic == f"{e1.SET}/occupied_heating_setpoint"
            assert float(value) == pytest.approx(target + delta)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
