"""Resolve the Zigbee2MQTT features belonging to one E1."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er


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
