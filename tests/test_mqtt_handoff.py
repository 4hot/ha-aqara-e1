"""Return control safely when the MQTT client is missing."""

from unittest.mock import patch

import pytest
from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import issue_registry as ir

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.window_detection import FIELD, _identity, _store
from custom_components.aqara_e1.windows import snapshot_store
from tests.ha import MockConfigEntry
from tests.test_disable import WINDOW, _disable
from tests.test_mqtt import _advance, _commands, _report, _respond
from tests.test_recovery_settings import _state
from tests.test_window_detection import _managed, _sent


def _issue(hass, key, kind):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"{kind}_recovery_{key}")


@pytest.mark.parametrize("detector", ["owned", "skip", "absent"])
async def test_remove_before_mqtt_ready(
    hass, device_registry, entity_registry, detector
):
    """Registry entries survive a restart, even before MQTT can create its client."""
    broker = MockConfigEntry(domain="mqtt", state=ConfigEntryState.SETUP_RETRY)
    broker.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=broker.entry_id,
        identifiers={("mqtt", "zigbee2mqtt_0x1234")},
        model_id="SRTS-A01",
    )

    def control(domain, feature):
        return entity_registry.async_get_or_create(
            domain,
            "mqtt",
            f"0x1234_{feature}_zigbee2mqtt",
            suggested_object_id="t2",
            device_id=device.id,
            config_entry=broker,
        )

    climate = control("climate", "climate")
    switch = control("switch", "switch_window_detection")
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=climate.unique_id,
        data={
            "climate": climate.entity_id,
            "sensor_select": control("select", "sensor").entity_id,
            "temperature_input": control(
                "number", "external_temperature_input"
            ).entity_id,
        },
        options={"windows": [WINDOW]},
    )
    entry.add_to_hass(hass)
    key = entry.entry_id
    if detector == "owned":
        original = _identity(hass, entry.unique_id, switch.entity_id)
        assert original
        await _store(hass, key).async_save(original)
    elif detector == "skip":
        await _store(hass, key).async_save({"skip": True})

    await hass.config_entries.async_remove(key)
    await hass.async_block_till_done()
    assert hass.config_entries.async_get_entry(key) is None
    assert _issue(hass, key, "removal").is_persistent
    warning = _issue(hass, key, "detector")
    if detector == "owned":
        assert warning.is_persistent
        assert warning.translation_placeholders == {"climate": climate.entity_id}
    else:
        assert warning is None
    assert await _store(hass, key).async_load() is None


@pytest.mark.parametrize("error", [KeyError, AttributeError])
@pytest.mark.parametrize("remove", [False, True], ids=["disable", "remove"])
async def test_lost_client_during_pause(hass, mqtt_mock, freezer, error, remove):
    """Live-looking states cannot authorize writes after the client disappears."""
    entry, _ = await _managed(hass, mqtt_mock, freezer)
    key = entry.entry_id
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", mode="off")
    mqtt_mock.async_publish.reset_mock()
    with patch.object(mqtt, "is_connected", side_effect=error):
        if remove:
            await hass.config_entries.async_remove(key)
        else:
            await _disable(hass, entry)
    assert _issue(hass, key, "detector").is_persistent
    warning = _issue(hass, key, "removal" if remove else "disable")
    assert warning.is_persistent
    assert warning.translation_placeholders["temperature"] == "22.5 °C"
    snapshot = await snapshot_store(hass, key).async_load()
    if remove:
        assert snapshot is None
    else:
        assert snapshot["deferred"] and snapshot["pause_confirmed"]
    assert await _store(hass, key).async_load() is None
    hass.states.async_set(WINDOW, "off")
    await _advance(hass, freezer, 1801)
    assert not _commands(mqtt_mock)


async def test_client_lost_before_detector_reply(hass, mqtt_mock, freezer):
    """An offline reply cannot clear the warning or trigger a second command."""
    entry, _ = await _managed(hass, mqtt_mock, freezer)
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    assert len(_sent(mqtt_mock)) == 1
    with patch.object(mqtt, "is_connected", side_effect=KeyError):
        await _state(hass, 0, FIELD, "on")
        await _advance(hass, freezer, 16)
        assert _issue(hass, entry.entry_id, "detector").is_persistent
    await _advance(hass, freezer, 65)
    assert len(_sent(mqtt_mock)) == 1
