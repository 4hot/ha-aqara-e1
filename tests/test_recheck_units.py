"""HA display units may change while Zigbee2MQTT still uses native Celsius."""

import pytest

from tests import test_mqtt as e1
from tests.test_disable import WINDOW
from tests.test_schedule import setpoints, wed


def _targets(mqtt_mock):
    """Inspect the actual numbers sent to the MQTT target command topic."""
    return [float(v) for _, v in setpoints(mqtt_mock)]


@pytest.mark.parametrize("precision", [None, 0.5, 0.1])
@pytest.mark.parametrize("path", ["slot", "off", "away"])
async def test_manual_step(hass, mqtt_mock, climate_celsius, freezer, path, precision):
    """Check a target with a unique mapping: 70 °F is only 21 °C on E1's grid."""
    climate_celsius(precision)
    await hass.config.async_update(unit_system="us_customary")
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 08:59:51+00:00")
    opts = {"schedule": wed([600, 840, 20])} if path == "slot" else {}
    entry = await e1._setup_e1(
        hass, mqtt_mock, "away" if path == "away" else "off", **opts
    )
    try:
        await e1._report(hass, "external", target=21)
        if path == "slot":
            await e1._advance(hass, freezer, 9)
            assert _targets(mqtt_mock) == pytest.approx([20])
            await e1._report(hass, "external", target=20)
            mqtt_mock.async_publish.reset_mock()
            await e1._advance(hass, freezer, 14400)
        else:
            hass.states.async_set(WINDOW, "on")
            await e1._advance(hass, freezer, 181)
            if path == "away":
                await e1._report(hass, "external", preset="away", target=5)
            else:
                await e1._report(hass, "external", mode="off", target=21)
            mqtt_mock.async_publish.reset_mock()
            hass.states.async_set(WINDOW, "off")
            await e1._advance(hass, freezer, 1201)
        assert _targets(mqtt_mock) == pytest.approx([21])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "start,end",
    [
        ("metric", "us_customary"),
        ("us_customary", "metric"),
        ("metric", "metric"),
        ("us_customary", "us_customary"),
    ],
)
@pytest.mark.parametrize("reload", [True, False])
@pytest.mark.parametrize("temp", [10, 21.5])
async def test_external_updates(
    hass, mqtt_mock, climate_celsius, freezer, start, end, reload, temp
):
    """Changing HA's unit system should not break external temperature delivery."""
    climate_celsius()
    await hass.config.async_update(unit_system=start)
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    try:
        await e1._report(hass, "external", target=21)
        mqtt_mock.async_publish.reset_mock()
        await hass.config.async_update(unit_system=end)
        if reload:
            await hass.config_entries.async_reload(entry.entry_id)
        hass.states.async_set("sensor.left", str(temp), e1.TEMPERATURE)
        hass.states.async_set("sensor.right", str(temp), e1.TEMPERATURE)
        await e1._advance(hass, freezer, 180)
        await e1._advance(hass, freezer, 190)
        await e1._advance(hass, freezer, 180)
        feed = [
            float(v)
            for topic, v, *_ in e1._commands(mqtt_mock)
            if "external_temperature_input" in topic
        ]
        assert feed and feed[-1] == pytest.approx(temp)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
