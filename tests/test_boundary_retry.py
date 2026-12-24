"""When two schedule requests are in flight, a second echo must not replace a later edit."""

import pytest
from homeassistant.core import Context

from tests import test_mqtt as e1
from tests import test_schedule
from tests.boundary_feedback import settle_after_interval
from tests.test_check_bound import writes

wednesday = test_schedule.wednesday


@pytest.mark.parametrize("slot", [16, 21])
@pytest.mark.parametrize("retry", [False, True])
async def test_two_pending(hass, hass_admin_user, mqtt_mock, wednesday, retry, slot):
    entry = await e1._setup_e1(
        hass, mqtt_mock, "off", schedule=test_schedule.wed([600, 840, slot])
    )
    try:
        await e1._report(hass, "external", target=22.5)
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert writes(mqtt_mock) == [slot]
        if retry:
            await e1._advance(hass, wednesday, 61)
            assert writes(mqtt_mock) == [slot, slot]
            await e1._advance(hass, wednesday, 1)
            await e1._report(hass, "external", target=slot)
        await e1._advance(hass, wednesday, 1)
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"temperature": 24},
            target={"entity_id": "climate.radiator"},
            context=Context(user_id=hass_admin_user.id),
            blocking=True,
        )
        await hass.async_block_till_done()
        assert writes(mqtt_mock)[-1] == 24
        await e1._report(hass, "external", target=24)
        assert entry.runtime_data.schedule_members()[0]["manual"] == 24
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 7)
        await e1._report(hass, "external", target=slot)
        await e1._advance(hass, wednesday, 10)
        value = entry.runtime_data.schedule_members()[0]["manual"]
        result = writes(mqtt_mock)
        final = await settle_after_interval(hass, mqtt_mock, wednesday, entry)
        assert result == [24]
        assert final == [24]
        assert value == 24
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
