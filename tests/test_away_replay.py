"""Replay split Zigbee2MQTT preset and setpoint reports from paired E1s."""

import pytest

from tests.test_mqtt import TOPIC, _advance, _commands, _report, _setup_room


@pytest.mark.parametrize("first", [0, 1], ids=["t2-to-t3", "t3-to-t2"])
@pytest.mark.parametrize("ack", [True, False], ids=["confirmed", "original-reports"])
async def test_split_away_round_trips(hass, mqtt_mock, freezer, first, ack):
    """One E1 restores its own setpoint, the other stays at 5 °C on each exit."""
    entry = await _setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=23.5
    )
    topics = (TOPIC, f"{TOPIC}2")
    entities = ("climate.radiator", "climate.radiator2")
    recovered, stuck = first, 1 - first
    for entity in entities:
        attrs = hass.states.get(entity).attributes
        assert [
            attrs[k]
            for k in (
                "min_temp",
                "max_temp",
                "target_temp_step",
                "current_temperature",
                "temperature",
            )
        ] == [5, 30, 0.5, 23.8, 23.5]
        assert attrs["preset_mode"] == "manual"
        away = entity.replace("climate.", "number.") + "_away_preset_temperature"
        assert float(hass.states.get(away).state) == 5

    async def report(delay_ms, valve, preset, target, *, mirror=False):
        # Relative gaps preserve the order of the separate device reports.
        await _advance(hass, freezer, delay_ms / 1000)
        assert not _commands(mqtt_mock)
        await _report(
            hass, "external", preset=preset, target=target, topic=topics[valve]
        )
        expected = []
        if mirror:
            expected.append((f"{topics[1 - valve]}/set/preset", preset, 0, False))
        assert _commands(mqtt_mock) == expected
        mqtt_mock.async_publish.reset_mock()

    async def check_recovery(preset, elapsed_ms):
        # The grace period starts on this E1's own exit from Away.
        await _advance(hass, freezer, (4000 - elapsed_ms) / 1000)
        assert not _commands(mqtt_mock)
        await _advance(hass, freezer, 1)
        assert _commands(mqtt_mock) == [
            (f"{topics[stuck]}/set/occupied_heating_setpoint", "23.5", 0, False)
        ]
        # Sending a command is not an acknowledgement from the device.
        for valve, target in ((stuck, 5), (recovered, 23.5)):
            attrs = hass.states.get(entities[valve]).attributes
            assert attrs["preset_mode"] == preset
            assert attrs["temperature"] == target
        mqtt_mock.async_publish.reset_mock()
        if ack:
            await report(0, stuck, preset, 23.5)
            assert hass.states.get(entities[stuck]).attributes["temperature"] == 23.5

    # Both heads publish 5 °C while still reporting Manual. Neither setpoint
    # should reach the other head before the delayed Away reports arrive.
    await report(0, recovered, "manual", 5)
    await report(555, stuck, "manual", 5)
    await report(678, recovered, "away", 5, mirror=True)
    await report(2350, stuck, "away", 5)
    await report(5134, stuck, "auto", 5, mirror=True)
    await report(1282, recovered, "away", 23.5)
    await report(1196, recovered, "auto", 23.5)
    await check_recovery("auto", 1282 + 1196)

    # The second cycle starts in Auto, with the opposite head initiating Away.
    await report(39862 - 5000, stuck, "away", 5, mirror=True)
    await report(1336, recovered, "auto", 5)
    await report(1197, recovered, "away", 5)
    await report(4471, stuck, "auto", 5, mirror=True)
    await report(1335, recovered, "away", 23.5)
    await report(1196, recovered, "auto", 23.5)
    await check_recovery("auto", 1335 + 1196)

    # Replay the original reports without synthetic feedback in the no-ACK case.
    await report(11987 - 5000, stuck, "manual", 23.5 if ack else 5, mirror=True)
    await report(2541, recovered, "manual", 23.5)
    await report(141562, stuck, "away", 5, mirror=True)
    await report(1570, recovered, "manual", 5)
    await report(1196, recovered, "away", 5)
    await report(4808, recovered, "away", 23.5)
    await report(1196, recovered, "manual", 23.5, mirror=True)
    await report(3221, stuck, "manual", 5)
    await check_recovery("manual", 0)
    await _advance(hass, freezer, 6)
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


def _setpoints(mqtt_mock):
    return [
        (topic.removesuffix("/set/occupied_heating_setpoint"), float(value))
        for topic, value, *_ in _commands(mqtt_mock)
        if topic.endswith("/set/occupied_heating_setpoint")
    ]


async def test_manual_exit_with_delayed_away_report(hass, mqtt_mock, freezer):
    """Second recording. The other radiator enters Away first, exits last."""
    entry = await _setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=23.5
    )
    t2, t3 = TOPIC, f"{TOPIC}2"
    for gap_ms, topic, preset, value in (
        (0, t3, "manual", 5),
        (1187, t3, "away", 5),
        (569, t2, "manual", 5),
        (3011, t2, "away", 5),
        (7112, t2, "manual", 5),
        (1107, t3, "away", 23.5),
        (1180, t3, "manual", 23.5),
    ):
        await _advance(hass, freezer, gap_ms / 1000)
        await _report(hass, "external", topic=topic, preset=preset, target=value)
        assert not _setpoints(mqtt_mock)
    await _advance(hass, freezer, 2.713)
    assert _commands(mqtt_mock) == [
        (f"{t2}/set/preset", "away", 0, False),
        (f"{t3}/set/preset", "manual", 0, False),
        (f"{t2}/set/occupied_heating_setpoint", "23.5", 0, False),
    ]
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("source", [0, 1], ids=["t2-to-t3", "t3-to-t2"])
@pytest.mark.parametrize(
    "change", ["both-stuck", "new-edit", "reenter", "open", "offline"]
)
async def test_both_stuck_or_interrupted(hass, mqtt_mock, freezer, source, change):
    """Old pending commands must not block recovery or overwrite a newer edit."""
    entry = await _setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=23.5
    )
    topics = (TOPIC, f"{TOPIC}2")
    first, second = topics[source], topics[1 - source]
    for value in (24.5, 23.5):
        await _report(hass, "external", topic=first, target=value)
    assert _setpoints(mqtt_mock) == [(second, 24.5), (second, 23.5)]
    mqtt_mock.async_publish.reset_mock()
    for preset in ("away", "manual"):
        for topic in (first, second):
            await _report(hass, "external", topic=topic, preset=preset, target=5)
    await _advance(hass, freezer, 2)
    assert not _setpoints(mqtt_mock)
    expected = []
    if change == "both-stuck":
        expected = [(first, 23.5), (second, 23.5)]
    elif change == "new-edit":
        await _report(hass, "external", topic=first, target=26)
        expected = [(second, 26)]
    elif change == "reenter":
        for topic in (first, second):
            await _report(hass, "external", topic=topic, preset="away", target=5)
    elif change == "open":
        hass.states.async_set("binary_sensor.window", "on")
    else:
        for name in ("climate.radiator", "climate.radiator2"):
            hass.states.async_set(name, "unavailable")
    await _advance(hass, freezer, 3)
    assert sorted(_setpoints(mqtt_mock)) == sorted(expected)
    mqtt_mock.async_publish.reset_mock()
    for topic, target in expected:
        await _report(hass, "external", topic=topic, target=target)
    await _advance(hass, freezer, 31)
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(("target", "delay"), [(5, 30), (12.5, 5)])
async def test_real_dial_at_away_temperature(hass, mqtt_mock, freezer, target, delay):
    """The same number without an Away report is a valid, synchronized edit."""
    entry = await _setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=23.5
    )
    other = f"{TOPIC}2"
    await _report(hass, "external", target=23.5, away_target=target)
    await _report(hass, "external", target=target, away_target=target)
    await _advance(hass, freezer, delay - 1)
    assert not _commands(mqtt_mock)
    await _advance(hass, freezer, 1)
    assert _setpoints(mqtt_mock) == [(other, target)]
    await _report(hass, "external", topic=other, target=target)
    await _advance(hass, freezer, 6)
    assert _setpoints(mqtt_mock) == [(other, target)]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_per_valve_targets_with_mode_only_sync(hass, mqtt_mock, freezer):
    """The E1s have different Away presets and normal temperatures."""
    entry = await _setup_room(hass, mqtt_mock, sync_mode=True, sync_temperature=False)
    other = f"{TOPIC}2"
    for topic, preset, normal, frost in (
        (TOPIC, "manual", 22.5, 12.5),
        (other, "auto", 19.5, 8),
    ):
        for value in (normal, frost):
            await _report(
                hass,
                "external",
                topic=topic,
                preset=preset,
                target=value,
                away_target=frost,
            )
        # The second E1 takes much longer to acknowledge the mirrored preset.
        await _advance(hass, freezer, 1 if topic == TOPIC else 23)
        await _report(
            hass,
            "external",
            topic=topic,
            preset="away",
            target=frost,
            away_target=frost,
        )
    for topic, frost in ((other, 8), (TOPIC, 12.5)):
        await _report(hass, "external", topic=topic, target=frost, away_target=frost)
    await _advance(hass, freezer, 5)
    assert sorted(_setpoints(mqtt_mock)) == [(TOPIC, 22.5), (other, 19.5)]
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("returned", [23.5, 25])
async def test_combined_exit_command_ignored_in_away(
    hass, mqtt_mock, freezer, returned
):
    """Retry a mirrored target once if the E1 only accepted the preset."""
    entry = await _setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=23.5
    )
    other = f"{TOPIC}2"
    for topic in (TOPIC, other):
        await _report(hass, "external", topic=topic, preset="away", target=5)
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external", target=returned)
    assert _commands(mqtt_mock) == [
        (f"{other}/set/preset", "manual", 0, False),
        (f"{other}/set/occupied_heating_setpoint", str(float(returned)), 0, False),
    ]
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, freezer, 7)
    assert not _commands(mqtt_mock)
    await _report(hass, "external", topic=other, target=5)
    await _advance(hass, freezer, 5)
    assert _setpoints(mqtt_mock) == [(other, returned)]
    await _report(hass, "external", topic=other, target=returned)
    await _advance(hass, freezer, 31)
    assert _setpoints(mqtt_mock) == [(other, returned)]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_slow_preset_ack_cannot_echo_frost(hass, mqtt_mock, freezer):
    entry = await _setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=23.5
    )
    other = f"{TOPIC}2"
    await _report(hass, "external", preset="away", target=5)
    await _report(hass, "external", topic=other, target=5)
    await _advance(hass, freezer, 24)
    await _report(hass, "external", topic=other, target=5, preset="away")
    assert _commands(mqtt_mock) == [(f"{other}/set/preset", "away", 0, False)]
    for topic in (other, TOPIC):
        await _report(hass, "external", topic=topic, target=5)
    await _advance(hass, freezer, 5)
    assert sorted(_setpoints(mqtt_mock)) == [(TOPIC, 23.5), (other, 23.5)]
    assert await hass.config_entries.async_unload(entry.entry_id)
