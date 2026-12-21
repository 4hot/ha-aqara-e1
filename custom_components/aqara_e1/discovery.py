"""Resolve the Zigbee2MQTT features belonging to one E1."""

from collections.abc import Mapping

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import CONF_CLIMATE, CONF_NUMBER, CONF_SELECT


class ValveIdentity:
    """Keep the saved MQTT identity independent of mutable HA entity names."""

    def __init__(
        self, hass: HomeAssistant, controls: Mapping[str, str], uid: str | None
    ) -> None:
        self.registry = er.async_get(hass)
        self.climate = controls[CONF_CLIMATE]
        self.uid = uid
        self._siblings = {
            controls[CONF_SELECT]: ("select", "sensor"),
            controls[CONF_NUMBER]: ("number", "external_temperature_input"),
        }

    def matches(self, old: str | None = None, new: str | None = None) -> bool:
        """Check the live registry, optionally validating a proposed rename."""
        registry = self.registry
        climate = registry.async_get(new if old == self.climate else self.climate)
        if (
            not self.uid
            or not climate
            or climate.platform != "mqtt"
            or climate.unique_id != self.uid
            or climate.disabled
            or not climate.device_id
        ):
            return False
        for saved, (domain, feature) in self._siblings.items():
            name = new if old == saved else saved
            # Missing input discovery must still allow the verified selector
            # to fall back to internal. A different owner isolates this E1.
            if (item := registry.async_get(name)) and (
                item.platform != "mqtt"
                or item.device_id != climate.device_id
                or item.unique_id
                != climate.unique_id.replace("_climate_", f"_{feature}_", 1)
                or item.domain != domain
            ):
                return False
        return True

    def writable(self, name: str) -> bool:
        """A retained state alone never authorizes a select or number write."""
        item = self.registry.async_get(name)
        return bool(item and not item.disabled and self.matches())


def thermostat_device(hass: HomeAssistant, entity_id: str) -> dr.AnyDeviceEntry | None:
    """Attach helper entities to the existing MQTT thermostat device."""
    climate = er.async_get(hass).async_get(entity_id)
    if climate and climate.platform == "mqtt" and climate.device_id:
        return dr.async_get(hass).async_get(climate.device_id)
    return None


def mqtt_sibling(
    registry: er.EntityRegistry,
    climate: er.RegistryEntry | None,
    domain: str,
    feature: str,
) -> str | None:
    """Match discovery IDs, even when HA entity IDs have been customized."""
    if not climate or not climate.device_id or climate.platform != "mqtt":
        return None
    prefix, _, suffix = climate.unique_id.partition("_climate_")
    if not prefix or not suffix:
        return None
    entity_id = registry.async_get_entity_id(
        domain, "mqtt", f"{prefix}_{feature}_{suffix}"
    )
    if (
        entity_id
        and (item := registry.async_get(entity_id))
        and item.device_id == climate.device_id
        and not item.disabled
    ):
        return entity_id
    return None
