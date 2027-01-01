"""Use only reports from the linked E1 for calibration warnings."""

from unittest.mock import patch

import pytest

from tests.test_card_bindings import _register
from tests.test_mqtt import _advance, _commands
from tests.test_pair_sync import CLIMATES
from tests.test_recovery_settings import _NOTICE, _room, _status
from tests.test_switch import _members

_DISMISS = "custom_components.aqara_e1.recovery.persistent_notification.async_dismiss"


def _sensor(hass, registry, index=0, **kwargs):
    return _register(
        hass, registry, CLIMATES[index], "calibrated", f"ready_{index}", **kwargs
    )


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("alerts", [False, True])
@pytest.mark.parametrize("restore", [False, True])
async def test_alert_is_not_a_motor_policy(
    hass, mqtt_mock, entity_registry, freezer, index, alerts, restore
):
    async with _room(
        hass, mqtt_mock, calibration_alerts=alerts, enabled=restore
    ) as entry:
        name = _sensor(hass, entity_registry, index)
        with patch(_NOTICE) as notify, patch(_DISMISS) as clear:
            hass.states.async_set(name, "off")
            await hass.async_block_till_done()
            valve = CLIMATES[index]
            member = _members(hass, entity_registry, entry)[valve]
            assert member["calibration_state"] == "off"
            assert (member["health"] == "attention") == alerts
            assert member["health_reason"] == "uncalibrated"
            assert entry.runtime_data.sync.guard(valve).blocked()
            assert _status(entry, 1 - index)["status"] == "ok"
            assert notify.call_count == int(alerts)
            await _advance(hass, freezer, 65)
            assert notify.call_count == int(alerts)
            hass.states.async_set(name, "on")
            await hass.async_block_till_done()
            assert clear.call_count == int(alerts)
            assert entry.runtime_data.sync.guard(valve).blocked()
            await _advance(hass, freezer, 31)
            assert _status(entry, index)["status"] == "ok"
            assert not [c for c in _commands(mqtt_mock) if "calibrate" in c[0]]


@pytest.mark.parametrize(
    ("value", "attrs"),
    [
        ("unknown", {}),
        ("unavailable", {}),
        ("on", {"restored": True}),
        ("on", {"assumed_state": True}),
        ("off", {"restored": True}),
        (None, {}),
    ],
)
async def test_lost_report_has_grace_then_one_distinct_notice(
    hass, mqtt_mock, entity_registry, freezer, value, attrs
):
    async with _room(hass, mqtt_mock, delay=45) as entry:
        name = _sensor(hass, entity_registry)
        hass.states.async_set(name, "on")
        await hass.async_block_till_done()
        with patch(_NOTICE) as notify, patch(_DISMISS) as clear:
            if value is None:
                hass.states.async_remove(name)
            else:
                hass.states.async_set(name, value, attrs)
            await _advance(hass, freezer, 44)
            assert _status(entry)["status"] == "recovering"
            notify.assert_not_called()
            await _advance(hass, freezer, 2)
            assert _status(entry) == {
                "status": "attention",
                "reason": "calibration_unknown",
            }
            member = _members(hass, entity_registry, entry)[CLIMATES[0]]
            assert member["health"] == "attention"
            assert "calibration_revision" not in member
            assert member["calibration_state"] in ("unknown", "unavailable")
            await _advance(hass, freezer, 60)
            notify.assert_called_once()
            assert CLIMATES[0] in notify.call_args.args[2]
            assert "status" in notify.call_args.args[1]
            hass.states.async_set(name, "on")
            await hass.async_block_till_done()
            assert _status(entry)["status"] == "ok"
            clear.assert_called_once()
            assert clear.call_args.args[1] == notify.call_args.args[3]


async def test_zigbee_restart_not_a_failed_calibration(
    hass, mqtt_mock, entity_registry, freezer
):
    async with _room(hass, mqtt_mock) as entry:
        with patch(_NOTICE) as notify:
            name = _sensor(hass, entity_registry)
            for value, seconds in (
                ("on", 1),
                ("unavailable", 14),
                ("on", 2),
                ("unknown", 21),
                ("on", 65),
            ):
                hass.states.async_set(name, value)
                await _advance(hass, freezer, seconds)
            notify.assert_not_called()
            assert _status(entry)["status"] == "ok"


@pytest.mark.parametrize(
    "policy,alerts,notify_error,red",
    [
        ("notify", False, True, False),
        ("indicator", True, True, True),
        ("prompt", True, False, True),
    ],
)
async def test_missing_data_obeys_alert_preferences(
    hass, mqtt_mock, entity_registry, freezer, policy, alerts, notify_error, red
):
    async with _room(
        hass,
        mqtt_mock,
        {"calibration": policy},
        calibration_alerts=alerts,
        notify_error=notify_error,
    ) as entry:
        with patch(_NOTICE) as notify:
            name = _sensor(hass, entity_registry)
            hass.states.async_set(name, "unknown")
            await _advance(hass, freezer, 61)
            assert (_status(entry)["status"] == "attention") == red
            notify.assert_not_called()


@pytest.mark.parametrize("fault", ["setup", "valve_alarm"])
async def test_mute_does_not_hide_other_faults(hass, mqtt_mock, entity_registry, fault):
    async with _room(hass, mqtt_mock, calibration_alerts=False) as entry:
        name = _sensor(hass, entity_registry)
        other = _register(hass, entity_registry, CLIMATES[0], fault, "unrelated_name")
        hass.states.async_set(name, "off")
        hass.states.async_set(other, "on")
        await hass.async_block_till_done()
        assert _status(entry) == {"status": "attention", "reason": fault}


async def test_alarm_clears_after_confirmed_off_with_restoration_disabled(
    hass, mqtt_mock, entity_registry, freezer
):
    async with _room(hass, mqtt_mock, enabled=False, calibration_alerts=False):
        alarm = _register(hass, entity_registry, CLIMATES[0], "valve_alarm", "fault")
        with patch(_NOTICE) as notify, patch(_DISMISS) as clear:
            hass.states.async_set(alarm, "on")
            await hass.async_block_till_done()
            notify.assert_called_once()
            hass.states.async_set(alarm, "unavailable")
            await _advance(hass, freezer, 60)
            clear.assert_not_called()
            hass.states.async_set(alarm, "off")
            await hass.async_block_till_done()
            clear.assert_called_once()
            assert clear.call_args.args[1] == notify.call_args.args[3]


async def test_missing_optional_sensor_or_wrong_device_not_an_alarm(
    hass, mqtt_mock, entity_registry, freezer
):
    async with _room(hass, mqtt_mock) as entry:
        name = _sensor(hass, entity_registry, owner=CLIMATES[1])
        hass.states.async_set(name, "off")
        await _advance(hass, freezer, 75)
        for valve in _members(hass, entity_registry, entry).values():
            assert valve["calibration_state"] == "missing"
            assert valve["health"] == "ok"
