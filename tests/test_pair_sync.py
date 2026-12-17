"""Verify the complete HA service → MQTT report → peer command path in both directions."""

import pytest

from tests.test_mqtt import TOPIC, _advance, _commands, _report, _setup_room

CLIMATES = ("climate.radiator", "climate.radiator2")
TOPICS = (TOPIC, f"{TOPIC}2")
FIELDS = {
    "preset_mode": ("preset", "preset"),
    "hvac_mode": ("mode", "system_mode"),
    "temperature": ("target", "occupied_heating_setpoint"),
}


@pytest.mark.parametrize("source", [0, 1], ids=["A-to-B", "B-to-A"])
@pytest.mark.parametrize(
    "sync_mode,sync_temperature",
    [(False, False), (True, False), (False, True), (True, True)],
    ids=["independent", "mode", "temperature", "both"],
)
async def test_pair_controls(
    hass, mqtt_mock, freezer, source, sync_mode, sync_temperature
):
    """Run the same controls on either valve, with independent Away temperatures."""
    entry = await _setup_room(
        hass, mqtt_mock, sync_mode=sync_mode, sync_temperature=sync_temperature
    )
    peer = 1 - source
    states = [
        {"mode": "heat", "preset": "manual", "target": 22.5},
        {"mode": "heat", "preset": "auto", "target": 19.5},
    ]
    normal = [22.5, 19.5]
    away = [8, 12]

    def command(index, field, value):
        return (f"{TOPICS[index]}/set/{FIELDS[field][1]}", str(value), 0, False)

    async def confirm(index, field, value):
        state = states[index]
        state[FIELDS[field][0]] = value
        if field == "temperature":
            normal[index] = value
        elif field == "preset_mode":
            state["target"] = away[index] if value == "away" else normal[index]
        await _report(hass, "external", topic=TOPICS[index], **state)

    def check_states():
        for entity, state in zip(CLIMATES, states, strict=True):
            reported = hass.states.get(entity)
            assert reported.state == state["mode"]
            assert reported.attributes["preset_mode"] == state["preset"]
            assert reported.attributes["temperature"] == state["target"]

    for field, value in (
        ("temperature", 23.5),
        ("preset_mode", "away"),
        ("preset_mode", "manual"),
        ("preset_mode", "auto"),
        ("hvac_mode", "off"),
        ("hvac_mode", "heat"),
        ("temperature", 21.5),
    ):
        mqtt_mock.async_publish.reset_mock()
        await hass.services.async_call(
            "climate",
            f"set_{field}",
            {field: value},
            target={"entity_id": CLIMATES[source]},
            blocking=True,
        )
        await hass.async_block_till_done()
        if value == "away":
            await _advance(hass, freezer, 25)
        expected = [command(source, field, value)]
        assert _commands(mqtt_mock) == expected
        check_states()

        await confirm(source, field, value)
        mirror = sync_temperature if field == "temperature" else sync_mode
        if mirror:
            expected.append(command(peer, field, value))
            # Leaving Away restores the normal target, never the Away temperature.
            if value == "manual" and sync_temperature:
                expected.append(command(peer, "temperature", normal[source]))
        if value == "away":
            await _advance(hass, freezer, 25)
        assert _commands(mqtt_mock) == expected
        check_states()

        if mirror:
            await confirm(peer, field, value)
        # A duplicate full report must never echo, including a preset with
        # its own target. Exact MQTT assertions also exclude Schedule writes.
        await _report(hass, "external", topic=TOPICS[peer], **states[peer])
        assert _commands(mqtt_mock) == expected
        check_states()

    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("source", [0, 1], ids=["A-already-away", "B-already-away"])
async def test_window_does_not_restore_a_manually_away_valve(
    hass, mqtt_mock, freezer, source
):
    """Only the E1 automatically set to Away should be restored after airing."""
    entry = await _setup_room(hass, mqtt_mock, sync_mode=True, sync_temperature=True)
    peer = 1 - source
    preset, target = (("manual", 22.5), ("auto", 19.5))[peer]
    topic = TOPICS[peer]
    hass.states.async_set("binary_sensor.window", "on")
    await hass.async_block_till_done()
    # A user selects Away while the room waits for the opening delay.
    # Sync is already paused, so this must not affect the other valve.
    await _report(hass, "external", preset="away", target=8, topic=TOPICS[source])
    await _advance(hass, freezer, 4 * 60 - 1)
    assert not _commands(mqtt_mock)
    await _advance(hass, freezer, 1)
    assert _commands(mqtt_mock) == [(f"{topic}/set/preset", "away", 0, False)]
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external", preset="away", target=12, topic=topic)
    assert not _commands(mqtt_mock)

    hass.states.async_set("binary_sensor.window", "off")
    await _advance(hass, freezer, 20 * 60 - 1)
    assert all(
        cmd[0].endswith("/external_temperature_input") for cmd in _commands(mqtt_mock)
    )
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, freezer, 1)
    await _report(hass, "external", preset=preset, target=target, topic=topic)
    assert _commands(mqtt_mock) == [
        (f"{topic}/set/preset", preset, 0, False),
        (f"{topic}/set/occupied_heating_setpoint", str(target), 0, False),
    ]
    assert hass.states.get(CLIMATES[source]).attributes["preset_mode"] == "away"
    assert hass.states.get(CLIMATES[source]).attributes["temperature"] == 8
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("source", [0, 1], ids=["A-to-B", "B-to-A"])
@pytest.mark.parametrize("action", ["off", "away"])
async def test_setpoint_ack_with_independent_mode_change(
    hass, mqtt_mock, source, action
):
    """Confirming the mirrored temperature must not swallow a separate mode edit."""
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    presets = ("manual", "auto")
    origin, peer = TOPICS[source], TOPICS[1 - source]
    await _report(hass, "external", topic=origin, preset=presets[source], target=23)
    assert _commands(mqtt_mock) == [
        (f"{peer}/set/occupied_heating_setpoint", "23.0", 0, False)
    ]
    mqtt_mock.async_publish.reset_mock()

    # A single state report confirms 23 °C AND the peer's physical mode change.
    mode = "off" if action == "off" else "heat"
    preset = "away" if action == "away" else presets[1 - source]
    await _report(hass, "external", topic=peer, mode=mode, preset=preset, target=23)
    field = "system_mode" if action == "off" else "preset"
    assert _commands(mqtt_mock) == [(f"{origin}/set/{field}", action, 0, False)]
    mqtt_mock.async_publish.reset_mock()
    await _report(
        hass,
        "external",
        topic=origin,
        mode=mode,
        preset="away" if action == "away" else presets[source],
        target=5 if action == "away" else 23,
    )
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("source", [0, 1], ids=["A-to-B", "B-to-A"])
@pytest.mark.parametrize("edit", [False, True], ids=["restored", "dial"])
async def test_split_manual_ack_after_away(hass, mqtt_mock, source, edit):
    """A peer may report its previous normal setpoint before accepting the new one."""
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    origin, peer = TOPICS[source], TOPICS[1 - source]
    old_target = (22.5, 19.5)[1 - source]
    for topic in (origin, peer):
        await _report(hass, "external", topic=topic, preset="away", target=5)
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external", topic=origin, preset="manual", target=23)
    assert _commands(mqtt_mock) == [
        (f"{peer}/set/preset", "manual", 0, False),
        (f"{peer}/set/occupied_heating_setpoint", "23.0", 0, False),
    ]
    mqtt_mock.async_publish.reset_mock()
    if edit:
        # A distinct dial change is an edit even while 23°C is in flight.
        await _report(hass, "external", topic=peer, preset="manual", target=5)
        await _report(hass, "external", topic=peer, preset="manual", target=24.5)
        assert _commands(mqtt_mock) == [
            (f"{origin}/set/occupied_heating_setpoint", "24.5", 0, False)
        ]
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", topic=origin, preset="manual", target=24.5)
    for target in (23,) if edit else (5, old_target, 23):
        await _report(hass, "external", topic=peer, preset="manual", target=target)
        assert not _commands(mqtt_mock)

    # A genuine return to that same value after confirmation is a new edit.
    await _report(hass, "external", topic=peer, preset="manual", target=old_target)
    assert _commands(mqtt_mock) == [
        (f"{origin}/set/occupied_heating_setpoint", str(old_target), 0, False)
    ]
    assert await hass.config_entries.async_unload(entry.entry_id)
