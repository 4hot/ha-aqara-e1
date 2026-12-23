"""A second manual choice can equal the pending schedule target of the other E1."""

import pytest
from homeassistant.core import Context

from tests import test_mqtt as e1
from tests import test_schedule
from tests.boundary_feedback import settle_after_interval
from tests.test_check_away_fraction import target_writes
from tests.test_pair_sync import CLIMATES, TOPICS

wednesday = test_schedule.wednesday


async def _select(hass, user, mqtt_mock, clock, origin, value):
    """Confirm a direct HA edit on its origin. Leave the mirror outstanding."""
    context = Context(user_id=user.id)
    mqtt_mock.async_publish.reset_mock()
    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"temperature": value},
        target={"entity_id": CLIMATES[origin]},
        context=context,
        blocking=True,
    )
    await hass.async_block_till_done()
    await e1._advance(hass, clock, 1)
    await e1._report(hass, "external", target=value, topic=TOPICS[origin])
    assert hass.states.get(CLIMATES[origin]).context.id == context.id
    assert target_writes(mqtt_mock) == [
        (TOPICS[index] + "/set/occupied_heating_setpoint", value)
        for index in (origin, 1 - origin)
    ]
    mqtt_mock.async_publish.reset_mock()


@pytest.mark.parametrize(
    "origin,slot,peer_replied,ack_second",
    [
        (origin, slot, replied, second)
        for origin in (0, 1)
        for slot in (16, 21)
        for replied, second in ((False, 14), (True, 14), (False, 70))
    ]
    + [(0, 16, False, second) for second in (58, 59, 60, 61, 62, 63, 65)],
)
async def test_manual_reselect(
    hass, hass_admin_user, mqtt_mock, wednesday, origin, slot, peer_replied, ack_second
):
    """No correction or bounce, including either side of the schedule timeout."""
    entry = await e1._setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=22.5
    )
    peer = TOPICS[1 - origin]
    try:
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, "schedule": test_schedule.wed([600, 840, slot])},
        )
        await hass.async_block_till_done()
        mqtt_mock.async_publish.reset_mock()
        await e1._advance(hass, wednesday, 9)
        assert [v for _, v in target_writes(mqtt_mock)] == [slot, slot]
        await e1._report(hass, "external", target=slot, topic=TOPICS[origin])
        if peer_replied:
            await e1._report(hass, "external", target=slot, topic=peer)
        # Start the first manual edit at t=2. Both valves confirm it by t=4.
        await e1._advance(hass, wednesday, 2)
        await _select(hass, hass_admin_user, mqtt_mock, wednesday, origin, 25)
        await e1._advance(hass, wednesday, 1)
        await e1._report(hass, "external", target=25, topic=peer)
        assert [x["manual"] for x in entry.runtime_data.schedule_members()] == [25, 25]
        assert not target_writes(mqtt_mock)
        # Leave one second for each valve to acknowledge the second edit.
        await e1._advance(hass, wednesday, ack_second - 6)
        await _select(hass, hass_admin_user, mqtt_mock, wednesday, origin, slot)
        await e1._advance(hass, wednesday, 1)
        await e1._report(hass, "external", target=slot, topic=peer)
        assert not target_writes(mqtt_mock)
        assert [x["manual"] for x in entry.runtime_data.schedule_members()] == [
            slot,
            slot,
        ]
        final = await settle_after_interval(hass, mqtt_mock, wednesday, entry)
        assert final == [slot, slot]
        assert not target_writes(mqtt_mock)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("origin", [0, 1])
@pytest.mark.parametrize("newer_on_peer", [True, False])
async def test_stale_mirror(
    hass, hass_admin_user, mqtt_mock, wednesday, origin, newer_on_peer
):
    """A later choice on either E1 retires the unconfirmed slot mirror."""
    entry = await e1._setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=22.5
    )
    peer = 1 - origin
    try:
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, "schedule": test_schedule.wed([600, 840, 16])},
        )
        await hass.async_block_till_done()
        await e1._advance(hass, wednesday, 9)
        await e1._report(hass, "external", target=16, topic=TOPICS[origin])
        await _select(hass, hass_admin_user, mqtt_mock, wednesday, origin, 25)
        await e1._report(hass, "external", target=25, topic=TOPICS[peer])
        await _select(hass, hass_admin_user, mqtt_mock, wednesday, origin, 16)
        # Do not let the 16 °C echo on the peer undo a later manual edit,
        # even if its own 23 °C mirror has not reached the other valve.
        latest = peer if newer_on_peer else origin
        await _select(hass, hass_admin_user, mqtt_mock, wednesday, latest, 23)
        await e1._report(hass, "external", target=16, topic=TOPICS[peer])
        assert entry.runtime_data.schedule_members()[latest]["manual"] == 23
        assert all(t != 16 for _, t in target_writes(mqtt_mock))
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
