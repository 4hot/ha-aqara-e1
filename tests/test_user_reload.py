"""Unrelated room edits must not turn a late schedule reply into a dial edit."""

import pytest
from homeassistant.core import Context

from tests import test_mqtt as e1
from tests import test_schedule
from tests.boundary_feedback import settle_after_interval
from tests.sync_guards import _edit_room
from tests.test_check_away_fraction import target_writes

wednesday = test_schedule.wednesday


@pytest.mark.parametrize("change", ["control", "settings", "rename"])
@pytest.mark.parametrize("lag", [10, 50])
async def test_ui_echo_reload(
    hass,
    hass_admin_user,
    mqtt_mock,
    wednesday,
    change,
    lag,
    hass_ws_client,
    entity_registry,
):
    slot = 16
    entry = await e1._setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=22.5
    )
    try:
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, "schedule": test_schedule.wed([600, 840, slot])},
        )
        await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert sorted(v for k, v in target_writes(mqtt_mock)) == [slot, slot]
        peer = e1.TOPIC + "2"
        await e1._report(hass, "external", target=slot, topic=peer)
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
        await e1._report(hass, "external", target=24)
        assert target_writes(mqtt_mock)[-1] == (
            peer + "/set/occupied_heating_setpoint",
            24,
        )
        await e1._report(hass, "external", target=24, topic=peer)
        assert [x["manual"] for x in entry.runtime_data.schedule_members()] == [24, 24]
        await _edit_room(hass, entry, change, hass_ws_client, entity_registry)
        await e1._advance(hass, wednesday, 6)
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, lag - 6)
        await e1._report(hass, "external", target=slot)
        inherited = (
            hass.states.get("climate.radiator").context.user_id == hass_admin_user.id
        )
        manual = [x["manual"] for x in entry.runtime_data.schedule_members()]
        writes = target_writes(mqtt_mock)
        final = await settle_after_interval(hass, mqtt_mock, wednesday, entry)
        assert not inherited
        assert final == [24, 24], (final, manual, writes)
        assert writes == [(e1.TOPIC + "/set/occupied_heating_setpoint", 24)]
        assert manual == [24, 24]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
