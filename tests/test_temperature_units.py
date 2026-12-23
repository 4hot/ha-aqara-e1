"""HA display units may change while Zigbee2MQTT still uses native Celsius."""

import json
from dataclasses import asdict

import pytest

from custom_components.aqara_e1.schedule import TemporaryTarget
from custom_components.aqara_e1.windows import Snapshot
from tests import test_mqtt as e1
from tests.test_disable import WINDOW
from tests.test_removal import _issue
from tests.test_schedule import FIRST, PLAN, setpoints, wed


@pytest.fixture
def climate_celsius(monkeypatch):
    """Advertise a Celsius E1, optionally overriding the HA display precision."""
    send = e1.async_fire_mqtt_message

    def configure(precision=None):
        def send_config(hass, topic, blob):
            if topic.startswith("homeassistant/climate/"):
                config = json.loads(blob)
                config["temperature_unit"] = "C"
                if precision is not None:
                    config["precision"] = precision
                blob = json.dumps(config)
            return send(hass, topic, blob)

        monkeypatch.setattr(e1, "async_fire_mqtt_message", send_config)

    return configure


def _targets(mqtt_mock):
    """Inspect the actual numbers sent to the MQTT target command topic."""
    return [float(value) for _, value in setpoints(mqtt_mock)]


@pytest.mark.parametrize(
    ("system", "precision", "display"),
    [
        ("metric", None, 21),
        ("us_customary", None, 70),
        ("us_customary", 0.5, 70),
        ("us_customary", 0.1, 69.8),
    ],
)
@pytest.mark.parametrize("reload_room", [False, True])
@pytest.mark.parametrize("manual_edit", [False, True])
async def test_schedule_acknowledgement(
    hass,
    mqtt_mock,
    climate_celsius,
    freezer,
    system,
    precision,
    display,
    reload_room,
    manual_edit,
):
    """A rounded reply must not replace the baseline or hide a later dial edit."""
    climate_celsius(precision)
    await hass.config.async_update(unit_system=system)
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 08:59:51+00:00")  # Wednesday, nine seconds to 10:00
    entry = await e1._setup_e1(hass, mqtt_mock, "off", schedule=PLAN)
    try:
        # 20 °C / 68 °F is exact in every precision under test.
        await e1._report(hass, "external", target=20)
        await e1._advance(hass, freezer, 9)
        assert _targets(mqtt_mock) == pytest.approx([21])
        await e1._report(hass, "external", target=21)
        assert hass.states.get(FIRST).attributes["temperature"] == display
        mqtt_mock.async_publish.reset_mock()
        if manual_edit:
            await e1._report(hass, "external", target=21.5)
            assert hass.states.get(FIRST).attributes["temperature"] > display
        if reload_room:
            assert await hass.config_entries.async_reload(entry.entry_id)
        await e1._advance(hass, freezer, 65)
        assert not _targets(mqtt_mock)
        await e1._advance(hass, freezer, 4 * 3600 - 65)
        if manual_edit:
            assert not _targets(mqtt_mock)
        else:
            assert _targets(mqtt_mock) == pytest.approx([20])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("action", ["off", "away"])
@pytest.mark.parametrize("reload_room", [False, True])
@pytest.mark.parametrize(
    ("start", "end", "target"),
    [
        ("metric", "metric", 22.5),
        ("metric", "us_customary", 22.5),
        ("us_customary", "metric", 20),
        ("us_customary", "us_customary", 20),
    ],
)
async def test_ventilation_units(
    hass, mqtt_mock, climate_celsius, freezer, action, reload_room, start, end, target
):
    """Preserve the native target through a pause, display change and optional reload."""
    climate_celsius()
    await hass.config.async_update(unit_system=start)
    entry = await e1._setup_e1(hass, mqtt_mock, action)
    try:
        await e1._report(hass, "external", target=target)
        hass.states.async_set(WINDOW, "on")
        await e1._advance(hass, freezer, 181)
        paused = (
            {"preset": "away", "target": 5}
            if action == "away"
            else {"mode": "off", "target": target}
        )
        await e1._report(hass, "external", **paused)
        mqtt_mock.async_publish.reset_mock()
        if start != end:
            await hass.config.async_update(unit_system=end)
            await e1._report(hass, "external", **paused)
        if reload_room:
            assert await hass.config_entries.async_reload(entry.entry_id)
        windows = entry.runtime_data.controllers[FIRST].windows
        assert windows.phase == "paused"
        hass.states.async_set(WINDOW, "off")
        await e1._advance(hass, freezer, 1199)
        assert not _targets(mqtt_mock)
        await e1._advance(hass, freezer, 2)
        if action == "off":
            assert (f"{e1.SET}/system_mode", "heat", 0, False) in e1._commands(
                mqtt_mock
            )
        assert (f"{e1.SET}/preset", "manual", 0, False) in e1._commands(mqtt_mock)
        assert _targets(mqtt_mock) == pytest.approx([target])
        await e1._report(hass, "external", target=target)
        assert windows.phase == "idle"
        await e1._advance(hass, freezer, 65)
        assert _targets(mqtt_mock) == pytest.approx([target])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("system", "value", "expected"),
    [
        ("metric", 22.5, 22.5),
        ("us_customary", 68, 68),
        ("us_customary", 22.5, 72.5),
        ("metric", 68, 20),
    ],
)
async def test_stored_targets(hass, system, value, expected):
    """Keep the original v1 fields readable in either direction on rollback."""
    await hass.config.async_update(unit_system=system)
    pause = {
        "mode": "heat",
        "preset": "manual",
        "action": "off",
        "temperature": value,
        "deferred": False,
        "pause_confirmed": True,
    }
    interval = {"manual": value, "period": "2026-01-07-600-840-21", "overridden": False}
    snapshot = Snapshot.from_store(hass, "radiator", pause)
    plan = TemporaryTarget(**interval)
    assert snapshot.temperature_for(hass) == pytest.approx(expected)
    assert plan.manual_for(hass) == pytest.approx(expected)
    assert asdict(snapshot) == pause
    assert asdict(plan) == interval


@pytest.mark.parametrize(
    "start,end", [("us_customary", "metric"), ("metric", "us_customary")]
)
@pytest.mark.parametrize("manual_edit", [False, True])
async def test_units_during_active_slot(
    hass, mqtt_mock, climate_celsius, freezer, start, end, manual_edit
):
    """The same 22.5 °C slot can display as 72 °F. A real 23 °C edit still wins."""
    climate_celsius()
    await hass.config.async_update(unit_system=start)
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-01-07 08:59:51+00:00")
    entry = await e1._setup_e1(hass, mqtt_mock, "off", schedule=wed([600, 840, 22.5]))
    try:
        await e1._report(hass, "external", target=20)
        await e1._advance(hass, freezer, 9)
        assert _targets(mqtt_mock) == pytest.approx([22.5])
        await e1._report(hass, "external", target=22.5)
        mqtt_mock.async_publish.reset_mock()
        await hass.config.async_update(unit_system=end)
        await e1._report(hass, "external", target=22.5)
        if manual_edit:
            await e1._report(hass, "external", target=23)
        await e1._advance(hass, freezer, 65)
        assert not _targets(mqtt_mock)
        await e1._advance(hass, freezer, 4 * 3600 - 65)
        assert _targets(mqtt_mock) == pytest.approx([] if manual_edit else [20])
    finally:
        await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("start", "end", "target", "expected"),
    [
        ("metric", "us_customary", 22.5, "72.5 °F"),
        ("us_customary", "metric", 20, "20 °C"),
    ],
)
async def test_removal_issue_after_unit_change(
    hass, mqtt_mock, climate_celsius, freezer, start, end, target, expected
):
    """An open window blocks heating. Repairs must show the current display units."""
    climate_celsius()
    await hass.config.async_update(unit_system=start)
    entry = await e1._setup_e1(hass, mqtt_mock, "off")
    await e1._report(hass, "external", target=target)
    hass.states.async_set(WINDOW, "on")
    await e1._advance(hass, freezer, 181)
    await e1._report(hass, "external", mode="off", target=target)
    await hass.config.async_update(unit_system=end)
    await e1._report(hass, "external", mode="off", target=target)
    e1._respond(hass, mqtt_mock, mode="off", target=target)
    await hass.config_entries.async_remove(entry.entry_id)
    assert e1._commands(mqtt_mock) == [(f"{e1.SET}/sensor", "internal", 0, False)]
    issue = _issue(hass, entry.entry_id)
    assert issue.is_persistent
    assert issue.translation_placeholders["temperature"] == expected
