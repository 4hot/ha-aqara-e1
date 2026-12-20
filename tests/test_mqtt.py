"""Exercise Home Assistant's MQTT entities against a simulated E1."""

import json
from datetime import timedelta

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.aqara_e1.const import DOMAIN
from tests.ha import (
    MockConfigEntry,
    async_fire_mqtt_message,
    async_fire_time_changed,
)

TOPIC = "custom-z2m/room/radiator"
SET = f"{TOPIC}/set"
TEMPERATURE = {"unit_of_measurement": "°C", "device_class": "temperature"}


async def _discover_e1(hass, suffix=""):
    """Mirror the command topics and state templates published by Zigbee2MQTT."""
    topic = f"{TOPIC}{suffix}"
    ieee = f"0x{int(suffix or 1):016x}"
    device = {
        "name": f"E1{suffix}",
        "model_id": "SRTS-A01",
        "identifiers": [f"zigbee2mqtt_{ieee}"],
    }
    configs = {
        "switch": {
            "command_topic": f"{topic}/set/schedule",
            "state_topic": topic,
            "payload_on": "true",
            "payload_off": "false",
            "value_template": "{{ value_json.schedule | string | lower }}",
        },
        "select": {
            "options": ["internal", "external"],
            "command_topic": f"{topic}/set/sensor",
            "state_topic": topic,
            "value_template": "{{ value_json.sensor }}",
        },
        "number": {
            "device_class": "temperature",
            "unit_of_measurement": "°C",
            "min": 0,
            "max": 55,
            "command_topic": f"{topic}/set/external_temperature_input",
            "state_topic": topic,
            "value_template": "{{ value_json.external_temperature_input | default('') }}",
        },
        "climate": {
            "min_temp": 5,
            "max_temp": 30,
            "temp_step": 0.5,
            "current_temperature_topic": topic,
            "current_temperature_template": "{{ value_json.local_temperature }}",
            "modes": ["off", "heat"],
            "mode_command_topic": f"{topic}/set/system_mode",
            "mode_state_topic": topic,
            "mode_state_template": "{{ value_json.system_mode }}",
            "temperature_command_topic": f"{topic}/set/occupied_heating_setpoint",
            "temperature_state_topic": topic,
            "temperature_state_template": "{{ value_json.occupied_heating_setpoint }}",
            "preset_modes": ["manual", "auto", "away"],
            "preset_mode_command_topic": f"{topic}/set/preset",
            "preset_mode_state_topic": topic,
            "preset_mode_value_template": "{{ value_json.preset }}",
        },
    }
    away = {
        "default_entity_id": f"number.radiator{suffix}_away_preset_temperature",
        "unique_id": f"{ieee}_away_preset_temperature_zigbee2mqtt",
        "device": device,
        **TEMPERATURE,
        "min": 5,
        "max": 30,
        "step": 0.5,
        "command_topic": f"{topic}/set/away_preset_temperature",
        "state_topic": topic,
        "value_template": "{{ value_json.away_preset_temperature }}",
    }
    async_fire_mqtt_message(
        hass, f"homeassistant/number/{ieee}/away/config", json.dumps(away)
    )
    for domain, config in configs.items():
        field = {
            "select": "sensor",
            "number": "external_temperature_input",
            "switch": "switch_schedule",
        }.get(domain, domain)
        config.update(
            default_entity_id=f"{domain}.radiator{suffix}",
            unique_id=f"{ieee}_{field}_zigbee2mqtt",
            device=device,
        )
        async_fire_mqtt_message(
            hass, f"homeassistant/{domain}/{ieee}/config", json.dumps(config)
        )
    await hass.async_block_till_done()


async def _report(
    hass,
    source,
    mode="heat",
    preset="manual",
    target=22.5,
    topic=TOPIC,
    schedule=False,
    away_target=5,
):
    """Report the E1 state, including the actual sensor selector position."""
    state = {
        "sensor": source,
        "schedule": schedule,
        "system_mode": mode,
        "preset": preset,
        "occupied_heating_setpoint": target,
        "local_temperature": 23.8,
        "away_preset_temperature": away_target,
    }
    async_fire_mqtt_message(hass, topic, json.dumps(state))
    await hass.async_block_till_done()


def _respond(
    hass, mqtt_mock, *, channel=TOPIC, mode="heat", preset="manual", target=22.5
):
    """Reply with a full E1 report after each actual publish."""
    state = {
        "sensor": "external",
        "schedule": False,
        "system_mode": mode,
        "preset": preset,
        "occupied_heating_setpoint": target,
        "local_temperature": 20,
        "away_preset_temperature": 5,
    }

    async def send(topic, payload, *args, **kwargs):
        if topic.startswith(f"{channel}/set/"):
            state[topic.rsplit("/", 1)[-1]] = payload
            async_fire_mqtt_message(hass, channel, json.dumps(state))

    mqtt_mock.async_publish.reset_mock()
    mqtt_mock.async_publish.side_effect = send


def _set_room_inputs(hass):
    hass.states.async_set("sensor.left", "20", TEMPERATURE)
    hass.states.async_set("sensor.right", "21", TEMPERATURE)
    hass.states.async_set("binary_sensor.window", "off")


async def _advance(hass, freezer, seconds):
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup_e1(hass, mqtt_mock, action, **options):
    """Start an entry using the original flat, single-thermostat data format."""
    await _discover_e1(hass)
    await _report(hass, "internal")
    assert hass.states.is_state("number.radiator", "unknown")
    assert hass.states.is_state("select.radiator", "internal")
    assert hass.states.is_state("climate.radiator", "heat")
    _set_room_inputs(hass)
    mqtt_mock.async_publish.reset_mock()
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="0x0000000000000001_climate_zigbee2mqtt",
        data={
            "climate": "climate.radiator",
            "sensor_select": "select.radiator",
            "temperature_input": "number.radiator",
        },
        options={
            "temperature_sensors": ["sensor.left", "sensor.right"],
            "windows": ["binary_sensor.window"],
            "action": action,
            "open_delay": 3,
            "close_delay": 20,
            **options,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    return entry


def _commands(mqtt_mock):
    return [call.args for call in mqtt_mock.async_publish.call_args_list]


@pytest.mark.parametrize("action", ["away", "off"])
async def test_zigbee2mqtt_commands(hass, mqtt_mock, freezer, entity_registry, action):
    """Select external, publish a fractional mean and restore heat after airing."""
    entry = await _setup_e1(hass, mqtt_mock, action)

    def sensor(key):
        return entity_registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.entry_id}_{key}"
        )

    assert hass.states.is_state(sensor("mean"), "20.5")
    phase = sensor("ventilation")
    assert hass.states.is_state(phase, "idle")

    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "external", 0, False)]
    await _report(hass, "external")
    assert _commands(mqtt_mock)[1:] == [
        (f"{SET}/external_temperature_input", "20.5", 0, False)
    ]

    hass.states.async_set("binary_sensor.window", "on")
    await _advance(hass, freezer, 3 * 60 + 1)
    assert hass.states.is_state(phase, "paused")
    if action == "away":
        assert (f"{SET}/preset", "away", 0, False) in _commands(mqtt_mock)
        await _report(hass, "external", preset="away", target=5)
    else:
        assert (f"{SET}/system_mode", "off", 0, False) in _commands(mqtt_mock)
        await _report(hass, "external", mode="off")
    # Both saved states must survive a common reload without overwriting each other.
    assert await hass.config_entries.async_reload(entry.entry_id)
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set("binary_sensor.window", "off")
    await _advance(hass, freezer, 20 * 60 + 1)
    if action == "off":
        assert (f"{SET}/system_mode", "heat", 0, False) in _commands(mqtt_mock)
    assert (f"{SET}/preset", "manual", 0, False) in _commands(mqtt_mock)
    assert (f"{SET}/occupied_heating_setpoint", "22.5", 0, False) in _commands(
        mqtt_mock
    )
    await _report(hass, "external")
    assert hass.states.is_state(phase, "idle")
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_temperature_failover(hass, mqtt_mock, freezer):
    """Use remaining sources, then switch to internal only after a full outage."""
    entry = await _setup_e1(hass, mqtt_mock, "away", fallback_delay=7)
    await _report(hass, "external")
    assert _commands(mqtt_mock)[-1] == (
        f"{SET}/external_temperature_input",
        "20.5",
        0,
        False,
    )
    mqtt_mock.async_publish.reset_mock()

    # With one healthy sensor, even an extended outage must not switch modes.
    hass.states.async_set("sensor.left", "unavailable", TEMPERATURE)
    await _advance(hass, freezer, 8 * 60)
    assert _commands(mqtt_mock) == [
        (f"{SET}/external_temperature_input", "21", 0, False)
    ]
    mqtt_mock.async_publish.reset_mock()

    # Wait longer than the regular refresh period without replaying the old mean.
    hass.states.async_set("sensor.right", "unknown", TEMPERATURE)
    await _advance(hass, freezer, 7 * 60 - 1)
    assert not _commands(mqtt_mock)
    await _advance(hass, freezer, 2)
    assert _commands(mqtt_mock) == [(f"{SET}/sensor", "internal", 0, False)]
    await _report(hass, "internal")

    # A change in the requested mode must bypass the one-minute retry limit.
    await _advance(hass, freezer, 10)
    hass.states.async_set("sensor.left", "19.6", TEMPERATURE)
    await hass.async_block_till_done()
    switched = [
        (f"{SET}/sensor", "internal", 0, False),
        (f"{SET}/sensor", "external", 0, False),
    ]
    assert _commands(mqtt_mock) == switched
    hass.states.async_set("sensor.left", "19.7", TEMPERATURE)
    await hass.async_block_till_done()
    assert _commands(mqtt_mock) == switched
    await _report(hass, "external")
    assert _commands(mqtt_mock) == [
        *switched,
        (f"{SET}/external_temperature_input", "19.7", 0, False),
    ]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def _setup_room(hass, mqtt_mock, *, initial_target=None, **options):
    """Start a pair via the room wizard, with dissimilar presets by default."""
    other = f"{TOPIC}2"
    await _discover_e1(hass)
    await _discover_e1(hass, suffix="2")
    if initial_target is None:
        await _report(hass, "external")
        await _report(hass, "external", preset="auto", target=19.5, topic=other)
    else:
        for topic in (TOPIC, other):
            await _report(hass, "external", topic=topic, target=initial_target)
    _set_room_inputs(hass)
    mqtt_mock.async_publish.reset_mock()

    flow = hass.config_entries.flow
    user = await flow.async_init(DOMAIN, context={"source": "user"})
    temperature = await flow.async_configure(
        user["flow_id"],
        {"climate": ["climate.radiator", "climate.radiator2"], **options},
    )
    assert temperature["step_id"] == "temperature"
    ventilation = await flow.async_configure(
        temperature["flow_id"],
        {"temperature_sensors": ["sensor.left", "sensor.right"], "fallback_delay": 7},
    )
    assert ventilation["step_id"] == "ventilation"
    result = await flow.async_configure(
        ventilation["flow_id"],
        {
            "windows": ["binary_sensor.window"],
            "action": "away",
            "open_delay": 4,
            "close_delay": 20,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    # Enabling sync must not overwrite either E1's existing configuration.
    assert sorted(_commands(mqtt_mock)) == sorted(
        (f"{topic}/set/external_temperature_input", "20.5", 0, False)
        for topic in (TOPIC, other)
    )
    mqtt_mock.async_publish.reset_mock()
    return result["result"]


@pytest.mark.parametrize("sync", [False, True])
async def test_two_radiators_one_room(hass, mqtt_mock, freezer, entity_registry, sync):
    """A window cycle restores each radiator independently, even with sync on."""
    other = f"{TOPIC}2"
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=sync, sync_mode=sync)
    devices = set()
    for climate_id, controller in entry.runtime_data.controllers.items():
        device = entity_registry.async_get(climate_id).device_id
        assert device
        devices.add(device)
        for key in ("mean", "ventilation"):
            sensor = entity_registry.async_get_entity_id(
                "sensor", DOMAIN, f"{controller.key}_{key}"
            )
            assert entity_registry.async_get(sensor).device_id == device
    assert len(devices) == 2

    hass.states.async_set("binary_sensor.window", "on")
    await _advance(hass, freezer, 4 * 60 + 1)
    assert sorted(_commands(mqtt_mock)) == sorted(
        (f"{topic}/set/preset", "away", 0, False) for topic in (TOPIC, other)
    )
    mqtt_mock.async_publish.reset_mock()
    for topic in (TOPIC, other):
        await _report(hass, "external", preset="away", target=5, topic=topic)
    assert not _commands(mqtt_mock)

    # Both saved states must survive a common reload without overwriting each other.
    assert await hass.config_entries.async_reload(entry.entry_id)
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set("binary_sensor.window", "off")
    await _advance(hass, freezer, 20 * 60 + 1)
    restored = [
        command
        for command in _commands(mqtt_mock)
        if not command[0].endswith("/external_temperature_input")
    ]
    assert sorted(restored) == sorted(
        [
            (f"{SET}/preset", "manual", 0, False),
            (f"{SET}/occupied_heating_setpoint", "22.5", 0, False),
            (f"{other}/set/preset", "auto", 0, False),
            (f"{other}/set/occupied_heating_setpoint", "19.5", 0, False),
        ]
    )
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external")
    await _report(hass, "external", preset="auto", target=19.5, topic=other)
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"sync_temperature": True},
        {"sync_mode": True},
        {"sync_temperature": True, "sync_mode": True},
    ],
    ids=["defaults", "temperature", "mode", "both"],
)
async def test_bidirectional_room_sync(hass, mqtt_mock, freezer, options):
    """Each real change should reach only the peer, with no traffic on its ACK."""
    entry = await _setup_room(hass, mqtt_mock, **options)
    devices = [
        {"topic": TOPIC, "mode": "heat", "preset": "manual", "target": 22.5},
        {"topic": TOPIC + "2", "mode": "heat", "preset": "auto", "target": 19.5},
    ]
    properties = {
        "target": "occupied_heating_setpoint",
        "preset": "preset",
        "mode": "system_mode",
    }
    for source, field, value in (
        (0, "target", 23.5),
        (1, "target", 20.5),
        (1, "preset", "away"),
        (0, "preset", "auto"),
        (0, "mode", "off"),
        (1, "mode", "heat"),
    ):
        device, peer = devices[source], devices[1 - source]
        device[field] = value
        await _report(hass, "external", **device)
        option = "sync_temperature" if field == "target" else "sync_mode"
        if options.get(option):
            topic = f"{peer['topic']}/set/{properties[field]}"
            assert _commands(mqtt_mock) == [(topic, str(value), 0, False)]
            mqtt_mock.async_publish.reset_mock()
            peer[field] = value
            await _report(hass, "external", **peer)
        assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_expand_legacy_room_and_recover_independently(
    hass, mqtt_mock, freezer, entity_registry
):
    """Add two E1s via Options and let them acknowledge the switch in any order."""
    entry = await _setup_e1(hass, mqtt_mock, "away")
    await _report(hass, "external")
    for suffix in ("2", "3"):
        await _discover_e1(hass, suffix)
        await _report(hass, "external", topic=TOPIC + suffix)

    async def set_extras(suffixes):
        flow = hass.config_entries.options
        step = await flow.async_init(entry.entry_id)
        await flow.async_configure(step["flow_id"], {"next_step_id": "thermostats"})
        result = await flow.async_configure(
            step["flow_id"],
            {"extra_thermostats": [f"climate.radiator{suffix}" for suffix in suffixes]},
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        step = await flow.async_init(entry.entry_id)
        await flow.async_configure(step["flow_id"], {"next_step_id": "temperature"})
        result = await flow.async_configure(
            step["flow_id"],
            {
                "temperature_sensors": ["sensor.left", "sensor.right"],
                "fallback_delay": 2,
            },
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

    await set_extras(["2", "3"])
    assert len(entry.runtime_data.controllers) == 3
    third_key = entry.runtime_data.controllers["climate.radiator3"].key
    mqtt_mock.async_publish.reset_mock()
    for source in ("sensor.left", "sensor.right"):
        hass.states.async_set(source, "unavailable", TEMPERATURE)
    await _advance(hass, freezer, 120)
    topics = [TOPIC, TOPIC + "2", TOPIC + "3"]
    assert sorted(_commands(mqtt_mock)) == sorted(
        (f"{topic}/set/sensor", "internal", 0, False) for topic in topics
    )
    for topic in topics:
        await _report(hass, "internal", topic=topic)
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set("sensor.left", "23.1", TEMPERATURE)
    await hass.async_block_till_done()
    assert sorted(_commands(mqtt_mock)) == sorted(
        (f"{topic}/set/sensor", "external", 0, False) for topic in topics
    )
    mqtt_mock.async_publish.reset_mock()
    for topic in (topics[1], topics[0], topics[2]):
        await _report(hass, "external", topic=topic)
        assert _commands(mqtt_mock) == [
            (f"{topic}/set/external_temperature_input", "23.1", 0, False)
        ]
        mqtt_mock.async_publish.reset_mock()

    _respond(hass, mqtt_mock, channel=TOPIC + "3")
    await set_extras(["2"])
    assert hass.states.is_state("select.radiator3", "internal")
    assert len(entry.runtime_data.controllers) == 2
    assert (
        entity_registry.async_get_entity_id("sensor", DOMAIN, f"{third_key}_mean")
        is None
    )
    assert entity_registry.async_get("climate.radiator3").platform == "mqtt"
    mqtt_mock.async_publish.reset_mock()
    await _advance(hass, freezer, 301)
    assert sorted(_commands(mqtt_mock)) == sorted(
        (f"{topic}/set/external_temperature_input", "23.1", 0, False)
        for topic in topics[:2]
    )
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_late_reports_and_preset_side_effects(hass, mqtt_mock):
    """Late feedback from a dial turn cannot overwrite the next setting."""
    entry = await _setup_room(hass, mqtt_mock, sync_temperature=True, sync_mode=True)
    other = TOPIC + "2"
    for target in (23.5, 24.5):
        await _report(hass, "external", target=target)
    assert _commands(mqtt_mock) == [
        (f"{other}/set/occupied_heating_setpoint", str(value), 0, False)
        for value in (23.5, 24.5)
    ]
    mqtt_mock.async_publish.reset_mock()
    for target in (23.5, 24.5):
        await _report(hass, "external", preset="auto", target=target, topic=other)
    assert not _commands(mqtt_mock)

    # Changing to Away should not replace regular setpoints with frost protection.
    await _report(hass, "external", preset="away", target=5)
    assert _commands(mqtt_mock) == [(f"{other}/set/preset", "away", 0, False)]
    await _report(hass, "external", preset="away", target=5, topic=other)
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external", preset="manual", target=22.5)
    assert _commands(mqtt_mock) == [
        (f"{other}/set/preset", "manual", 0, False),
        (f"{other}/set/occupied_heating_setpoint", "22.5", 0, False),
    ]
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external", preset="manual", target=24.5, topic=other)
    await _report(hass, "external", preset="manual", target=22.5, topic=other)
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_three_peers_no_startup_or_offline_replay(hass, mqtt_mock):
    """Mirror an edit from a secondary only to peers ready at the time."""
    extra = []
    for suffix in ("2", "3"):
        await _discover_e1(hass, suffix)
        await _report(hass, "external", topic=TOPIC + suffix, target=20.5)
        extra.append(
            {
                "climate": f"climate.radiator{suffix}",
                "sensor_select": f"select.radiator{suffix}",
                "temperature_input": f"number.radiator{suffix}",
                "unique_id": f"0x{int(suffix):016x}_climate_zigbee2mqtt",
            }
        )
    entry = await _setup_e1(
        hass, mqtt_mock, "away", extra_thermostats=extra, sync_temperature=True
    )
    await _report(hass, "external")
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external", target=21.5, topic=TOPIC + "3")
    assert sorted(_commands(mqtt_mock)) == sorted(
        [
            (f"{topic}/set/occupied_heating_setpoint", "21.5", 0, False)
            for topic in (TOPIC, TOPIC + "2")
        ]
    )
    await _report(hass, "external", target=21.5)
    await _report(hass, "external", target=21.5, topic=TOPIC + "2")
    mqtt_mock.async_publish.reset_mock()
    hass.states.async_set("climate.radiator2", "unavailable")
    await hass.async_block_till_done()
    await _report(hass, "external", target=20.5)
    assert _commands(mqtt_mock) == [
        (f"{TOPIC}3/set/occupied_heating_setpoint", "20.5", 0, False)
    ]
    mqtt_mock.async_publish.reset_mock()
    await _report(hass, "external", target=19.5, topic=TOPIC + "2")
    assert not _commands(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_upgrade_legacy_room_title(hass, mqtt_mock):
    """The Integrations gear row must show both names on upgrade without re-pairing."""
    entry = await _setup_room(hass, mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
    for suffix, name in (("", "t2"), ("2", "t3")):
        entity_id = f"climate.radiator{suffix}"
        state = hass.states.get(entity_id)
        hass.states.async_set(
            entity_id, state.state, {**state.attributes, "friendly_name": name}
        )
    original = {k: v for k, v in entry.data.items() if k != "member_title"}
    hass.config_entries.async_update_entry(entry, data=original, title="t2")
    old_options = dict(entry.options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.title == "t2 + t3"
    assert entry.options == old_options
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.title == "t2 + t3"
    hass.config_entries.async_update_entry(entry, title="Гостиная")
    await hass.async_block_till_done()
    assert entry.title == "Гостиная · t2 + t3"
    _respond(hass, mqtt_mock, channel=TOPIC + "2", preset="auto", target=19.5)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "extra_thermostats": []}
    )
    await hass.async_block_till_done()
    assert entry.title == "Гостиная"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_window_indicator_tracks_contacts_before_and_after_pause(
    hass, mqtt_mock, freezer, entity_registry
):
    """Report physical contact states through the integration, independent of timers."""
    first = "binary_sensor.window"
    second = "binary_sensor.balcony"
    hass.states.async_set(second, "off")
    entry = await _setup_e1(hass, mqtt_mock, "away", windows=[first, second])
    await _report(hass, "external")
    phase = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_ventilation"
    )

    def assert_window(expected, state):
        sensor = hass.states.get(phase)
        assert sensor.state == state
        assert sensor.attributes["window_open"] is expected

    assert_window(False, "idle")
    hass.states.async_set(second, "unavailable")
    await hass.async_block_till_done()
    assert_window(None, "unknown_contacts")
    hass.states.async_set(first, "on")
    await hass.async_block_till_done()
    assert_window(True, "waiting_open")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", preset="away", target=5)
    assert_window(True, "paused")
    hass.states.async_set(second, "on")
    hass.states.async_set(first, "off")
    await hass.async_block_till_done()
    assert_window(True, "paused")
    hass.states.async_set(second, "off")
    await hass.async_block_till_done()
    assert_window(False, "waiting_close")
    hass.states.async_set(second, "on")
    await hass.async_block_till_done()
    assert_window(True, "paused")
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_no_window_contact_is_not_a_closed_window(
    hass, mqtt_mock, entity_registry
):
    entry = await _setup_e1(hass, mqtt_mock, "away", windows=[])
    entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_ventilation"
    )
    sensor = hass.states.get(entity_id)
    assert sensor.state == "disabled"
    assert sensor.attributes["window_open"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)
