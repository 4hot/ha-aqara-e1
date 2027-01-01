"""Policy validation, device isolation and Home Assistant navigation."""

import pytest
from homeassistant.components import frontend
from homeassistant.setup import async_setup_component

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.protection import (
    member_policy,
    protection_options,
    validate_protection,
)
from tests.ha import MockConfigEntry, mock_component
from tests.test_config_flow import PRIMARY, TEMPERATURE, section
from tests.test_mqtt import _discover_e1


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        {"unknown": False},
        {"enabled": "true"},
        {"delay": 14},
        {"delay": 121},
        {"retries": True},
        {"retries": 6},
        {"retry_delay": 4},
        {"retry_delay": 61},
        {"notify_error": 1},
        {"calibration_alerts": "false"},
        {"calibration_alerts": 0},
        {"notify_success": 0},
        {"members": ["t2"]},
        {"members": {"t1": {}}},
        {"members": {"t2": {"child_lock": "auto"}}},
        {"members": {"t2": {"calibration": "auto"}}},
        {"members": {"t2": {"sensor": "remember"}}},
        {"members": {"t2": {"valve_alarm": "off"}}},
        {"members": {"t2": {"schedule": "on"}}},
    ],
)
def test_invalid_protection(invalid):
    with pytest.raises(ValueError):
        validate_protection(invalid, {"t2", "t3"})


def test_old_room_and_independent_defaults():
    settings = protection_options({})
    assert settings == {
        "enabled": True,
        "calibration_alerts": True,
        "delay": 30,
        "retries": 3,
        "retry_delay": 10,
        "notify_error": True,
        "notify_success": False,
        "members": {},
    }
    valid = validate_protection(settings, {"t2", "t3"})
    valid["members"]["t2"]["child_lock"] = "on"
    opts = {"protection": valid}
    assert member_policy(opts, "t2")["child_lock"] == "on"
    assert (
        member_policy(opts, "t3")
        == member_policy({}, "t2")
        == {
            "child_lock": "remember",
            "window_detection": "auto",
            "valve_detection": "remember",
            "sensor": "auto",
            "schedule": "auto",
            "calibration": "prompt",
        }
    )


async def test_protection_editor_link_and_no_stale_write(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, data={"climate": PRIMARY}, options=TEMPERATURE
    )
    entry.add_to_hass(hass)
    form = await section(hass, entry, "protection")
    assert form["description_placeholders"]["url"] == (
        f"/aqara-e1-schedule?entry_id={entry.entry_id}&room=1&step=4"
    )
    updated = {**TEMPERATURE, "protection": protection_options({})}
    hass.config_entries.async_update_entry(entry, options=updated)
    await hass.config_entries.options.async_configure(form["flow_id"], {})
    assert entry.options == updated


async def test_first_wizard_link_installs_admin_editor(
    hass, mqtt_mock, monkeypatch, hass_ws_client
):
    """The first graphical wizard must work even without a loaded room."""
    assert await async_setup_component(hass, "websocket_api", {})
    mock_component(hass, "frontend")
    monkeypatch.setattr(frontend, "add_extra_js_url", lambda *args: None)
    await _discover_e1(hass)
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert (
        form["description_placeholders"]["url"]
        == "/aqara-e1-schedule?entry_id=new&room=1"
    )
    await hass.async_block_till_done()
    assert frontend.async_panel_exists(hass, "aqara-e1-schedule")
    ws = await hass_ws_client()
    await ws.send_json_auto_id({"type": f"{DOMAIN}/room/get", "entry_id": "new"})
    result = await ws.receive_json()
    assert result["result"]["settings"]["thermostats"] == []
    assert not hass.config_entries.async_entries(DOMAIN)
    hass.config_entries.flow.async_abort(form["flow_id"])
