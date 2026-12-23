"""HA select optimistic echo is not confirmation from the head."""

import json
from unittest.mock import patch

import pytest

from tests.ha import async_fire_mqtt_message
from tests.test_mqtt import SET, _advance, _commands, _report, _setup_e1


@pytest.mark.parametrize("kind", ["confirmed", "missing", "optimistic"])
async def test_live_selector_echo(hass, mqtt_mock, freezer, kind):
    def discover(hass, topic, blob, *args, **kwargs):
        if topic.startswith("homeassistant/select/") and kind == "optimistic":
            cfg = json.loads(blob)
            cfg["optimistic"] = True
            blob = json.dumps(cfg)
        async_fire_mqtt_message(hass, topic, blob, *args, **kwargs)

    with patch("tests.test_mqtt.async_fire_mqtt_message", discover):
        entry = await _setup_e1(hass, mqtt_mock, "off", fallback_delay=5)
    try:
        # The last real MQTT signal from the head was 'internal'.
        if kind == "confirmed":
            await _report(hass, "external")
        selector = hass.states.get("select.radiator")
        assert bool(selector.attributes.get("assumed_state")) == (kind == "optimistic")
        feed = entry.runtime_data.controllers["climate.radiator"].feed
        await _advance(hass, freezer, 301)
        published = [(k.removeprefix(SET), v) for k, v, *_ in _commands(mqtt_mock)]
        if kind != "confirmed":
            assert not any(k == "/external_temperature_input" for k, v in published)
            assert feed.status == "selector_unconfirmed"
            assert ("/sensor", "internal") in published
        else:
            assert (
                "/external_temperature_input",
                "20.5",
            ) in published and feed.status == "sent"
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
