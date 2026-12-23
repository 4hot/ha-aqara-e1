"""A contact that closed before intervention must not undo the local manual choice."""

import pytest
from homeassistant.core import Context

from tests import test_mqtt as e1
from tests import test_schedule
from tests.boundary_feedback import settle_after_interval
from tests.test_check_bound import writes
from tests.test_disable import WINDOW

wednesday = test_schedule.wednesday


@pytest.mark.parametrize("contact", [False, True])
@pytest.mark.parametrize("ui", [True, False])
async def test_edit_short_open(
    hass, hass_admin_user, mqtt_mock, wednesday, ui, contact
):
    entry = await e1._setup_e1(
        hass, mqtt_mock, "off", schedule=test_schedule.wed([600, 840, 21])
    )
    try:
        await e1._report(hass, "external", target=22.5)
        await e1._advance(hass, wednesday, 9)
        await e1._report(hass, "external", target=21)
        await e1._advance(hass, wednesday, 120)
        if contact:
            hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, wednesday, 10)
        if ui:
            await hass.services.async_call(
                "climate",
                "set_temperature",
                {"temperature": 24},
                target={"entity_id": "climate.radiator"},
                context=Context(user_id=hass_admin_user.id),
                blocking=True,
            )
            await hass.async_block_till_done()
        await e1._report(hass, "external", target=24)
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 30)
        if contact:
            hass.states.async_set(WINDOW, "off")
        await e1._advance(hass, wednesday, 10)
        result = writes(mqtt_mock)
        manual = entry.runtime_data.schedule_members()[0]["manual"]
        final = await settle_after_interval(hass, mqtt_mock, wednesday, entry)
        assert final == [24]
        assert not result and manual == 24
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
