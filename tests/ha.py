"""Use the test helpers shipped for the Core version under test."""

from importlib.util import find_spec

if find_spec("pytest_homeassistant"):
    from pytest_homeassistant import common
else:
    # Core 2026.10 predates the official pytest-homeassistant package.
    from pytest_homeassistant_custom_component import common

MockConfigEntry = common.MockConfigEntry
async_fire_mqtt_message = common.async_fire_mqtt_message
async_fire_time_changed = common.async_fire_time_changed
async_mock_service = common.async_mock_service
mock_component = common.mock_component
