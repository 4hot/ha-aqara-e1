"""Replay a real two-probe update, then exercise ordered backups through HA."""

from homeassistant.data_entry_flow import FlowResultType

from tests.test_mqtt import TEMPERATURE, TOPIC, _advance, _commands, _setup_room


async def test_group_temperature_options(hass, mqtt_mock, freezer):
    """Both MQTT endpoints must follow each edit, loss and recovery in order."""
    entry = await _setup_room(
        hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=23.5
    )
    flow = hass.config_entries.options

    async def configure(mode, sensors):
        menu = await flow.async_init(entry.entry_id)
        form = await flow.async_configure(
            menu["flow_id"], {"next_step_id": "temperature"}
        )
        result = await flow.async_configure(
            form["flow_id"],
            {
                "temperature_mode": mode,
                "temperature_sensors": sensors,
                "fallback_delay": 30,
            },
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

    def expect_pair(value):
        assert sorted(_commands(mqtt_mock)) == sorted(
            (f"{topic}/set/external_temperature_input", value, 0, False)
            for topic in (TOPIC, f"{TOPIC}2")
        )
        mqtt_mock.async_publish.reset_mock()

    # Real external readings from t2 and t3. Both input numbers are write-only.
    a, b, c = "sensor.left", "sensor.right", "sensor.reserve"
    hass.states.async_set(a, "24.01", TEMPERATURE)
    hass.states.async_set(b, "23.84", TEMPERATURE)
    await _advance(hass, freezer, 61)
    expect_pair("23.9")
    hass.states.async_set(a, "24.10", TEMPERATURE)
    await _advance(hass, freezer, 61)
    expect_pair("24")
    for entity in ("number.radiator", "number.radiator2"):
        assert hass.states.is_state(entity, "unknown")

    # A third, simulated probe. No one-minute wait when the selected probe changes.
    hass.states.async_set(c, "19.4", TEMPERATURE)
    await configure("priority", [a, b, c])
    expect_pair("24.1")
    await configure("priority", [b, a, c])
    expect_pair("23.8")
    for probe, state, expected in (
        (b, "unavailable", "24.1"),
        (a, "unknown", "19.4"),
        (a, "23.7", "23.7"),
        (b, "22.2", "22.2"),
    ):
        hass.states.async_set(probe, state, TEMPERATURE)
        await hass.async_block_till_done()
        expect_pair(expected)
    # Inactive backups do not drive either valve, but count again in average mode.
    hass.states.async_set(c, "20.1", TEMPERATURE)
    await hass.async_block_till_done()
    assert not _commands(mqtt_mock)
    await configure("average", [b, a, c])
    expect_pair("22")
    assert await hass.config_entries.async_unload(entry.entry_id)
