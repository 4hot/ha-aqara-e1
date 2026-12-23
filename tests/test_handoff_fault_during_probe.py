"""A diagnostic clearing during probe handoff must not immediately restart heat."""

import asyncio

import pytest

from tests.test_card_bindings import FIRST, _register
from tests.test_disable import _heating_writes
from tests.test_handoff_regression import _finish, disable_issue, removal_issue
from tests.test_mqtt import SET, _advance, _report, _respond, _setup_e1
from tests.test_removal import PLAN, WINDOW
from tests.test_valve_faults import FAULTS


@pytest.mark.parametrize("diag_key", ["valve_alarm", "calibrated", "setup"])
@pytest.mark.parametrize("action", ["disable", "remove"])
@pytest.mark.parametrize("during", ["before", "keep", "probe"])
@pytest.mark.parametrize("ventilation", [False, True])
async def test_guard_during_probe(
    hass, mqtt_mock, entity_registry, freezer, action, during, ventilation, diag_key
):
    entry = await _setup_e1(
        hass, mqtt_mock, "off", **({} if ventilation else {"schedule": PLAN})
    )
    target = 22.5 if ventilation else 21
    await _report(hass, "external", target=target)
    if ventilation:
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 181)
        await _report(hass, "external", target=target, mode="off")
        hass.states.async_set(WINDOW, "off")
    diag = _register(hass, entity_registry, FIRST, diag_key, "custom")
    good, bad = FAULTS[diag_key]
    hass.states.async_set(diag, bad)
    await _advance(hass, freezer, 3)
    assert entry.runtime_data.sync.isolated(FIRST)
    if during == "before":
        hass.states.async_set(diag, good)
        await _advance(hass, freezer, 1)
    _respond(hass, mqtt_mock, mode="off" if ventilation else "heat", target=target)
    # Simulate one MQTT response containing both a probe update and the
    # first healthy diagnostic after the room has stopped monitoring.
    send = mqtt_mock.async_publish.side_effect

    async def ack(topic, payload, *args, **kwargs):
        if topic == f"{SET}/sensor" and during == "probe":
            hass.states.async_set(diag, good)
            await asyncio.sleep(0)
        await send(topic, payload, *args, **kwargs)

    mqtt_mock.async_publish.side_effect = ack
    await _finish(hass, entry, action)
    assert hass.states.is_state("select.radiator", "internal")
    assert hass.states.is_state(diag, bad if during == "keep" else good)
    issue = (disable_issue if action == "disable" else removal_issue)(
        hass, entry.entry_id
    )
    assert not _heating_writes(mqtt_mock), issue
    assert issue and issue.is_persistent
