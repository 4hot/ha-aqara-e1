"""Preserve an explicit OFF when the other native Schedule does not answer."""

import asyncio

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import label_registry

from custom_components.aqara_e1 import schedule
from tests import test_schedule_recovery
from tests.test_panel import _week
from tests.test_room_api import _get, _message
from tests.test_schedule_recovery import CLIMATES, TOPICS, _reply, _writes

schedule_pair = test_schedule_recovery.pair


@pytest.mark.parametrize("index", [0, 1], ids=["first", "second"])
@pytest.mark.parametrize(
    "case", ["direct", "label", "all", "denied", "other", "both", "late"]
)
async def test_manual_schedule_off(
    hass,
    schedule_pair,
    mqtt_mock,
    hass_admin_user,
    hass_read_only_user,
    entity_registry,
    index,
    case,
):
    """Check user intent, actual dispatch, editor result and the final state."""
    entry, ws, _ = schedule_pair
    switch = schedule.native_switch(hass, CLIMATES[index])
    label = label_registry.async_get(hass).async_create("schedule").label_id
    entity_registry.async_update_entity(switch, labels={label})
    await hass.async_block_till_done()
    draft = await _get(ws, entry.entry_id)
    await ws.send_json_auto_id(_message(draft, schedule=_week()))
    async with asyncio.timeout(3):
        while len(_writes(mqtt_mock)) < 2:
            await asyncio.sleep(0.005)
        assert sorted(_writes(mqtt_mock)) == [(topic, "false") for topic in TOPICS]
        _reply(hass, index, False)
        while schedule.native_state(hass, CLIMATES[index]) is not False:
            await asyncio.sleep(0.005)

    # Let the restore reach MQTT but withhold its reply. A newer OFF should
    # still be reported as a user change, not a failed restore.
    if case == "late":
        async with asyncio.timeout(3):
            while len(_writes(mqtt_mock)) < 3:
                await asyncio.sleep(0.005)
        assert _writes(mqtt_mock)[2:] == [(TOPICS[index], "true")]

    # Repeating the exact same OFF sends MQTT but produces no new state.
    target = {
        "label": {"label_id": label},
        "all": {"entity_id": "all"},
        "other": {"entity_id": "switch.unrelated"},
    }.get(case, {"entity_id": switch})
    user = hass_read_only_user if case == "denied" else hass_admin_user
    request = hass.services.async_call(
        "switch",
        "turn_off",
        target=target,
        blocking=True,
        context=Context(user_id=user.id),
    )
    if case == "denied":
        with pytest.raises(Unauthorized):
            await request
    else:
        await request

    protected = case not in ("denied", "other")
    if protected:
        expected = TOPICS if case == "all" else (TOPICS[index],)
        start = 3 if case == "late" else 2
        assert sorted(_writes(mqtt_mock)[start:]) == sorted(
            (t, "false") for t in expected
        )
        _reply(hass, index, False)
        if case == "both":
            _reply(hass, 1 - index, False)
    else:
        # A denied or unrelated call must not suppress normal recovery.
        async with asyncio.timeout(3):
            while len(_writes(mqtt_mock)) < 3:
                await asyncio.sleep(0.005)
        assert _writes(mqtt_mock)[2:] == [(TOPICS[index], "true")]
        _reply(hass, index, True)

    response = await ws.receive_json()
    if case == "both":
        assert response["success"]
        assert entry.options["schedule"] == _week()
    else:
        assert response["error"]["code"] == "native_active"
        assert response["error"]["members"] == {
            CLIMATES[index]: "changed" if protected else "restored",
            CLIMATES[1 - index]: "unconfirmed",
        }
        assert "schedule" not in entry.options
    assert schedule.native_state(hass, CLIMATES[index]) is (not protected)
    if protected:
        assert sum(v == "true" for _, v in _writes(mqtt_mock)) == int(case == "late")
