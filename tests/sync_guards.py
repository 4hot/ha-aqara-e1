"""Common MQTT assertions for paired E1s during pauses and room reloads."""

from tests import test_mqtt as e1
from tests.test_disable import _heating_writes
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_room_api import _get, _save


async def check_delayed_off(hass, mqtt_mock, freezer, entry, which, lag):
    """Off after a sudden minimum must stay local until the 30-second deadline."""
    source, peer = TOPICS[which], TOPICS[1 - which]
    await e1._report(hass, "external", topic=source, target=5, mode="off")
    await e1._advance(hass, freezer, 1)
    writes = _heating_writes(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
    if lag < 30:
        assert not writes, writes
    else:
        assert (f"{peer}/set/system_mode", "off") in writes, writes


async def _edit_room(hass, entry, change, hass_ws_client, entity_registry):
    """Use a real settings save or rename. Keep the existing room in the control."""
    room = entry.runtime_data
    if change == "settings":
        ws = await hass_ws_client()
        draft = await _get(ws, entry.entry_id)
        draft["settings"]["fallback_delay"] = 9
        result = await _save(ws, draft)
        assert result["success"], result
    elif change == "rename":
        entity_registry.async_update_entity(
            "number.radiator", new_entity_id="number.renamed"
        )
    else:
        assert change == "control"
        return
    await hass.async_block_till_done()
    assert entry.runtime_data is not room


async def check_mirror_ack(
    hass,
    mqtt_mock,
    freezer,
    which,
    change,
    hass_ws_client,
    entity_registry,
    *,
    field,
    reports,
):
    """Send two quick edits, then deliver both peer confirmations after a room edit."""
    entry = await e1._setup_room(
        hass, mqtt_mock, initial_target=23.5, sync_mode=True, sync_temperature=True
    )
    source, peer = TOPICS[which], TOPICS[1 - which]

    async def report_both(topic):
        for state, _ in reports:
            await e1._report(hass, "external", topic=topic, **state)
            await e1._advance(hass, freezer, 1)

    await report_both(source)
    assert _heating_writes(mqtt_mock) == [
        (f"{peer}/set/{field}", payload) for _, payload in reports
    ]
    await _edit_room(hass, entry, change, hass_ws_client, entity_registry)
    latest = hass.states.get(CLIMATES[which])
    if field == "system_mode":
        assert latest.state == "heat"
    else:
        assert latest.attributes["temperature"] == 25
    mqtt_mock.async_publish.reset_mock()
    await e1._advance(hass, freezer, 1)
    await report_both(peer)
    writes = _heating_writes(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not writes, writes
