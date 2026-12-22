"""Resolve the Zigbee2MQTT features belonging to one E1."""

from collections.abc import Mapping
from hashlib import sha256

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_bytes

from .const import (
    CONF_CLIMATE,
    CONF_INPUT_BINDINGS,
    CONF_NUMBER,
    CONF_SELECT,
    CONF_TEMPERATURES,
    CONF_WINDOWS,
)


def input_identity(item: er.RegistryEntry) -> list[str]:
    """Track renames without copying external device identifiers into options."""
    identity = json_bytes([item.platform, item.unique_id, item.device_id])
    return [item.id, sha256(identity).hexdigest()]


def trusted_input(hass: HomeAssistant, bindings: Mapping, name: str) -> bool:
    """Unregistered helpers still work. A reused registered name is not trusted."""
    if not (expected := bindings.get(name)):
        return True
    item = er.async_get(hass).async_get(name)
    return bool(item and not item.disabled and input_identity(item) == expected)


def bind_inputs(
    hass: HomeAssistant, options: dict, selected: Mapping | None = None
) -> None:
    """Follow a registered input across renames without changing priority."""
    registry = er.async_get(hass)
    previous = options.get(CONF_INPUT_BINDINGS, {})
    updated = {}
    for key in (CONF_TEMPERATURES, CONF_WINDOWS):
        if key not in options:
            continue
        moved = {}
        for name in options[key]:
            expected = (
                previous.get(name) if not selected or key not in selected else None
            )
            if expected:
                # A room can be disabled or unloaded when the registry changes.
                item = registry.async_get(expected[0])
                if item and input_identity(item) == expected:
                    moved[name] = item.entity_id
            elif item := registry.async_get(name):
                expected = input_identity(item)
            if expected:
                updated[name] = expected
        names = [moved.get(name, name) for name in options[key]]
        if moved and len(names) == len(set(names)):
            saved = {dest: updated.pop(src) for src, dest in moved.items()}
            updated.update(saved)
            options[key] = names
    if updated:
        options[CONF_INPUT_BINDINGS] = updated
    else:
        options.pop(CONF_INPUT_BINDINGS, None)


def mqtt_control_ids(uid: str) -> dict[str, tuple[str, str]]:
    """Derive the three MQTT registry keys from the stored climate unique ID."""
    prefix, _, suffix = uid.partition("_climate_")
    if not prefix or not suffix:
        return {}
    return {
        CONF_CLIMATE: ("climate", uid),
        CONF_SELECT: ("select", f"{prefix}_sensor_{suffix}"),
        CONF_NUMBER: ("number", f"{prefix}_external_temperature_input_{suffix}"),
    }


class ValveIdentity:
    """Keep the saved MQTT identity independent of mutable HA entity names."""

    def __init__(
        self, hass: HomeAssistant, controls: Mapping[str, str], uid: str | None
    ) -> None:
        self.registry = er.async_get(hass)
        self._controls = dict(controls)
        self._ids = mqtt_control_ids(uid) if uid else {}

    def resolved(self) -> Mapping[str, str]:
        """Resolve the whole E1 from one registry snapshot, never by display name."""
        controls = dict(self._controls)
        for key, (domain, uid) in self._ids.items():
            if name := self.registry.async_get_entity_id(domain, "mqtt", uid):
                controls[key] = name
        return controls if self._matches(controls) else self._controls

    def matches(self) -> bool:
        """Authorize only the IDs currently used by this controller."""
        return self._matches(self._controls)

    def _matches(self, controls: Mapping[str, str]) -> bool:
        registry = self.registry
        climate = registry.async_get(controls[CONF_CLIMATE])
        if (
            not self._ids
            or not climate
            or climate.domain != "climate"
            or climate.platform != "mqtt"
            or climate.unique_id != self._ids[CONF_CLIMATE][1]
            or climate.disabled
            or not climate.device_id
        ):
            return False
        for key in (CONF_SELECT, CONF_NUMBER):
            domain, uid = self._ids[key]
            # Missing input discovery must still allow the verified selector
            # to fall back to internal. A moved or reused ID is not missing.
            if not (item := registry.async_get(controls[key])):
                if registry.async_get_entity_id(domain, "mqtt", uid):
                    return False
                continue
            if (
                item.platform != "mqtt"
                or item.device_id != climate.device_id
                or item.unique_id != uid
                or item.domain != domain
            ):
                return False
        return True

    def writable(self, name: str) -> bool:
        """A retained state alone never authorizes a select or number write."""
        if name not in (self._controls[CONF_SELECT], self._controls[CONF_NUMBER]):
            return False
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
