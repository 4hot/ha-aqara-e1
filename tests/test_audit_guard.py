"""Protect minimum resets and delayed paired E1 confirmations across pauses."""

import pytest

from tests import test_mqtt as e1
from tests.sync_guards import check_delayed_off
from tests.test_disable import WINDOW, _heating_writes
from tests.test_pair_sync import CLIMATES, TOPICS
from tests.test_resume_guard import _pair_with_availability
from tests.test_schedule_pair_gap import _available


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("change", ["none", "edit", "window_edit"])
@pytest.mark.parametrize("delay", [12, 29, 31])
async def test_min_peer(hass, mqtt_mock, freezer, which, change, delay):
    """Until the valve changes target, another dial cannot dismiss its Off guard."""
    entry = await _pair_with_availability(hass, mqtt_mock, which)
    source, peer = TOPICS[which], TOPICS[1 - which]
    if change == "window_edit":
        hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, freezer, 2)
    await e1._report(hass, "external", topic=source, target=5)
    assert entry.runtime_data.sync.waiting(CLIMATES[which])
    await e1._advance(hass, freezer, 2)
    if change == "window_edit":
        hass.states.async_set(WINDOW, "off")
    await e1._advance(hass, freezer, 2)
    if change != "none":
        await e1._report(hass, "external", topic=peer, target=24)
        assert _heating_writes(mqtt_mock) == [
            (f"{source}/set/occupied_heating_setpoint", "24.0")
        ]
    await e1._advance(hass, freezer, delay - 4)
    assert hass.states.get(CLIMATES[which]).attributes["temperature"] == 5
    # Only an uncontested turn to 5 °C may reach the peer after 30 seconds.
    if change != "none" or delay < 30:
        assert not any(
            topic.startswith(f"{peer}/") for topic, _ in _heating_writes(mqtt_mock)
        )
    mqtt_mock.async_publish.reset_mock()
    await check_delayed_off(hass, mqtt_mock, freezer, entry, which, delay)


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("mode", [False, True])
@pytest.mark.parametrize("gap", ["control", "window", "broker", "peer", "source"])
async def test_confirm_pause(hass, mqtt_mock, freezer, which, mode, gap):
    """A two-second pause must not turn delayed replies into new commands."""
    offline = 1 - which if gap == "peer" else which
    entry = await _pair_with_availability(hass, mqtt_mock, offline)
    source, peer = TOPICS[which], TOPICS[1 - which]
    if mode:
        field = "system_mode"
        payloads = ["off", "heat"]
        reports = [{"mode": value, "target": 23.5} for value in payloads]
    else:
        field = "occupied_heating_setpoint"
        payloads = ["24.0", "25.0"]
        reports = [{"target": 24}, {"target": 25}]

    async def report_both(topic):
        for state in reports:
            await e1._report(hass, "external", topic=topic, **state)
            await e1._advance(hass, freezer, 1)

    await report_both(source)
    assert _heating_writes(mqtt_mock) == [
        (f"{peer}/set/{field}", value) for value in payloads
    ]
    mqtt_mock.async_publish.reset_mock()
    if gap == "window":
        hass.states.async_set(WINDOW, "on")
    elif gap == "broker":
        entry.runtime_data._connection(False)
    elif gap in ("source", "peer"):
        await _available(hass, False)
        assert hass.states.is_state(CLIMATES[offline], "unavailable")
    await e1._advance(hass, freezer, 2)
    if gap == "window":
        hass.states.async_set(WINDOW, "off")
    elif gap == "broker":
        entry.runtime_data._connection(True)
    elif gap in ("source", "peer"):
        await _available(hass, True)
    # Both confirmations arrive after the five-second reconnect delay
    # and within the original 30 seconds for the respective command.
    await e1._advance(hass, freezer, 6)
    latest = hass.states.get(CLIMATES[which])
    assert latest.state == "heat"
    assert latest.attributes["temperature"] == (23.5 if mode else 25)
    assert all(
        v.windows.phase == "idle" for v in entry.runtime_data.controllers.values()
    )
    await report_both(peer)
    assert not _heating_writes(mqtt_mock)
    # Another change back to the first value is now a genuine edit.
    await e1._report(hass, "external", topic=peer, **reports[0])
    writes = _heating_writes(mqtt_mock)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert writes == [(f"{source}/set/{field}", payloads[0])]
