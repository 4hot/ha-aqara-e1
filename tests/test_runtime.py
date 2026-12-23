"""Simulate time, loss of a source, delayed reports and entry reloads."""

from datetime import timedelta

import pytest
from homeassistant.components import mqtt
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.temperature import average
from tests.ha import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

CLIMATE = "climate.trv"
SOURCE = "sensor.desk"
WINDOWS = [f"binary_sensor.window_{i}" for i in range(5)]
CELSIUS = {"device_class": "temperature", "unit_of_measurement": "°C"}


def test_readings():
    def reading(text, unit="°C"):
        return State(SOURCE, text, {"unit_of_measurement": unit})

    bad = [
        None,
        reading("unknown"),
        reading("unavailable"),
        reading("nan"),
        reading("inf"),
        reading("-1"),
        reading("55.1"),
        reading("23", "%"),
        State(SOURCE, "22", {**CELSIUS, "restored": True}),
    ]
    assert average(bad) == (None, 0)
    assert average([*bad, reading("21.96")]) == (22.0, 1)
    assert average([reading("20"), reading("71.6", "°F"), reading("294.15", "K")]) == (
        21.0,
        3,
    )
    assert average([reading("0"), reading("55")]) == (27.5, 2)


def climate(hass, mode="heat", preset="auto", temperature=21.5):
    hass.states.async_set(
        CLIMATE,
        mode,
        {
            "preset_mode": preset,
            "temperature": temperature,
            "min_temp": 5,
            "max_temp": 30,
        },
    )


@pytest.fixture
async def room(hass, mqtt_mock, freezer, entity_registry, device_registry):
    """Five windows, one temperature sensor and an E1 in scheduled mode."""
    [broker] = hass.config_entries.async_entries(mqtt.DOMAIN)
    device = device_registry.async_get_or_create(
        config_entry_id=broker.entry_id,
        identifiers={("mqtt", "zigbee2mqtt_0x1234")},
        model_id="SRTS-A01",
    )
    for domain, feature, name in (
        ("climate", "climate", "trv"),
        ("select", "sensor", "source"),
        ("number", "external_temperature_input", "input"),
    ):
        entity_registry.async_get_or_create(
            domain,
            "mqtt",
            f"0x1234_{feature}_zigbee2mqtt",
            suggested_object_id=name,
            device_id=device.id,
            config_entry=broker,
        )
    sensor = entity_registry.async_get_or_create(
        "sensor", "test", "desk", suggested_object_id="desk"
    )
    assert sensor.entity_id == SOURCE
    climate(hass)
    hass.states.async_set("select.source", "external")
    hass.states.async_set("number.input", "unknown", CELSIUS)
    hass.states.async_set(SOURCE, "20.6", CELSIUS)
    for window in WINDOWS:
        hass.states.async_set(window, "off")
    calls = {
        method: async_mock_service(hass, domain, method)
        for domain, method in [
            ("climate", "set_hvac_mode"),
            ("climate", "set_preset_mode"),
            ("climate", "set_temperature"),
            ("number", "set_value"),
            ("select", "select_option"),
        ]
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="E1",
        unique_id="0x1234_climate_zigbee2mqtt",
        data={
            "climate": CLIMATE,
            "sensor_select": "select.source",
            "temperature_input": "number.input",
        },
        options={
            "temperature_sensors": [SOURCE],
            "windows": WINDOWS,
            "action": "away",
            "open_delay": 5,
            "close_delay": 20,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async def advance(seconds, contact=0, state=None):
        if state is not None:
            hass.states.async_set(WINDOWS[contact], state)
        await hass.async_block_till_done()
        freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    yield entry, calls, advance
    if entry.state.value == "loaded":
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_five_windows_and_reopening(hass, room):
    entry, calls, advance = room
    windows = entry.runtime_data.controllers[CLIMATE].windows
    presets = calls["set_preset_mode"]
    await advance(299, 0, "on")
    await advance(60, 0, "off")
    assert not presets
    await advance(180, 0, "on")
    await advance(119, 4, "on")
    assert not presets
    await advance(1, 0, "off")
    assert [call.data["preset_mode"] for call in presets] == ["away"]
    climate(hass, preset="away", temperature=5)
    await advance(1300)
    assert windows.phase == "paused"
    await advance(1199, 4, "off")
    assert windows.phase == "waiting_close"
    await advance(5, 1, "on")
    await advance(1199, 1, "off")
    assert len(presets) == 1
    await advance(1)
    assert [call.data["preset_mode"] for call in presets] == ["away", "auto"]
    assert calls["set_temperature"][0].data["temperature"] == 21.5
    assert windows.phase == "restoring"
    climate(hass)
    await advance(1)
    assert windows.phase == "idle"
    assert await windows.store.async_load() is None


async def test_reload_and_missing_contact(hass, room):
    entry, calls, advance = room
    await advance(301, 3, "on")
    climate(hass, preset="away", temperature=5)
    await advance(1)
    assert await hass.config_entries.async_reload(entry.entry_id)
    windows = entry.runtime_data.controllers[CLIMATE].windows
    assert windows.saved.temperature == 21.5
    await advance(1190, 3, "off")
    await advance(1300, 2, "unavailable")
    assert windows.phase == "unknown_contacts"
    await advance(1199, 2, "off")
    assert not calls["set_temperature"]
    await advance(1)
    assert calls["set_temperature"][0].data["temperature"] == 21.5


@pytest.mark.parametrize(
    ("mode", "preset", "target"),
    [
        ("off", "manual", 22),
        ("heat", "away", 5),
        ("heat", "none", 20),
        ("heat", "auto", None),
    ],
)
async def test_no_invented_restore(hass, room, mode, preset, target):
    entry, calls, advance = room
    climate(hass, mode, preset, target)
    await advance(301, 0, "on")
    await advance(1201, 0, "off")
    assert not entry.runtime_data.controllers[CLIMATE].windows.saved
    assert not any(
        calls[k] for k in ("set_hvac_mode", "set_preset_mode", "set_temperature")
    )


async def test_no_stale_restore_after_failure(hass, room):
    entry, _, advance = room
    await advance(301, 2, "on")
    climate(hass, preset="away", temperature=5)
    failed = async_mock_service(
        hass, "climate", "set_temperature", raise_exception=HomeAssistantError("busy")
    )
    await advance(1201, 2, "off")
    assert len(failed) == 1
    assert entry.runtime_data.controllers[CLIMATE].windows.saved.temperature == 21.5
    retry = async_mock_service(hass, "climate", "set_temperature")
    await advance(301, 4, "on")
    assert not retry
    await advance(1201, 4, "off")
    assert retry[0].data["temperature"] == 21.5


async def test_updates_disconnect_and_unload(hass, room):
    entry, calls, advance = room
    values = calls["set_value"]
    assert [call.data["value"] for call in values] == [20.6]
    hass.states.async_set(SOURCE, "21", CELSIUS)
    await advance(20)
    assert len(values) == 1
    hass.states.async_set(SOURCE, "21.2", CELSIUS)
    await advance(41)
    assert [call.data["value"] for call in values] == [20.6, 21.2]
    await advance(301)
    assert [call.data["value"] for call in values] == [20.6, 21.2, 21.2]
    hass.states.async_set(SOURCE, "unavailable", CELSIUS)
    await advance(601)
    assert len(values) == 3
    assert entry.runtime_data.temperature.mean is None
    async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, False)
    await hass.async_block_till_done()
    hass.states.async_set(SOURCE, "22", CELSIUS)
    await advance(600)
    assert len(values) == 3
    async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, True)
    await advance(1, 0, "on")
    # The unconfirmed internal request predates this broker session. A
    # cached external value cannot stand in for the reply to its reversal.
    assert [c.data["option"] for c in calls["select_option"]] == [
        "internal",
        "external",
    ]
    assert len(values) == 3
    hass.states.async_set("select.source", "internal")
    await advance(1)
    assert len(values) == 3
    hass.states.async_set("select.source", "external")
    await advance(1)
    assert len(values) == 4 and values[-1].data["value"] == 22
    assert await hass.config_entries.async_unload(entry.entry_id)
    await advance(600)
    assert len(values) == 4
    assert not calls["set_preset_mode"]


async def test_disable_windows_during_cycle(hass, room):
    entry, calls, advance = room
    await advance(301, 2, "on")
    climate(hass, preset="away", temperature=5)
    await advance(1)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "windows": []}
    )
    await hass.async_block_till_done()
    assert calls["set_temperature"][0].data["temperature"] == 21.5
    climate(hass)
    await advance(1000)
    assert entry.runtime_data.controllers[CLIMATE].windows.phase == "disabled"


async def test_rename_sensors(hass, room, entity_registry):
    entry, _, advance = room
    entity_registry.async_update_entity(SOURCE, new_entity_id="sensor.renamed")
    await advance(1)
    assert entry.options["temperature_sensors"] == ["sensor.renamed"]
    hass.states.async_set("sensor.renamed", "23.2", CELSIUS)
    await advance(1)
    assert entry.runtime_data.temperature.mean == 23.2


async def test_brief_reopen_resets_close_delay(hass, room):
    entry, calls, advance = room
    await advance(300, 0, "on")
    climate(hass, preset="away", temperature=5)
    await advance(1190, 0, "off")
    hass.states.async_set(WINDOWS[1], "on")
    hass.states.async_set(WINDOWS[1], "off")
    await advance(20)
    assert entry.runtime_data.controllers[CLIMATE].windows.phase == "waiting_close"
    assert not calls["set_temperature"]
    await advance(1180)
    assert calls["set_temperature"][0].data["temperature"] == 21.5


async def test_missing_ack_does_not_override_setpoint_forever(hass, room):
    entry, calls, advance = room
    await advance(300, 1, "on")
    climate(hass, preset="away", temperature=5)
    await advance(1200, 1, "off")
    for minutes in (1, 2, 4, 8, 15, 30):
        await advance(minutes * 60)
    assert len(calls["set_temperature"]) == 4
    assert entry.runtime_data.controllers[CLIMATE].windows.phase == "unconfirmed"
    climate(hass)
    await advance(1)
    assert entry.runtime_data.controllers[CLIMATE].windows.phase == "idle"


async def test_default_outage_delay_and_recovery_before_ack(hass, room):
    """Old entries default to five minutes even when no fallback option exists."""
    entry, calls, advance = room
    commands = calls["select_option"]
    hass.states.async_set(SOURCE, "unavailable", CELSIUS)
    await advance(299)
    assert not commands
    # Recovery cancels a pending delay, even if the reading is lost again.
    hass.states.async_set(SOURCE, "20", CELSIUS)
    await advance(2)
    assert not commands
    hass.states.async_remove(SOURCE)
    await advance(120)
    deadline = entry.runtime_data.temperature.fallback_at
    hass.states.async_set(SOURCE, "unknown", CELSIUS)
    await advance(179)
    assert entry.runtime_data.temperature.fallback_at == deadline
    assert not commands
    await advance(1)
    assert [c.data["option"] for c in commands] == ["internal"]

    # A slow internal command is in flight, HA still reports external.
    values = calls["set_value"]
    values.clear()
    hass.states.async_set(SOURCE, "22.6", CELSIUS)
    await advance(1)
    assert [c.data["option"] for c in commands] == ["internal", "external"]
    hass.states.async_set(SOURCE, "22.7", CELSIUS)
    await advance(1)
    assert not values
    # HA can refresh the very same value, update only metadata, or replay
    # it when availability returns. None proves the E1 switched modes.
    for mode, attrs in (
        ("external", {}),
        ("external", {"friendly_name": "Kitchen"}),
        ("unavailable", {}),
        ("external", {}),
        ("unknown", {}),
        ("external", {}),
    ):
        hass.states.async_set("select.source", mode, attrs)
        await advance(1)
        assert not values
    hass.states.async_set("select.source", "internal")
    await advance(1)
    assert not values
    hass.states.async_set("select.source", "external")
    await advance(1)
    assert [c.data["value"] for c in values] == [22.7]
    assert entry.runtime_data.temperature.fallback_at is None


async def test_concurrent_window_and_probe_delays(hass, room):
    entry, calls, advance = room
    hass.states.async_set(SOURCE, "nan", CELSIUS)
    hass.states.async_set("number.input", "unavailable", CELSIUS)
    await advance(71)
    await advance(229, 0, "on")
    assert [c.data["option"] for c in calls["select_option"]] == ["internal"]
    assert not calls["set_preset_mode"]
    hass.states.async_set("select.source", "internal")
    await advance(71)
    assert [c.data["preset_mode"] for c in calls["set_preset_mode"]] == ["away"]
    assert entry.runtime_data.controllers[CLIMATE].windows.saved.temperature == 21.5
    climate(hass, preset="away", temperature=5)
    hass.states.async_set(SOURCE, "21.4", CELSIUS)
    await advance(1)
    assert calls["select_option"][-1].data["option"] == "internal"
    hass.states.async_set("number.input", "unknown", CELSIUS)
    await advance(1)
    assert calls["select_option"][-1].data["option"] == "external"
    assert not calls["set_temperature"]
    await advance(1200, 0, "off")
    assert calls["set_temperature"][0].data["temperature"] == 21.5


async def test_unavailable_broker_during_outage(hass, room):
    _, calls, advance = room
    async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, False)
    hass.states.async_set(SOURCE, "unknown", CELSIUS)
    await advance(360)
    assert not calls["select_option"]
    async_dispatcher_send(hass, mqtt.MQTT_CONNECTION_STATE, True)
    await advance(1)
    assert [c.data["option"] for c in calls["select_option"]] == ["internal"]


async def test_write_failures_fallback_with_cooldown_and_reprobe(hass, room):
    """Failed number writes cannot strand a valve on a stale external reading."""
    entry, calls, advance = room
    feed = entry.runtime_data.controllers[CLIMATE].feed
    failed = async_mock_service(
        hass, "number", "set_value", raise_exception=HomeAssistantError("write failed")
    )
    modes = calls["select_option"]
    hass.states.async_set(SOURCE, "21", CELSIUS)
    await advance(60)
    deadline = feed.fallback_at
    assert feed.status == "write_error"
    assert deadline is not None
    assert len(failed) == 1
    hass.states.async_set(SOURCE, "21.4", CELSIUS)
    await advance(59)
    assert len(failed) == 1
    await advance(1)
    assert len(failed) == 2
    assert feed.fallback_at == deadline
    await advance(239)
    assert not modes
    await advance(1)
    assert [c.data["option"] for c in modes] == ["internal"]
    hass.states.async_set("select.source", "internal")
    await advance(240)
    assert len(modes) == 1
    await advance(60)
    assert modes[-1].data["option"] == "external"
    hass.states.async_set("select.source", "external")
    await advance(1)
    assert [c.data["option"] for c in modes] == ["internal", "external", "internal"]
    hass.states.async_set("select.source", "internal")
    recovered = async_mock_service(hass, "number", "set_value")
    await advance(300)
    assert modes[-1].data["option"] == "external"
    hass.states.async_set("select.source", "external")
    await advance(1)
    assert [call.data["value"] for call in recovered] == [21.4]
    assert feed.status == "sent"
    assert feed.fallback_at is None


async def test_overlapping_outages_preserve_deadline(hass, room):
    entry, calls, advance = room
    feed = entry.runtime_data.controllers[CLIMATE].feed
    hass.states.async_set(SOURCE, "unknown", CELSIUS)
    await advance(100)
    deadline = feed.fallback_at
    hass.states.async_set("number.input", "unavailable")
    await advance(100)
    hass.states.async_set(SOURCE, "21.2", CELSIUS)
    await advance(99)
    assert feed.fallback_at == deadline
    assert not calls["select_option"]
    await advance(1)
    assert [c.data["option"] for c in calls["select_option"]] == ["internal"]
    hass.states.async_set("select.source", "unavailable")
    await advance(300)
    assert len(calls["select_option"]) == 1
    assert feed.status == "selector_unavailable"
    hass.states.async_set("select.source", "internal")
    await advance(300)
    assert len(calls["select_option"]) == 1
    hass.states.async_set("number.input", "unknown", CELSIUS)
    await advance(1)
    assert calls["select_option"][-1].data["option"] == "external"


@pytest.mark.parametrize("service_error", [True, False])
async def test_external_reversal_must_be_confirmed_or_fall_back(
    hass, room, service_error
):
    """A cached external state cannot confirm the reversal of a pending internal."""
    entry, calls, advance = room
    feed = entry.runtime_data.controllers[CLIMATE].feed
    hass.states.async_set(SOURCE, "unavailable", CELSIUS)
    await advance(300)
    assert [c.data["option"] for c in calls["select_option"]] == ["internal"]
    calls["set_value"].clear()

    commands = async_mock_service(
        hass,
        "select",
        "select_option",
        raise_exception=HomeAssistantError("busy") if service_error else None,
    )
    hass.states.async_set(SOURCE, "20.8", CELSIUS)
    await advance(59)
    assert [c.data["option"] for c in commands] == ["external"]
    assert feed.status == ("selector_error" if service_error else "selecting_external")
    await advance(240)
    assert [c.data["option"] for c in commands] == ["external", "external"]
    assert not calls["set_value"]
    recovered = async_mock_service(hass, "select", "select_option")
    await advance(1)
    assert [c.data["option"] for c in recovered] == ["internal"]
    assert feed.status == (
        "selector_error" if service_error else "selector_unconfirmed"
    )
    hass.states.async_set("select.source", "internal")
    await advance(240)
    assert len(recovered) == 1
    await advance(60)
    assert [c.data["option"] for c in recovered] == ["internal", "external"]
    assert not calls["set_value"]
    hass.states.async_set("select.source", "external")
    await advance(1)
    assert [c.data["value"] for c in calls["set_value"]] == [20.8]
    assert feed.status == "sent"
    assert feed.fallback_at is None


@pytest.mark.parametrize("old_write_failed", [True, False])
async def test_reconnect_during_write_requires_fresh_send(hass, room, old_write_failed):
    entry, _, advance = room
    feed = entry.runtime_data.controllers[CLIMATE].feed
    writes = []

    async def publish(call):
        writes.append(call.data["value"])
        if len(writes) == 1:
            # Both connection callbacks run before the previous service returns.
            entry.runtime_data._connection(False)
            entry.runtime_data._connection(True)
            if old_write_failed:
                raise TimeoutError

    hass.services.async_register("number", "set_value", publish)
    hass.states.async_set(SOURCE, "22.3", CELSIUS)
    await advance(60)
    assert writes == [22.3, 22.3]
    assert feed.status == "sent"
    assert feed.fallback_at is None
