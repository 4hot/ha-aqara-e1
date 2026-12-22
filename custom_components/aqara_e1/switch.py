"""Device controls backed by a single Home Assistant schedule per room."""

import logging
from hashlib import sha256
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)
from homeassistant.util import dt as dt_util

from . import E1Controller, E1Entry
from .calibration import card_health
from .const import (
    CONF_SCHEDULE,
    CONF_SYNC_MODE,
    CONF_SYNC_TEMPERATURE,
    DOMAIN,
)
from .discovery import mqtt_sibling, thermostat_device
from .schedule import native_state

_LOGGER = logging.getLogger(__name__)

# These are Zigbee2MQTT discovery keys, not HA entity IDs. The E1's own
# Schedule switch is deliberately absent from the card's controls.
_FEATURES = {
    "battery": ("sensor", "battery"),
    "sensor": ("select", "sensor"),
    "child_lock": ("switch", "switch_child_lock"),
    "valve_detection": ("switch", "switch_valve_detection"),
    "valve_alarm": ("binary_sensor", "valve_alarm"),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: E1Entry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Attach a switch to each radiator. An HA entity can have only one device."""
    coordinator = ScheduleCoordinator(hass, entry)
    switches = [
        RoomScheduleSwitch(coordinator, valve)
        for valve in entry.runtime_data.controllers.values()
    ]
    # Release the secondary switches when a thermostat leaves the room.
    current = {switch.unique_id for switch in switches}
    registry = er.async_get(hass)
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            item.domain == "switch"
            and item.platform == DOMAIN
            and item.unique_id.endswith("_schedule")
            and item.unique_id not in current
        ):
            registry.async_remove(item.entity_id)
    async_add_entities(switches)


def _card_ref(item: er.RegistryEntry) -> str:
    """Distinguish renames from replacements without publishing MQTT identifiers."""
    return sha256(f"{item.id}:{item.device_id}".encode()).hexdigest()[:24]


def _bindings(registry: er.EntityRegistry, valve: E1Controller) -> dict[str, str]:
    climate = registry.async_get(valve.windows.climate)
    found = {}
    if climate and climate.device_id:
        found["valve_ref"] = _card_ref(climate)
    for key, (domain, feature) in _FEATURES.items():
        if entity_id := mqtt_sibling(registry, climate, domain, feature):
            found[key] = entity_id
            if domain == "switch" and (item := registry.async_get(entity_id)):
                found[f"{key}_ref"] = _card_ref(item)
    for key in ("mean", "ventilation"):
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{valve.key}_{key}")
        if entity_id and (item := registry.async_get(entity_id)) and not item.disabled:
            found[key] = entity_id
    return found


class ScheduleCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Observe the room once, independently of how many switches are enabled."""

    def __init__(self, hass: HomeAssistant, entry: E1Entry) -> None:
        super().__init__(hass, _LOGGER, name=f"{DOMAIN}.schedule", config_entry=entry)
        self.entry = entry
        self._room = entry.runtime_data
        self._health_entities: set[str] = set()
        self._cancel_health = None
        entry.async_on_unload(self._stop_health)
        self._refresh_bindings()
        self._publish()
        for valve in self._room.controllers.values():
            entry.async_on_unload(valve.async_add_listener(self._publish))
        entry.async_on_unload(
            hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_changed
            )
        )

    @callback
    def _stop_health(self) -> None:
        if self._cancel_health is not None:
            self._cancel_health()
            self._cancel_health = None

    @callback
    def _refresh_bindings(self) -> None:
        registry = er.async_get(self.hass)
        self._device_ids = {
            item.device_id
            for name in self._room.controllers
            if (item := registry.async_get(name)) and item.device_id
        }
        self._members = {
            name: _bindings(registry, valve)
            for name, valve in self._room.controllers.items()
        }
        # A late "alarm off" report or a newly discovered button can make
        # calibration available without changing the existing setup fault.
        entities = {
            entity_id
            for name in self._members
            for domain, key in (
                ("button", "calibrate"),
                ("button", "button_calibrate"),
                ("binary_sensor", "valve_alarm"),
                ("binary_sensor", "setup"),
                ("binary_sensor", "calibrated"),
            )
            if (
                entity_id := mqtt_sibling(
                    registry, registry.async_get(name), domain, key
                )
            )
        }
        if entities != self._health_entities:
            self._stop_health()
            self._health_entities = entities
            if entities:
                self._cancel_health = async_track_state_change_event(
                    self.hass, list(entities), self._health_reported
                )

    @callback
    def _health_reported(self, event) -> None:
        self._publish()

    @callback
    def _registry_changed(self, event) -> None:
        """Handle late discovery, renames, disabled entities and removals."""
        registry = er.async_get(self.hass)
        entity_id = event.data["entity_id"]
        old = event.data.get("old_entity_id", entity_id)
        item = registry.async_get(entity_id)
        # Filter unrelated registry events before looking up any device siblings.
        known = (
            old in self._health_entities
            or old in self._members
            or any(old in links.values() for links in self._members.values())
        )
        if not known:
            if not item:
                return
            if item.config_entry_id != self.entry.entry_id and not (
                item.platform == "mqtt" and item.device_id in self._device_ids
            ):
                return
        self._refresh_bindings()
        self._publish()

    @property
    def is_on(self) -> bool:
        return self.entry.options.get(CONF_SCHEDULE, {}).get("enabled", False)

    def _can_enable(self) -> bool:
        return (
            self._room.connected
            and not self._room.stopped
            and all(
                self._room.trusted(climate)
                and native_state(self.hass, climate) is False
                for climate in self._room.controllers
            )
        )

    @callback
    def _publish(self) -> None:
        options = self.entry.options
        now = dt_util.utcnow()
        members = {}
        for name, valve in self._room.controllers.items():
            if not self._room.trusted(name):
                continue
            phase = valve.schedule.phase(
                now,
                connected=self._room.connected,
                paused=valve.windows.open is not False
                or valve.windows.saved is not None
                or self._room.sync.schedule_paused(name),
            )
            members[name] = {
                **self._members[name],
                "phase": phase,
                **card_health(valve),
            }
        data = {
            "aqara_e1": True,
            "entry_id": self.entry.entry_id,
            "members": members,
            "has_intervals": any(options.get(CONF_SCHEDULE, {}).get("week", ())),
            "can_enable": self._can_enable(),
            CONF_SYNC_TEMPERATURE: options.get(CONF_SYNC_TEMPERATURE, False),
            CONF_SYNC_MODE: options.get(CONF_SYNC_MODE, False),
        }
        if self.data != data:
            self.async_set_updated_data(data)

    @callback
    def set_enabled(self, enabled: bool) -> None:
        """Change only the enable bit, using the same options as the editor."""
        if self.is_on == enabled:
            return
        options = self.entry.options
        plan = options.get(CONF_SCHEDULE, {})
        if enabled and not any(plan.get("week", ())):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="empty_schedule"
            )
        if enabled and not self._can_enable():
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="native_schedule"
            )
        self.hass.config_entries.async_update_entry(
            self.entry,
            options={**options, CONF_SCHEDULE: {**plan, "enabled": enabled}},
        )


class RoomScheduleSwitch(CoordinatorEntity[ScheduleCoordinator], SwitchEntity):
    """A device-local control of the same saved weekly plan."""

    _attr_has_entity_name = True
    _attr_translation_key = "schedule"
    _attr_icon = "mdi:calendar-clock"
    _unrecorded_attributes = frozenset({"members", "entry_id", "climate_entity"})

    def __init__(self, coordinator: ScheduleCoordinator, valve: E1Controller) -> None:
        super().__init__(coordinator)
        self._climate = valve.windows.climate
        self.device_entry = (
            thermostat_device(coordinator.hass, self._climate)
            if valve.identity.matches()
            else None
        )
        # For the primary E1, key == entry_id. Reuse the 0.5.0 registry entry
        # including user renames, references and existing automation targets.
        self._attr_unique_id = f"{valve.key}_schedule"
        self._attr_translation_placeholders = {"room": coordinator.entry.title}

    @property
    def suggested_object_id(self) -> str:
        # HA prefixes the object ID with the name of the linked device.
        if self.device_entry:
            return f"{DOMAIN}_schedule"
        return f"{DOMAIN}_{self._climate.partition('.')[2][:200]}_schedule"

    @property
    def is_on(self) -> bool:
        return self.coordinator.is_on

    @property
    def available(self) -> bool:
        return super().available and self._climate in self.coordinator.data["members"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # Share the plan, but expose only this E1's card bindings.
        data = self.coordinator.data
        members = data["members"]
        return {
            **data,
            "climate_entity": self._climate,
            "member_count": len(members),
            "members": {self._climate: members[self._climate]}
            if self._climate in members
            else {},
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.set_enabled(False)
