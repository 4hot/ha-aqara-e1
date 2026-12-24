"""Preserve a new HA target while a return from airing is still unconfirmed."""

import pytest
from homeassistant.core import Context

from custom_components.aqara_e1.windows import snapshot_store
from tests import test_mqtt as e1
from tests.test_removal import PLAN, WINDOW


def _setpoints(mqtt_mock):
    return [
        float(value)
        for topic, value, *_ in e1._commands(mqtt_mock)
        if topic == f"{e1.SET}/occupied_heating_setpoint"
    ]


@pytest.mark.parametrize("scheduled", [False, True])
@pytest.mark.parametrize("event", ["reload", "contact", "none"])
async def test_manual_target_during_restore(
    hass, mqtt_mock, freezer, hass_admin_user, scheduled, event
):
    """Keep 18 °C when a reload or lost window report precedes the E1 reply."""
    # Stay within one schedule interval throughout both closing delays.
    freezer.move_to("2026-01-05 12:00:00+00:00")
    target = 21 if scheduled else 22.5
    climate = "climate.radiator"
    entry = await e1._setup_e1(
        hass, mqtt_mock, "off", **({"schedule": PLAN} if scheduled else {})
    )
    try:
        await e1._report(hass, "external", target=target)
        hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, freezer, 181)
        await e1._report(hass, "external", mode="off", target=target)
        hass.states.async_set(WINDOW, "off")
        await e1._advance(hass, freezer, 2)
        mqtt_mock.async_publish.reset_mock()

        # The valve resumes heating but has not confirmed the restored target.
        await e1._advance(hass, freezer, 1200)
        assert any(
            topic == f"{e1.SET}/system_mode" and value == "heat"
            for topic, value, *_ in e1._commands(mqtt_mock)
        )
        await e1._advance(hass, freezer, 1)
        await e1._report(hass, "external", target=20.0)
        await e1._advance(hass, freezer, 4)
        assert await snapshot_store(hass, entry.entry_id).async_load()

        mqtt_mock.async_publish.reset_mock()
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"temperature": 18.0},
            target={"entity_id": climate},
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        await e1._advance(hass, freezer, 1)
        assert _setpoints(mqtt_mock) == [18.0]
        if event == "reload":
            assert await hass.config_entries.async_reload(entry.entry_id)
        elif event == "contact":
            hass.states.async_set(WINDOW, "unavailable")
            await e1._advance(hass, freezer, 1)
            hass.states.async_set(WINDOW, "off")
        await e1._advance(hass, freezer, 2)
        await e1._report(hass, "external", target=18.0)
        assert _setpoints(mqtt_mock) == [18.0]
        assert hass.states.get(climate).attributes["temperature"] == 18.0

        # Answer any subsequent writes so a stale retry also changes HA state.
        e1._respond(hass, mqtt_mock, target=18.0)
        await e1._advance(hass, freezer, 61)
        await e1._advance(hass, freezer, 1201)
        assert _setpoints(mqtt_mock) == []
        assert hass.states.is_state(climate, "heat")
        assert hass.states.get(climate).attributes["temperature"] == 18.0
        assert await snapshot_store(hass, entry.entry_id).async_load() is None
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
