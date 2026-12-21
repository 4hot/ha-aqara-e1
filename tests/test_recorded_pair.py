"""Replay the order of the t2 and t3 reports from 21 December 2026."""

from tests.test_mqtt import TOPIC, _advance, _commands, _report, _setup_room
from tests.test_schedule import expected, setpoints


async def test_two_brief_openings_before_slot(hass, mqtt_mock, freezer):
    """Two quick closes cancel airing. The first schedule reply comes from t3."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-12-21 18:51:56+00:00")
    # Only the start of the interval is relevant to this recording.
    plan = {"enabled": True, "week": [[[1200, 1440, 23]], [], [], [], [], [], []]}
    entry = await _setup_room(
        hass,
        mqtt_mock,
        initial_target=23.5,
        sync_temperature=True,
        sync_mode=True,
    )
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "schedule": plan}
    )
    await hass.async_block_till_done()
    valves = entry.runtime_data.controllers.values()
    for seconds, opened in [(0, True), (8, False), (8, True), (3, False)]:
        await _advance(hass, freezer, seconds)
        hass.states.async_set("binary_sensor.window", "on" if opened else "off")
        await hass.async_block_till_done()
        assert all(
            v.windows.phase == ("waiting_open" if opened else "idle") for v in valves
        )
    await _advance(hass, freezer, 465)
    assert sorted(setpoints(mqtt_mock)) == sorted([expected(23), expected(23, "2")])
    for delay, topic in [(1.5, TOPIC + "2"), (2.4, TOPIC)]:
        await _advance(hass, freezer, delay)
        await _report(hass, "external", target=23, topic=topic)
    await _advance(hass, freezer, 35)
    assert len(setpoints(mqtt_mock)) == 2
    assert not any(
        t.endswith(("/preset", "/system_mode", "/schedule"))
        for t, *_ in _commands(mqtt_mock)
    )
    assert all(v.windows.saved is None for v in valves)
    assert await hass.config_entries.async_unload(entry.entry_id)
