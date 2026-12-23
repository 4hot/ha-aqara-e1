"""Connection checks that also work before the broker entry has started."""

from homeassistant.components import mqtt
from homeassistant.core import HomeAssistant


def mqtt_connected(hass: HomeAssistant) -> bool:
    """Treat an absent or not yet initialized MQTT client as offline."""
    try:
        return mqtt.is_connected(hass)
    except (KeyError, AttributeError):
        # A retained E1 registry entry can outlive the client during removal.
        return False
