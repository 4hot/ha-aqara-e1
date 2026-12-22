"""Exercise the room wizard with Home Assistant's real registry and flow manager."""

from unittest.mock import Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers.entity_registry import RegistryEntryDisabler

from custom_components.aqara_e1.config_flow import group_title
from custom_components.aqara_e1.const import DOMAIN
from tests.ha import MockConfigEntry

PRIMARY = "climate.radiator"
EXTRA = "climate.radiator2"
CLIMATE = {"climate": [PRIMARY]}
SECOND_DEVICE = {
    "climate": EXTRA,
    "sensor_select": "select.source2",
    "temperature_input": "number.reading2",
    "unique_id": "0x5678_climate_zigbee2mqtt",
}
TEMPERATURE = {"temperature_sensors": ["sensor.desk"]}
WINDOWS = [f"binary_sensor.window_{index}" for index in range(6)]


def register(hass, device_registry, entity_registry, address, suffix):
    """Use deliberately dissimilar entity IDs for the MQTT siblings."""
    [mqtt] = hass.config_entries.async_entries("mqtt")
    device = device_registry.async_get_or_create(
        config_entry_id=mqtt.entry_id,
        identifiers={("mqtt", f"zigbee2mqtt_{address}")},
        model_id="SRTS-A01",
    )
    for domain, key, name in (
        ("climate", "climate", "radiator"),
        ("select", "sensor", "source"),
        ("number", "external_temperature_input", "reading"),
        ("binary_sensor", "window_open", "built_in"),
    ):
        entity_registry.async_get_or_create(
            domain,
            "mqtt",
            f"{address}_{key}_zigbee2mqtt",
            suggested_object_id=name + suffix,
            device_id=device.id,
            config_entry=mqtt,
        )


@pytest.fixture
def pair(hass, device_registry, entity_registry, e1):
    register(hass, device_registry, entity_registry, "0x5678", "2")


@pytest.fixture
def e1(hass, device_registry, entity_registry, mqtt_mock):
    register(hass, device_registry, entity_registry, "0x1234", "")
    for name in ("desk", "bed"):
        hass.states.async_set(f"sensor.{name}", "21.4", {"device_class": "temperature"})
    for window in WINDOWS:
        hass.states.async_set(window, "off")
    hass.states.async_set("climate.radiator", "heat", {"friendly_name": "Bedroom"})


async def start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


async def section(hass, entry, name):
    """The native menu offers a direct room link and five shortcuts."""
    options = hass.config_entries.options
    menu = await options.async_init(entry.entry_id)
    assert menu["type"] is FlowResultType.MENU
    assert menu["step_id"] == "sections"
    assert menu["menu_options"] == [
        "thermostats",
        "temperature",
        "ventilation",
        "schedule",
        "protection",
    ]
    assert menu["description_placeholders"]["url"] == (
        f"/aqara-e1-schedule?entry_id={entry.entry_id}&room=1"
    )
    assert not menu.get("sort")
    form = await options.async_configure(menu["flow_id"], {"next_step_id": name})
    assert form["step_id"] == name
    assert form["type"] is FlowResultType.FORM
    return form


async def test_no_matching_thermostats(hass, device_registry, e1, entity_registry):
    thermostat = entity_registry.async_get("climate.radiator")
    device_registry.async_update_device(thermostat.device_id, model_id="other")
    assert (await start(hass))["reason"] == "no_thermostats"


async def test_disabled_control(hass, entity_registry, e1):
    entity_registry.async_update_entity(
        "number.reading", disabled_by=RegistryEntryDisabler.USER
    )
    step = await start(hass)
    result = await hass.config_entries.flow.async_configure(step["flow_id"], CLIMATE)
    assert result["errors"] == {"climate": "missing_controls"}


async def test_wizard_and_options(hass, e1):
    flow = hass.config_entries.flow
    step = await start(hass)
    assert step["step_id"] == "user"
    assert [k.schema for k in step["data_schema"].schema] == [
        "climate",
        "sync_temperature",
        "sync_mode",
    ]
    temperature = await flow.async_configure(step["flow_id"], CLIMATE)
    assert temperature["step_id"] == "temperature"
    assert [k.schema for k in temperature["data_schema"].schema] == [
        "temperature_sensors",
        "temperature_mode",
        "fallback_delay",
    ]
    windows = await flow.async_configure(step["flow_id"], TEMPERATURE)
    assert windows["step_id"] == "ventilation"
    assert [k.schema for k in windows["data_schema"].schema] == [
        "windows",
        "action",
        "open_delay",
        "close_delay",
    ]
    assert not hass.config_entries.async_entries(DOMAIN)
    with patch.object(hass.config_entries, "async_setup", return_value=True):
        result = await flow.async_configure(step["flow_id"], {})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert result["description"] == "schedule"
    assert result["description_placeholders"] == {
        "url": f"/aqara-e1-schedule?entry_id={entry.entry_id}"
    }
    assert entry.title == "Bedroom"
    assert entry.data == {
        "climate": PRIMARY,
        "sensor_select": "select.source",
        "temperature_input": "number.reading",
    }
    assert entry.options == {
        **TEMPERATURE,
        "temperature_mode": "average",
        "extra_thermostats": [],
        "fallback_delay": 5,
        "sync_temperature": False,
        "sync_mode": False,
        "windows": [],
        "action": "away",
        "open_delay": 3,
        "close_delay": 20,
    }

    second = await start(hass)
    duplicate = await flow.async_configure(second["flow_id"], CLIMATE)
    assert duplicate["errors"] == {"climate": "already_configured"}

    options = hass.config_entries.options
    update = {
        "temperature_sensors": ["sensor.desk", "sensor.bed"],
        "temperature_mode": "priority",
        "extra_thermostats": [],
        "fallback_delay": 12,
        "sync_temperature": True,
        "sync_mode": False,
        "windows": WINDOWS[:5],
        "action": "off",
        "open_delay": 5,
        "close_delay": 10,
    }
    for name, keys in (
        ("thermostats", ["extra_thermostats", "sync_temperature", "sync_mode"]),
        ("temperature", ["temperature_sensors", "temperature_mode", "fallback_delay"]),
        ("ventilation", ["windows", "action", "open_delay", "close_delay"]),
    ):
        step = await section(hass, entry, name)
        assert [k.schema for k in step["data_schema"].schema] == keys
        result = await options.async_configure(
            step["flow_id"], {key: update[key] for key in keys}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == update


async def test_ordered_backups(hass, e1):
    """Reordering the native HA picker must persist through setup and editing."""
    flow = hass.config_entries.flow
    step = await start(hass)
    form = await flow.async_configure(step["flow_id"], CLIMATE)
    ordered = ["sensor.desk", "sensor.bed"]
    inputs = {"temperature_mode": "priority", "temperature_sensors": ordered}
    for edit in (False, True):
        fields = {k.schema: v.config for k, v in form["data_schema"].schema.items()}
        assert fields["temperature_sensors"]["multiple"]
        assert fields["temperature_sensors"]["reorder"]
        assert fields["temperature_mode"]["options"] == ["average", "priority"]
        assert fields["temperature_mode"]["mode"] == "list"
        assert fields["temperature_mode"]["translation_key"] == "temperature_mode"
        with pytest.raises(InvalidData):
            await flow.async_configure(
                form["flow_id"], {**inputs, "temperature_mode": "invalid"}
            )
        if edit:
            assert form["description_placeholders"]["sensor_order"] == (
                "1. `sensor.desk`\n2. `sensor.bed`"
            )
            result = await flow.async_configure(
                form["flow_id"], {**inputs, "temperature_sensors": ordered[::-1]}
            )
            assert result["type"] is FlowResultType.CREATE_ENTRY
        else:
            await flow.async_configure(form["flow_id"], inputs)
            with patch.object(hass.config_entries, "async_setup", return_value=True):
                result = await flow.async_configure(form["flow_id"], {})
                await hass.async_block_till_done()
            entry = result["result"]
            flow = hass.config_entries.options
            form = await section(hass, entry, "temperature")
    assert entry.options["temperature_mode"] == "priority"
    assert entry.options["temperature_sensors"] == ordered[::-1]
    saved = await section(hass, entry, "temperature")
    assert saved["description_placeholders"]["sensor_order"] == (
        "1. `sensor.bed`\n2. `sensor.desk`"
    )


async def test_room_validation(hass, e1, entity_registry):
    average = entity_registry.async_get_or_create("sensor", DOMAIN, "average")
    flow = hass.config_entries.flow
    step = await start(hass)
    await flow.async_configure(step["flow_id"], CLIMATE)
    hass.states.async_set("sensor.humidity", "45", {"device_class": "humidity"})
    for inputs, expected in (
        (
            {"temperature_sensors": []},
            {"temperature_sensors": "invalid_temperature"},
        ),
        (
            {"temperature_sensors": ["sensor.humidity"]},
            {"temperature_sensors": "invalid_temperature"},
        ),
        ({"fallback_delay": 1.5}, {"fallback_delay": "whole_minutes"}),
    ):
        result = await flow.async_configure(step["flow_id"], {**TEMPERATURE, **inputs})
        assert result["errors"] == expected
    for inputs in (
        {"temperature_sensors": [average.entity_id]},
        {"fallback_delay": 0},
        {"fallback_delay": 61},
    ):
        with pytest.raises(InvalidData):
            await flow.async_configure(step["flow_id"], {**TEMPERATURE, **inputs})
    await flow.async_configure(step["flow_id"], TEMPERATURE)
    for inputs, expected in (
        ({"windows": WINDOWS}, {"windows": "invalid_windows"}),
        (
            {"windows": [WINDOWS[0]] * 2, "open_delay": 3.5},
            {"windows": "duplicate", "open_delay": "whole_minutes"},
        ),
    ):
        result = await flow.async_configure(step["flow_id"], inputs)
        assert result["errors"] == expected
    for inputs in (
        {"windows": ["binary_sensor.built_in"]},
        {"open_delay": 2},
        {"open_delay": 6},
    ):
        with pytest.raises(InvalidData):
            await flow.async_configure(step["flow_id"], inputs)


async def test_multiple_thermostats(hass, pair):
    hass.states.async_set(PRIMARY, "heat", {"friendly_name": "t2"})
    hass.states.async_set(EXTRA, "heat", {"friendly_name": "t3"})
    flow = hass.config_entries.flow
    step = await start(hass)
    for ids, error in (([], "select_thermostat"), ([PRIMARY, PRIMARY], "duplicate")):
        result = await flow.async_configure(step["flow_id"], {"climate": ids})
        assert result["errors"] == {"climate": error}
    room = await flow.async_configure(step["flow_id"], {"climate": [PRIMARY, EXTRA]})
    await flow.async_configure(room["flow_id"], TEMPERATURE)
    with pytest.raises(InvalidData):
        await flow.async_configure(
            room["flow_id"], {"windows": ["binary_sensor.built_in2"]}
        )
    with patch.object(hass.config_entries, "async_setup", return_value=True):
        result = await flow.async_configure(
            room["flow_id"], {"windows": WINDOWS[:2], "action": "off"}
        )
        await hass.async_block_till_done()
    entry = result["result"]
    assert entry.title == "t2 + t3"
    assert entry.unique_id == "0x1234_climate_zigbee2mqtt"
    assert entry.options["extra_thermostats"] == [SECOND_DEVICE]
    assert entry.options["windows"] == WINDOWS[:2]
    assert entry.options["action"] == "off"
    assert entry.data["climate"] == PRIMARY
    assert "unique_id" not in entry.data
    duplicate = await start(hass)
    result = await flow.async_configure(duplicate["flow_id"], {"climate": [EXTRA]})
    assert result["errors"] == {"climate": "already_configured"}


async def test_recheck_on_submit(hass, pair):
    flow = hass.config_entries.flow
    step = await start(hass)
    room = await flow.async_configure(step["flow_id"], {"climate": [PRIMARY, EXTRA]})
    await flow.async_configure(room["flow_id"], TEMPERATURE)
    MockConfigEntry(domain=DOMAIN, unique_id=SECOND_DEVICE["unique_id"]).add_to_hass(
        hass
    )
    result = await flow.async_configure(room["flow_id"], {})
    assert result["reason"] == "already_configured"


async def test_temperature_removed_during_setup(hass, e1):
    """A missing room sensor needs a new selection, not an incomplete config."""
    flow = hass.config_entries.flow
    step = await start(hass)
    await flow.async_configure(step["flow_id"], CLIMATE)
    await flow.async_configure(step["flow_id"], TEMPERATURE)
    hass.states.async_remove("sensor.desk")
    retry = await flow.async_configure(step["flow_id"], {})
    assert retry["step_id"] == "temperature"
    assert retry["errors"] == {"temperature_sensors": "invalid_temperature"}
    assert not hass.config_entries.async_entries(DOMAIN)
    windows = await flow.async_configure(
        step["flow_id"], {"temperature_sensors": ["sensor.bed"]}
    )
    assert windows["step_id"] == "ventilation"


async def test_extend_legacy_room_and_remove_when_safe(hass, pair):
    entry = MockConfigEntry(
        state=ConfigEntryState.LOADED,
        domain=DOMAIN,
        unique_id="0x1234_climate_zigbee2mqtt",
        data={
            "climate": PRIMARY,
            "sensor_select": "select.source",
            "temperature_input": "number.reading",
        },
        options={
            **TEMPERATURE,
            "windows": [],
            "action": "away",
            "open_delay": 3,
            "close_delay": 20,
        },
    )
    entry.add_to_hass(hass)
    flow = hass.config_entries.options
    step = await section(hass, entry, "thermostats")
    with pytest.raises(InvalidData):
        await flow.async_configure(step["flow_id"], {"extra_thermostats": [PRIMARY]})
    await flow.async_configure(step["flow_id"], {"extra_thermostats": [EXTRA]})
    assert entry.options["extra_thermostats"] == [SECOND_DEVICE]
    assert entry.options["fallback_delay"] == 5
    assert entry.options["sync_temperature"] is False
    assert entry.options["sync_mode"] is False

    step = await section(hass, entry, "thermostats")
    controller = Mock()
    entry.runtime_data = Mock(controllers={EXTRA: controller})
    controller.windows.saved = object()
    cleared = {"extra_thermostats": []}
    result = await flow.async_configure(step["flow_id"], cleared)
    assert result["errors"] == {"extra_thermostats": "active_ventilation"}
    assert entry.options["extra_thermostats"] == [SECOND_DEVICE]
    controller.windows.saved = None
    controller.schedule.active = True
    result = await flow.async_configure(step["flow_id"], cleared)
    assert result["errors"] == {"extra_thermostats": "active_schedule"}
    assert entry.options["extra_thermostats"] == [SECOND_DEVICE]
    controller.schedule.active = False
    result = await flow.async_configure(step["flow_id"], cleared)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["extra_thermostats"] == []


async def test_independent_sync_settings(hass, pair):
    """The wizard and Options allow either form of synchronization on its own."""
    flow = hass.config_entries.flow
    step = await start(hass)
    room = await flow.async_configure(
        step["flow_id"], {"climate": [PRIMARY, EXTRA], "sync_mode": True}
    )
    await flow.async_configure(room["flow_id"], TEMPERATURE)
    with patch.object(hass.config_entries, "async_setup", return_value=True):
        result = await flow.async_configure(room["flow_id"], {})
        await hass.async_block_till_done()
    entry = result["result"]
    assert entry.options["sync_temperature"] is False
    assert entry.options["sync_mode"] is True

    options = hass.config_entries.options
    step = await section(hass, entry, "thermostats")
    suggested = {
        key.schema: key.description["suggested_value"]
        for key in step["data_schema"].schema
        if key.schema in ("sync_temperature", "sync_mode")
    }
    assert suggested == {"sync_temperature": False, "sync_mode": True}
    await options.async_configure(
        step["flow_id"],
        {
            "extra_thermostats": [EXTRA],
            "sync_temperature": True,
            "sync_mode": False,
        },
    )
    assert entry.options["sync_temperature"] is True
    assert entry.options["sync_mode"] is False
    assert entry.options["extra_thermostats"] == [SECOND_DEVICE]


def replace_extra(hass, device_registry, entity_registry):
    """MQTT discovery gives a different E1 every old entity ID."""
    for name in (EXTRA, "select.source2", "number.reading2", "binary_sensor.built_in2"):
        entity_registry.async_remove(name)
    register(hass, device_registry, entity_registry, "0xabcd", "2")
    assert entity_registry.async_get(EXTRA).unique_id == "0xabcd_climate_zigbee2mqtt"


async def test_preselected_replacement_requires_explicit_rebind(
    hass, pair, device_registry, entity_registry
):
    """Changing sync must not adopt a new valve or discard a pending restore."""
    entry = MockConfigEntry(
        state=ConfigEntryState.LOADED,
        domain=DOMAIN,
        unique_id="0x1234_climate_zigbee2mqtt",
        data={"climate": PRIMARY},
        options={**TEMPERATURE, "extra_thermostats": [SECOND_DEVICE]},
    )
    entry.add_to_hass(hass)
    controller = Mock()
    entry.runtime_data = Mock(controllers={EXTRA: controller})
    replace_extra(hass, device_registry, entity_registry)
    step = await section(hass, entry, "thermostats")
    submit = hass.config_entries.options.async_configure
    change_sync = {"extra_thermostats": [EXTRA], "sync_mode": True}
    for saved, active, expected in (
        (object(), False, "active_ventilation"),
        (None, True, "active_schedule"),
        (None, False, "replaced_thermostat"),
    ):
        controller.windows.saved = saved
        controller.schedule.active = active
        result = await submit(step["flow_id"], change_sync.copy())
        assert result["errors"] == {"extra_thermostats": expected}
        assert entry.options == {**TEMPERATURE, "extra_thermostats": [SECOND_DEVICE]}

    # Neither a ventilation snapshot nor a pending interval can resolve on a
    # permanently replaced E1. Explicit removal must still be possible.
    controller.windows.saved = object()
    controller.schedule.active = True
    await submit(step["flow_id"], {"extra_thermostats": []})
    assert entry.options["extra_thermostats"] == []
    entry.runtime_data.controllers = {}  # simulate the successful room reload
    step = await section(hass, entry, "thermostats")
    result = await submit(step["flow_id"], change_sync.copy())
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["extra_thermostats"] == [
        {**SECOND_DEVICE, "unique_id": "0xabcd_climate_zigbee2mqtt"}
    ]


async def test_extra_replaced_while_picker_open(
    hass, pair, device_registry, entity_registry
):
    """A first-time selection authorizes only the E1 shown in that form."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="0x1234_climate_zigbee2mqtt",
        data={"climate": PRIMARY},
        options=TEMPERATURE,
    )
    entry.add_to_hass(hass)
    step = await section(hass, entry, "thermostats")
    replace_extra(hass, device_registry, entity_registry)
    result = await hass.config_entries.options.async_configure(
        step["flow_id"], {"extra_thermostats": [EXTRA]}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "settings_changed"
    assert entry.options == TEMPERATURE


async def test_replaced_primary_is_not_rebound_by_sync_settings(hass, pair):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="0xdead_climate_zigbee2mqtt",
        data={"climate": PRIMARY},
        options={**TEMPERATURE, "extra_thermostats": [SECOND_DEVICE]},
    )
    entry.add_to_hass(hass)
    step = await section(hass, entry, "thermostats")
    result = await hass.config_entries.options.async_configure(
        step["flow_id"], {"extra_thermostats": [EXTRA], "sync_temperature": True}
    )
    assert result["errors"] == {"extra_thermostats": "missing_controls"}
    assert entry.unique_id == "0xdead_climate_zigbee2mqtt"
    assert entry.options == {**TEMPERATURE, "extra_thermostats": [SECOND_DEVICE]}


async def test_options_cannot_take_another_rooms_secondary(hass, pair):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="0x1234_climate_zigbee2mqtt", data={"climate": PRIMARY}
    )
    entry.add_to_hass(hass)
    MockConfigEntry(
        domain=DOMAIN,
        unique_id="0x9999_climate_zigbee2mqtt",
        data={"climate": "climate.living_room"},
        options={"extra_thermostats": [SECOND_DEVICE]},
    ).add_to_hass(hass)
    flow = hass.config_entries.options
    step = await section(hass, entry, "thermostats")
    result = await flow.async_configure(step["flow_id"], {"extra_thermostats": [EXTRA]})
    assert result["errors"] == {"extra_thermostats": "already_configured"}


async def test_setup_with_unavailable_temperature(hass, e1, entity_registry):
    """The delay can be set while a known temperature source has no state attributes."""
    sensor = entity_registry.async_get_or_create(
        "sensor",
        "test",
        "room",
        suggested_object_id="room",
        original_device_class="temperature",
    )
    hass.states.async_set(sensor.entity_id, "unavailable")
    flow = hass.config_entries.flow
    step = await start(hass)
    room = await flow.async_configure(step["flow_id"], CLIMATE)
    await flow.async_configure(
        room["flow_id"],
        {"temperature_sensors": [sensor.entity_id], "fallback_delay": 9},
    )
    result = await flow.async_configure(room["flow_id"], {})
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.runtime_data.temperature.fallback_at is not None
    assert entry.options["fallback_delay"] == 9
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_group_title_fallbacks(hass, pair):
    data = {"climate": PRIMARY}
    options = {"extra_thermostats": [SECOND_DEVICE]}
    assert group_title(hass, data, options) == "Bedroom + radiator2"
    hass.states.async_set(EXTRA, "heat", {"friendly_name": "Bedroom"})
    assert (
        group_title(hass, data, options)
        == "Bedroom (climate.radiator) + Bedroom (climate.radiator2)"
    )


async def test_schedule_editor_link_and_concurrent_changes(hass, e1):
    """The fourth step is a link. Closing it must not replace newly saved settings."""
    entry = MockConfigEntry(
        domain=DOMAIN, data={"climate": PRIMARY}, options=TEMPERATURE
    )
    entry.add_to_hass(hass)
    flow = hass.config_entries.options
    editor = await section(hass, entry, "schedule")
    assert (
        editor["description_placeholders"]["url"]
        == f"/aqara-e1-schedule?entry_id={entry.entry_id}"
    )
    assert not editor["data_schema"].schema
    temperature = await section(hass, entry, "temperature")
    schedule = {"enabled": False, "week": [[], [], [[600, 840, 21]], [], [], [], []]}
    hass.config_entries.async_update_entry(
        entry, options={**TEMPERATURE, "schedule": schedule}
    )
    modified = entry.modified_at
    await flow.async_configure(editor["flow_id"], {})
    assert entry.modified_at == modified
    assert entry.options["schedule"] == schedule
    result = await flow.async_configure(
        temperature["flow_id"], {**TEMPERATURE, "fallback_delay": 4}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options == {
        **TEMPERATURE,
        "schedule": schedule,
        "temperature_mode": "average",
        "fallback_delay": 4,
    }
    stale = await section(hass, entry, "temperature")
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "fallback_delay": 8}
    )
    result = await flow.async_configure(
        stale["flow_id"], {**TEMPERATURE, "fallback_delay": 9}
    )
    assert result["reason"] == "settings_changed"
    assert entry.options["fallback_delay"] == 8


@pytest.mark.parametrize("native", [True, None, False])
async def test_schedule_before_adding_thermostat(hass, pair, native):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"climate": PRIMARY},
        unique_id="0x1234_climate_zigbee2mqtt",
        options={**TEMPERATURE, "schedule": {"enabled": True}},
    )
    entry.add_to_hass(hass)
    step = await section(hass, entry, "thermostats")
    with patch(
        "custom_components.aqara_e1.config_flow.native_state", return_value=native
    ) as check:
        result = await hass.config_entries.options.async_configure(
            step["flow_id"], {"extra_thermostats": [EXTRA]}
        )
        check.assert_called_once_with(hass, EXTRA)
    if native is not False:
        assert result["errors"] == {"extra_thermostats": "native_schedule"}
        assert "extra_thermostats" not in entry.options
    else:
        assert entry.options["extra_thermostats"] == [SECOND_DEVICE]
        step = await section(hass, entry, "thermostats")
        with patch("custom_components.aqara_e1.config_flow.native_state") as check:
            await hass.config_entries.options.async_configure(
                step["flow_id"], {"extra_thermostats": [EXTRA], "sync_mode": True}
            )
            check.assert_not_called()
