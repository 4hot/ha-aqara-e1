"""An old schedule reply may inherit context before the new temperature arrives."""

import pytest
from homeassistant.core import Context

from tests import test_mqtt as e1
from tests import test_schedule
from tests.boundary_feedback import settle_after_interval
from tests.test_check_away_fraction import target_writes
from tests.test_pair_sync import CLIMATES, TOPICS

wednesday = test_schedule.wednesday


@pytest.mark.parametrize("lag", [1, 6], ids=["first-1s", "first-6s"])
@pytest.mark.parametrize("override", [False, True], ids=["baseline-22.5", "manual-25"])
@pytest.mark.parametrize("ack", [False, True], ids=["no-reply", "ack-24"])
@pytest.mark.parametrize("origin", [0, 1], ids=["A-to-B", "B-to-A"])
async def test_schedule_first_reply(
    hass, hass_admin_user, mqtt_mock, wednesday, lag, override, ack, origin
):
    """Issue a direct command to one E1, deliver the earlier schedule ACK first."""
    entry = await e1._setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=22.5
    )
    source, peer = TOPICS[origin], TOPICS[1 - origin]
    climate = CLIMATES[origin]
    try:
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, "schedule": test_schedule.wed([600, 840, 16])},
        )
        await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert [v for k, v in target_writes(mqtt_mock)] == [16, 16]
        if override:
            await e1._report(hass, "external", target=16, topic=peer)
            await e1._report(hass, "external", target=25, topic=source)
            await e1._report(hass, "external", target=25, topic=peer)
            assert [x["manual"] for x in entry.runtime_data.schedule_members()] == [
                25,
                25,
            ]
        await e1._advance(hass, wednesday, 1)
        mqtt_mock.async_publish.reset_mock()
        user = Context(user_id=hass_admin_user.id)
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"temperature": 24},
            target={"entity_id": climate},
            context=user,
            blocking=True,
        )
        await hass.async_block_till_done()
        assert target_writes(mqtt_mock) == [
            (source + "/set/occupied_heating_setpoint", 24)
        ]
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, lag)
        await e1._report(hass, "external", target=16, topic=source)
        inherited = hass.states.get(climate).context.id == user.id
        assert inherited == (lag == 1)
        manual = [x["manual"] for x in entry.runtime_data.schedule_members()]
        writes = target_writes(mqtt_mock)
        if ack:
            await e1._report(hass, "external", target=24, topic=source)
        final = await settle_after_interval(hass, mqtt_mock, wednesday, entry)
        wanted = 24 if ack else (25 if override else 22.5)
        assert not any(v == 16 for k, v in writes) and final == [wanted, wanted], (
            writes,
            manual,
            inherited,
            final,
            target_writes(mqtt_mock),
        )
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
