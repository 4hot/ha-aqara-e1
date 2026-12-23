"""Real Core unit changes before and after the E1 state catches up."""

import json
from pathlib import Path

import pytest

from tests import test_mqtt as e1
from tests.test_schedule import setpoints

# Chromium checks when the card can actually send these service arguments.
STEPS = json.loads(Path(__file__).with_name("dial-steps.json").read_text("utf-8"))


def _profile(hass, unit, native):
    """Match the card fixtures, including older Core without temperature_unit."""
    attrs = hass.states.get("climate.radiator").attributes
    (case,) = (s for s in STEPS if s["unit"] == unit and s["native"] == native)
    assert attrs.get("temperature_unit", unit) == unit
    assert (attrs["min_temp"], attrs["max_temp"]) == (
        (41, 86) if unit == "°F" else (5, 30)
    )
    assert attrs["temperature"] == case["target"]
    assert attrs["target_temp_step"] == 0.5
    return case


@pytest.mark.parametrize(
    "start,end", [("metric", "us_customary"), ("us_customary", "metric")]
)
@pytest.mark.parametrize("live", [False, True])
async def test_live(hass, mqtt_mock, climate_celsius, freezer, start, end, live):
    """A fresh state after switching units must allow a single half-degree step."""
    climate_celsius()
    await hass.config.async_update(unit_system=start)
    original = hass.config.units.temperature_unit
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        await e1._report(hass, "external", target=21)
        _profile(hass, original, 21)
        mqtt_mock.async_publish.reset_mock()
        await hass.config.async_update(unit_system=end)
        await hass.async_block_till_done()
        current = hass.config.units.temperature_unit
        assert current != original
        if live:
            await e1._report(hass, "external", target=23)
        await e1._advance(hass, freezer, 1)
        if not live:
            # Core may keep the previous state until an MQTT value changes.
            _profile(hass, original, 21)
            e1.async_fire_mqtt_message(
                hass,
                e1.TOPIC,
                json.dumps(
                    {
                        "sensor": "external",
                        "schedule": False,
                        "system_mode": "heat",
                        "preset": "manual",
                        "occupied_heating_setpoint": 21,
                        "local_temperature": 24,
                        "away_preset_temperature": 5,
                    }
                ),
            )
            await hass.async_block_till_done()
        case = _profile(hass, current, 23 if live else 21)
        assert not setpoints(mqtt_mock)
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"entity_id": "climate.radiator", "temperature": case["next"]},
            blocking=True,
        )
        await hass.async_block_till_done()
        [(topic, value)] = setpoints(mqtt_mock)
        assert topic == f"{e1.SET}/occupied_heating_setpoint"
        assert float(value) == pytest.approx(case["native"] + 0.5)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
