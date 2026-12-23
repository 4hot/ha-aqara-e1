"""Local visibility into the chosen temperature and window timers."""

from typing import ClassVar

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.helper_integration import async_remove_helper_devices
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import E1Controller, E1Entry
from .const import DOMAIN
from .discovery import thermostat_device


async def async_setup_entry(
    hass: HomeAssistant,
    entry: E1Entry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Link each sensor pair to the MQTT device that owns the climate entity."""
    registry = er.async_get(hass)
    sensors: list[E1Sensor] = []
    for climate_id, controller in entry.runtime_data.controllers.items():
        device = (
            thermostat_device(hass, climate_id)
            if controller.identity.matches()
            else None
        )
        if device:
            # 0.1.0 used DeviceInfo, which could create a duplicate in HA 2026.12.
            async_remove_helper_devices(
                hass, helper_config_entry_id=entry.entry_id, source_device_id=device.id
            )
        sensors.extend(
            [MeanSensor(controller, device), WindowSensor(controller, device)]
        )

    # A thermostat removed in Options no longer has diagnostic sensors in this room.
    current = {sensor.unique_id for sensor in sensors}
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            item.domain == "sensor"
            and item.platform == DOMAIN
            and item.unique_id not in current
        ):
            registry.async_remove(item.entity_id)
    async_add_entities(sensors)


class E1Sensor(CoordinatorEntity[E1Controller], SensorEntity):
    """Base class for push updates from one controller."""

    _attr_has_entity_name = True

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.identity.matches()

    def __init__(
        self, controller: E1Controller, device: dr.AnyDeviceEntry | None
    ) -> None:
        super().__init__(controller)
        self.device_entry = device
        self._attr_unique_id = f"{controller.key}_{self._attr_translation_key}"


class MeanSensor(E1Sensor):
    """Computed room temperature, before MQTT transmission."""

    _attr_translation_key = "mean"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    @property
    def native_value(self) -> float | None:
        return self.coordinator.feed.room.mean

    @property
    def extra_state_attributes(self):
        feed = self.coordinator.feed
        select = self.hass.states.get(feed.select)
        active = feed.room.active_source
        health = self.coordinator.recovery.diagnostics()
        return {
            "recovery_status": health["status"],
            "recovery_reason": health["reason"],
            "available_sources": feed.room.count,
            "temperature_mode": feed.room.mode,
            "active_source_index": feed.room.sources.index(active) + 1
            if active is not None
            else None,
            "sensor_mode": select.state if select else None,
            "feed_status": feed.status,
            "fallback_at": feed.fallback_at.isoformat()
            if feed.fallback_at and (not select or select.state != "internal")
            else None,
        }


class WindowSensor(E1Sensor):
    """Show why heating is on hold and when the next action is due."""

    _attr_translation_key = "ventilation"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = [
        "idle",
        "disabled",
        "unknown_contacts",
        "waiting_open",
        "unchanged",
        "paused",
        "waiting_close",
        "restoring",
        "unconfirmed",
    ]
    _attr_icon = "mdi:window-open-variant"

    @property
    def native_value(self) -> str:
        return self.coordinator.windows.phase

    @property
    def extra_state_attributes(self):
        windows = self.coordinator.windows
        return {
            # A closed window and a pending return to heat can coexist. Don't
            # infer contact state from the phase, or show "closed" without inputs.
            "window_open": windows.open if windows.contacts else None,
            "deadline": windows.deadline.isoformat() if windows.deadline else None,
            "saved_mode": windows.saved.mode if windows.saved else None,
            "saved_preset": windows.saved.preset if windows.saved else None,
            "saved_temperature": windows.saved.temperature_for(windows.hass)
            if windows.saved
            else None,
        }
