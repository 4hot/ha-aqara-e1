"""A new explicit HA edit should beat an older outstanding mirrored temperature."""

import pytest
from homeassistant.core import Context

from tests import test_mqtt as e1
from tests.test_check_away_fraction import target_writes
from tests.test_pair_sync import CLIMATES, TOPICS


@pytest.mark.parametrize("choice,delay", [(24, 3), (23, 3), (24, 31)])
async def test_explicit_peer_edit(
    hass, hass_admin_user, mqtt_mock, freezer, choice, delay
):
    entry = await e1._setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=22.5
    )
    try:
        mqtt_mock.async_publish.reset_mock()
        for value in (24, 25):
            await e1._report(hass, "external", target=value, topic=TOPICS[0])
            await e1._advance(hass, freezer, 1)
        assert [x[1] for x in target_writes(mqtt_mock)] == [24, 25]
        await e1._report(hass, "external", target=25, topic=TOPICS[1])
        assert all(hass.states.get(x).attributes["temperature"] == 25 for x in CLIMATES)
        await e1._advance(hass, freezer, delay)
        mqtt_mock.async_publish.reset_mock()
        user = Context(user_id=hass_admin_user.id)
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"temperature": choice},
            target={"entity_id": CLIMATES[1]},
            context=user,
            blocking=True,
        )
        await hass.async_block_till_done()
        assert target_writes(mqtt_mock) == [
            (TOPICS[1] + "/set/occupied_heating_setpoint", choice)
        ]
        mqtt_mock.async_publish.reset_mock()
        if choice == 23:
            # Core may attach the new context to an older 24 °C reply, too.
            await e1._report(hass, "external", target=24, topic=TOPICS[1])
            assert hass.states.get(CLIMATES[1]).context.id == user.id
            assert not target_writes(mqtt_mock)
        await e1._report(hass, "external", target=choice, topic=TOPICS[1])
        assert hass.states.get(CLIMATES[1]).context.id == user.id
        await e1._advance(hass, freezer, 32)
        assert target_writes(mqtt_mock) == [
            (TOPICS[0] + "/set/occupied_heating_setpoint", choice)
        ]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
