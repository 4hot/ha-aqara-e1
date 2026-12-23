"""Simulate a power report while HA reads the snapshot before probe handoff."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.helpers.storage import Store

from custom_components.aqara_e1.windows import snapshot_store
from tests.test_card_bindings import FIRST, _register
from tests.test_disable import _heating_writes
from tests.test_handoff_regression import _finish, disable_issue, removal_issue
from tests.test_mqtt import SET, _advance, _report, _respond, _setup_e1
from tests.test_removal import PLAN, WINDOW


@pytest.mark.parametrize(
    "stage", ["normal", "before", "loading", "probe", "alarm_loading"]
)
@pytest.mark.parametrize("action", ["disable", "remove"])
@pytest.mark.parametrize("ventilation", [False, True])
async def test_handoff_gap(
    hass, mqtt_mock, entity_registry, freezer, action, ventilation, stage
):
    entry = await _setup_e1(
        hass, mqtt_mock, "off", **({} if ventilation else {"schedule": PLAN})
    )
    target = 22.5 if ventilation else 21
    await _report(hass, "external", target=target)
    climate = entity_registry.async_get(FIRST)
    counter = entity_registry.async_get_or_create(
        "sensor",
        "mqtt",
        climate.unique_id.replace("_climate_", "_power_outage_count_"),
        config_entry=hass.config_entries.async_get_entry(climate.config_entry_id),
        device_id=climate.device_id,
        suggested_object_id="mains_events",
    ).entity_id
    diag = _register(hass, entity_registry, FIRST, "valve_alarm", "custom")
    hass.states.async_set(counter, "894")
    hass.states.async_set(diag, "off")
    await _advance(hass, freezer, 35)
    if ventilation:
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 181)
        await _report(hass, "external", mode="off", target=target)
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, 2)
    if stage == "before":
        hass.states.async_set(counter, "895")
        await _advance(hass, freezer, 1)
        assert entry.runtime_data.sync.isolated(FIRST)
    _respond(hass, mqtt_mock, mode="off" if ventilation else "heat", target=target)
    key = snapshot_store(hass, entry.entry_id).key
    load = Store.async_load
    called = []

    async def on_load(store, *args, **kwargs):
        data = await load(store, *args, **kwargs)
        if store.key == key and not called:
            called.append(True)
            if stage == "loading":
                hass.states.async_set(counter, "895")
            if stage == "alarm_loading":
                hass.states.async_set(diag, "on")
                await asyncio.sleep(0)
                hass.states.async_set(diag, "off")
            await asyncio.sleep(0)
        return data

    send = mqtt_mock.async_publish.side_effect

    async def on_send(topic, payload, *args, **kwargs):
        if topic == f"{SET}/sensor" and stage == "probe":
            hass.states.async_set(counter, "895")
            await asyncio.sleep(0)
        await send(topic, payload, *args, **kwargs)

    mqtt_mock.async_publish.side_effect = on_send
    with patch.object(Store, "async_load", on_load):
        await _finish(hass, entry, action)
    assert called and hass.states.is_state("select.radiator", "internal")
    issue = (disable_issue if action == "disable" else removal_issue)(
        hass, entry.entry_id
    )
    writes = _heating_writes(mqtt_mock)
    if stage == "normal":
        assert writes and issue is None
    else:
        assert not writes and issue and issue.is_persistent, (writes, issue)
