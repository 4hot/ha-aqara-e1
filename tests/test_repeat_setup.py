"""MQTT reconnects four seconds after a user command and settings save."""

from tests.switch_setup import switch_setup_cases

test_user_toggle_in_setup = switch_setup_cases(reconnect=True)
