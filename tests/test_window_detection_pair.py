"""Reproduce the two E1 Window detection confirmations seen on t2 and t3."""

import pytest
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir

from custom_components.aqara_e1 import window_detection
from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.window_detection import FIELD
from tests.test_mqtt import _advance
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _controller, _discover, _room, _state
from tests.test_window_detection import _issue, _sent


@pytest.fixture
async def handoff(hass, mqtt_mock, freezer):
    """Release both detectors in one save, recording even transient Repairs."""
    async with _room(hass, mqtt_mock) as entry:
        for i in (0, 1):
            await _discover(hass, i, FIELD, "on")
        await _advance(hass, freezer, 35)
        for i in (0, 1):
            await _state(hass, i, FIELD, "off")
        heads = [_controller(entry, i) for i in (0, 1)]
        keys = [head.key for head in heads]
        members = {head.recovery.detector.uid: {FIELD: "ignore"} for head in heads}
        created = []

        @callback
        def record(event):
            data = event.data
            if data["domain"] == DOMAIN and data["action"] == "create":
                created.append(data["issue_id"])

        unsub = hass.bus.async_listen(ir.EVENT_REPAIRS_ISSUE_REGISTRY_UPDATED, record)
        expected = sorted((f"{topic}/set/{FIELD}", "on") for topic in TOPICS)
        mqtt_mock.async_publish.reset_mock()
        try:
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, "protection": {"members": members}}
            )
            await hass.async_block_till_done()
            assert sorted(_sent(mqtt_mock)) == expected
            yield keys, created
            await _advance(hass, freezer, 80)
            assert sorted(_sent(mqtt_mock)) == expected
            assert not any(_issue(hass, key) for key in keys)
        finally:
            unsub()


async def test_t2_t3_delayed_confirmations(hass, freezer, handoff):
    """Neither ~6.93 s nor ~7.69 s should create even a short-lived warning."""
    assert window_detection._CONFIRM_SECONDS == 15
    keys, created = handoff
    await _advance(hass, freezer, 5.1)
    assert not created
    await _advance(hass, freezer, 1.83)
    await _state(hass, 0, FIELD, "on")
    assert not created
    await _advance(hass, freezer, 0.76)
    await _state(hass, 1, FIELD, "on")
    await _advance(hass, freezer, 10)
    assert not created
    assert not any(_issue(hass, key) for key in keys)


@pytest.mark.parametrize("late", [0, 1], ids=["t2-late", "t3-late"])
async def test_late_confirmation_after_peer_success(hass, freezer, handoff, late):
    """Only the still-silent head warns. A duplicate peer ON cannot clear it."""
    keys, created = handoff
    peer = 1 - late
    await _advance(hass, freezer, 7)
    await _state(hass, peer, FIELD, "on")
    await _advance(hass, freezer, 7)
    assert not created
    await _advance(hass, freezer, 2)
    assert created == [f"detector_recovery_{keys[late]}"]
    await _state(hass, peer, FIELD, "on")
    assert _issue(hass, keys[late]).is_persistent
    assert not _issue(hass, keys[peer])
    await _advance(hass, freezer, 10)
    await _state(hass, late, FIELD, "on")
    assert not _issue(hass, keys[late])


async def test_both_late_reverse_order(hass, freezer, handoff):
    """Two outstanding Repairs must be resolved separately, even in reverse order."""
    keys, created = handoff
    await _advance(hass, freezer, 16)
    assert sorted(created) == sorted(f"detector_recovery_{key}" for key in keys)
    await _state(hass, 1, FIELD, "on")
    assert not _issue(hass, keys[1])
    assert _issue(hass, keys[0]).is_persistent
    await _advance(hass, freezer, 20)
    await _state(hass, 0, FIELD, "on")
    assert not _issue(hass, keys[0])
