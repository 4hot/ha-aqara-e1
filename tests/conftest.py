"""Load the integration from this checkout."""

import json
from unittest.mock import Mock

import pytest


@pytest.fixture(autouse=True)
def load_custom_components(enable_custom_integrations):
    """Allow HA to discover the local custom integration."""


@pytest.fixture
def mqtt_mock(mqtt_mock, mqtt_client_mock):
    """Close the socket simulated by pytest-homeassistant 2026.12 after each test."""
    yield mqtt_mock
    mqtt_client_mock.on_socket_close(mqtt_client_mock, None, Mock(fileno=lambda: -1))


@pytest.fixture
def climate_celsius(monkeypatch):
    """Advertise a Celsius E1, optionally overriding the HA display precision."""
    from tests import test_mqtt as e1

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
