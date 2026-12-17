"""Load the integration from this checkout."""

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
