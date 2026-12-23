"""Reproduce out-of-order online states and safety holds during a final handoff."""

import pytest

from tests.test_card_bindings import FIRST, _register
from tests.test_disable import _disable, _heating_writes
from tests.test_disable import _issue as disable_issue
from tests.test_mqtt import _advance, _report, _respond, _setup_e1
from tests.test_recovery_settings import _state
from tests.test_removal import PLAN, WINDOW
from tests.test_removal import _issue as removal_issue
from tests.test_valve_faults import FAULTS
from tests.test_window_detection import FIELD, _issue, _managed, _sent


async def _finish(hass, entry, action):
    if action == "disable":
        await _disable(hass, entry)
    else:
        await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize("action", ["disable", "remove"])
@pytest.mark.parametrize(
    "timeline", ["normal", "early", "late", "recovered_first", "unreachable"]
)
async def test_live_return(hass, mqtt_mock, freezer, action, timeline):
    entry, name = await _managed(hass, mqtt_mock, freezer)
    key = entry.entry_id
    _respond(hass, mqtt_mock)
    await _finish(hass, entry, action)
    assert len(_sent(mqtt_mock)) == 1
    await _advance(hass, freezer, 4)
    if timeline != "normal":
        hass.states.async_set(FIRST, "unavailable")
    await _advance(hass, freezer, 4 if timeline == "early" else 20)
    if timeline == "recovered_first":
        await _report(hass, "internal", target=22.0)
    await _state(hass, 0, FIELD, "on")
    await _advance(hass, freezer, 19 if timeline == "early" else 5)
    if timeline in ("early", "late"):
        await _report(hass, "internal", target=22.0)
    assert hass.states.is_state(name, "on")
    assert hass.states.is_state(
        FIRST, "unavailable" if timeline == "unreachable" else "heat"
    )
    await _advance(hass, freezer, 80)
    assert len(_sent(mqtt_mock)) == 1
    assert bool(_issue(hass, key)) == (timeline == "unreachable")


@pytest.mark.parametrize("action", ["disable", "remove"])
@pytest.mark.parametrize(
    "case",
    [
        "already_settled",
        "alarm_cleared",
        "uncalibrated_cleared",
        "setup_cleared",
        "assumed_window",
        "restored_window",
        "real_window",
    ],
)
@pytest.mark.parametrize("ventilating", [True, False])
async def test_release_guard_settling(
    hass, mqtt_mock, freezer, entity_registry, case, action, ventilating
):
    entry = await _setup_e1(
        hass, mqtt_mock, "off", **({} if ventilating else {"schedule": PLAN})
    )
    await _report(hass, "external", target=22.5 if ventilating else 21)
    if ventilating:
        hass.states.async_set(WINDOW, "on")
        await _advance(hass, freezer, 181)
        await _report(hass, "external", mode="off", target=22.5)
    if case.endswith("_window"):
        attrs = {
            "assumed_window": {"assumed_state": True},
            "restored_window": {"restored": True},
            "real_window": {},
        }[case]
        hass.states.async_set(WINDOW, "off", attrs)
        await _advance(hass, freezer, 8)
    else:
        hass.states.async_set(WINDOW, "off")
        field = {"uncalibrated_cleared": "calibrated", "setup_cleared": "setup"}.get(
            case, "valve_alarm"
        )
        name = _register(hass, entity_registry, FIRST, field, "custom")
        hass.states.async_set(name, FAULTS[field][1])
        await _advance(hass, freezer, 8)
        assert entry.runtime_data.sync.isolated(FIRST)
        hass.states.async_set(name, FAULTS[field][0])
        await _advance(hass, freezer, 31 if case == "already_settled" else 5)
        assert entry.runtime_data.sync.isolated(FIRST) == (case != "already_settled")
    if ventilating:
        _respond(hass, mqtt_mock, mode="off", target=22.5)
    else:
        _respond(hass, mqtt_mock, target=21)
    await _finish(hass, entry, action)
    issue = (disable_issue if action == "disable" else removal_issue)(
        hass, entry.entry_id
    )
    writes = _heating_writes(mqtt_mock)
    allowed = case in ("real_window", "already_settled")
    assert hass.states.is_state("select.radiator", "internal")
    if allowed:
        assert writes and float(writes[-1][1]) == 22.5
        assert issue is None
    else:
        assert not writes
        assert issue and issue.is_persistent
        assert issue.translation_placeholders["temperature"] == "22.5 °C"
