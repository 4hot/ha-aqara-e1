"""Cross-check number conversions across display changes with native MQTT °C."""

import json

import pytest

from tests import test_mqtt as e1


@pytest.mark.parametrize(
    "start,end,temp",
    [
        ("us_customary", "metric", 10.0),
        ("metric", "us_customary", 35.0),
        ("us_customary", "metric", 21.5),
        ("metric", "us_customary", 21.5),
    ],
)
@pytest.mark.parametrize(
    "refresh", ["no_feedback", "new_number_report", "start_in_new_units"]
)
async def test_live_number_unit(
    hass, mqtt_mock, climate_celsius, freezer, start, end, temp, refresh
):
    climate_celsius()
    await hass.config.async_update(
        unit_system=end if refresh == "start_in_new_units" else start
    )
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        await e1._report(hass, "external", target=21)
        mqtt_mock.async_publish.reset_mock()
        if refresh != "start_in_new_units":
            await hass.config.async_update(unit_system=end)
        if refresh == "new_number_report":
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
                        "local_temperature": 23,
                        "away_preset_temperature": 5,
                        "external_temperature_input": 20.5,
                    }
                ),
            )
            await hass.async_block_till_done()
        for name in ("left", "right"):
            hass.states.async_set(f"sensor.{name}", str(temp), e1.TEMPERATURE)
        await e1._advance(hass, freezer, 70)
        actual = [
            float(v)
            for topic, v, *_ in e1._commands(mqtt_mock)
            if topic.endswith("/external_temperature_input")
        ]
        assert actual and all(v == pytest.approx(temp, abs=0.05) for v in actual)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
