"""Save thermostat additions and the room schedule as a single revision."""

import pytest

from tests import test_mqtt as e1
from tests.test_identity import FIRST, SECOND
from tests.test_panel import _week
from tests.test_room_api import _get, _save


@pytest.fixture(autouse=True)
def _outside_weekly_intervals(freezer):
    """Keep normal Wednesday heating commands out of the MQTT assertions."""
    freezer.move_to("2026-01-05 12:00:00+00:00")


async def _draft(hass, ws, entry, native):
    await e1._discover_e1(hass, "2")
    await e1._report(hass, "external", topic=e1.TOPIC + "2", schedule=native == "on")
    if native == "unavailable":
        hass.states.async_set("switch.radiator2", "unavailable")
        await hass.async_block_till_done()
    draft = await _get(ws, entry.entry_id)
    draft["settings"]["thermostats"].append(SECOND)
    draft["settings"]["fallback_delay"] = 12
    return draft


async def _check_saved(hass, ws, entry, result, mqtt_mock, native):
    assert result["success"], result
    await hass.async_block_till_done()
    saved = await _get(ws, entry.entry_id)
    assert saved["version"] == result["result"]["version"]
    assert saved["schedule"] == entry.options["schedule"] == _week(False)
    assert saved["settings"]["fallback_delay"] == entry.options["fallback_delay"] == 12
    assert saved["settings"]["thermostats"] == [FIRST, SECOND]
    (extra,) = entry.options["extra_thermostats"]
    assert extra["climate"] == SECOND
    assert hass.states.is_state("switch.radiator2", native)
    assert not any(topic.endswith("/schedule") for topic, *_ in e1._commands(mqtt_mock))


@pytest.mark.parametrize(
    "before,after", [(True, False), (False, False), (False, True), (True, True)]
)
async def test_combined_changes(hass, hass_ws_client, mqtt_mock, before, after):
    """Only the submitted plan determines whether a new E1 must have Schedule off."""
    entry = await e1._setup_e1(hass, mqtt_mock, "off", schedule=_week(before))
    try:
        ws = await hass_ws_client()
        draft = await _draft(hass, ws, entry, "on")
        original = dict(entry.options)
        mqtt_mock.async_publish.reset_mock()
        result = await _save(ws, draft, schedule=_week(after))
        if after:
            assert result["error"]["code"] == "native_schedule", result
            assert entry.options == original
            assert not e1._commands(mqtt_mock)
        else:
            await _check_saved(hass, ws, entry, result, mqtt_mock, "on")
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("native", ["on", "unavailable", "off"])
async def test_two_step_changes(hass, hass_ws_client, mqtt_mock, native):
    """Disabling HA and adding a valve no longer requires two separate saves."""
    entry = await e1._setup_e1(hass, mqtt_mock, "off", schedule=_week(True))
    try:
        ws = await hass_ws_client()
        draft = await _draft(hass, ws, entry, native)
        original = dict(entry.options)
        mqtt_mock.async_publish.reset_mock()
        if native != "off":
            rejected = await _save(ws, draft)
            assert rejected["error"]["code"] == "native_schedule", rejected
            assert entry.options == original
            assert not e1._commands(mqtt_mock)
        result = await _save(ws, draft, schedule=_week(False))
        await _check_saved(hass, ws, entry, result, mqtt_mock, native)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
