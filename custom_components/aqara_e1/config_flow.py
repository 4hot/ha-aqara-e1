"""Configure one room with shared sensors and one or more Zigbee2MQTT E1s."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import probatio
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    CONF_ACTION,
    CONF_CLIMATE,
    CONF_CLOSE_DELAY,
    CONF_EXTRA_THERMOSTATS,
    CONF_FALLBACK_DELAY,
    CONF_INPUT_BINDINGS,
    CONF_NUMBER,
    CONF_OPEN_DELAY,
    CONF_SCHEDULE,
    CONF_SELECT,
    CONF_SYNC_MODE,
    CONF_SYNC_TEMPERATURE,
    CONF_TEMPERATURE_MODE,
    CONF_TEMPERATURES,
    CONF_UNIQUE_ID,
    CONF_WINDOWS,
    DEFAULT_FALLBACK_DELAY,
    DOMAIN,
    PANEL_PATH,
)
from .discovery import bind_inputs, mqtt_control_ids, mqtt_sibling, trusted_input
from .protection import CONF_PROTECTION
from .schedule import native_state

_SECTIONS = {
    "thermostats": (CONF_EXTRA_THERMOSTATS, CONF_SYNC_TEMPERATURE, CONF_SYNC_MODE),
    "temperature": (CONF_TEMPERATURES, CONF_TEMPERATURE_MODE, CONF_FALLBACK_DELAY),
    "ventilation": (CONF_WINDOWS, CONF_ACTION, CONF_OPEN_DELAY, CONF_CLOSE_DELAY),
}


def _editor_link(entry: config_entries.ConfigEntry) -> dict[str, str]:
    """Create links only for the room whose entry Home Assistant has saved."""
    query = urlencode({"entry_id": entry.entry_id})
    return {"url": f"/{PANEL_PATH}?{query}"}


def group_title(
    hass: HomeAssistant, data: Mapping[str, Any], options: Mapping[str, Any]
) -> str:
    """Include every room member in the entry title, even before MQTT is ready."""
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    names = {}
    for member in (data, *options.get(CONF_EXTRA_THERMOSTATS, [])):
        entity_id = member[CONF_CLIMATE]
        state = hass.states.get(entity_id)
        name = state and state.attributes.get("friendly_name")
        if not name and (item := registry.async_get(entity_id)):
            name = item.name
            if (
                not name
                and item.device_id
                and (device := devices.async_get(item.device_id))
            ):
                # The registry can use the integration title for unnamed devices.
                name = device.name_by_user or (
                    device.name if device.name != "MQTT" else None
                )
        names[entity_id] = name or entity_id.partition(".")[2]
    occurrences = Counter(names.values())
    return " + ".join(
        name if occurrences[name] == 1 else f"{name} ({entity_id})"
        for entity_id, name in names.items()
    )


def _thermostats(hass: HomeAssistant) -> dict[str, er.RegistryEntry]:
    """Offer only enabled MQTT climate entities on an E1 device."""
    devices = dr.async_get(hass)
    return {
        item.entity_id: item
        for item in er.async_get(hass).entities.values()
        if item.domain == "climate"
        and item.platform == "mqtt"
        and not item.disabled
        and item.device_id
        and (device := devices.async_get(item.device_id))
        and not device.disabled
        and (
            device.model_id == "SRTS-A01"
            or device.model == "Smart radiator thermostat E1"
        )
    }


def _controls(hass: HomeAssistant, climate: er.RegistryEntry) -> dict[str, str] | None:
    """Resolve siblings from MQTT discovery IDs, even if an entity was renamed."""
    registry = er.async_get(hass)
    source = mqtt_sibling(registry, climate, "select", "sensor")
    value = mqtt_sibling(registry, climate, "number", "external_temperature_input")
    if not source or not value:
        return None
    return {
        CONF_CLIMATE: climate.entity_id,
        CONF_SELECT: source,
        CONF_NUMBER: value,
        CONF_UNIQUE_ID: climate.unique_id,
    }


def _lost_extras(
    hass: HomeAssistant, entry: config_entries.ConfigEntry, selected: list[str]
) -> tuple[str, ...]:
    """Only complete withdrawal of MQTT discovery allows a forced removal."""
    registry = er.async_get(hass)
    lost = []
    for member in entry.options.get(CONF_EXTRA_THERMOSTATS, []):
        if member[CONF_CLIMATE] in selected:
            continue
        # A sleeping, disabled or renamed E1 still has registry entries. Check
        # both the old names and the original MQTT IDs, including the siblings.
        controls = mqtt_control_ids(member[CONF_UNIQUE_ID])
        if controls and all(
            not registry.async_get(member[key])
            and not hass.states.get(member[key])
            and not registry.async_get_entity_id(domain, "mqtt", uid)
            for key, (domain, uid) in controls.items()
        ):
            lost.append(member[CONF_CLIMATE])
    return tuple(lost)


def _resolve(
    hass: HomeAssistant,
    thermostats: dict[str, er.RegistryEntry],
    selected: list[str],
    entry: config_entries.ConfigEntry | None = None,
    lost: tuple[str, ...] = (),
    *,
    schedule_enabled: bool | None = None,
) -> tuple[list[dict[str, str]], str | None]:
    """Resolve and check membership against all rooms, including their extra E1s."""
    if not selected:
        return [], "select_thermostat"
    if len(set(selected)) != len(selected):
        return [], "duplicate"
    used_ids = set()
    used_entities = set()
    for room in hass.config_entries.async_entries(DOMAIN):
        if room is not entry:
            used_ids.add(room.unique_id)
            used_entities.add(room.data.get(CONF_CLIMATE))
            for other in room.options.get(CONF_EXTRA_THERMOSTATS, []):
                used_ids.add(other[CONF_UNIQUE_ID])
                used_entities.add(other[CONF_CLIMATE])
    devices = []
    for entity_id in selected:
        thermostat = thermostats.get(entity_id)
        if not thermostat or not (controls := _controls(hass, thermostat)):
            return [], "missing_controls"
        if thermostat.unique_id in used_ids or entity_id in used_entities:
            return [], "already_configured"
        devices.append(controls)
    if entry is None:
        return devices, None
    if entry.unique_id and entry.unique_id != devices[0][CONF_UNIQUE_ID]:
        return [], "missing_controls"

    # A name can be reused by MQTT discovery while the room still owns the
    # original valve's saved ventilation and heating settings.
    existing = {
        member[CONF_CLIMATE]: member[CONF_UNIQUE_ID]
        for member in entry.options.get(CONF_EXTRA_THERMOSTATS, [])
    }
    requested = {d[CONF_CLIMATE]: d[CONF_UNIQUE_ID] for d in devices[1:]}
    if runtime := getattr(entry, "runtime_data", None):
        for name, controller in runtime.controllers.items():
            if (
                name == selected[0]
                or existing.get(name) in requested.values()
                or name in lost
            ):
                continue
            # A quarantined valve cannot finish an active restore. Allow only an
            # explicit removal if discovery confirms a different E1 at this ID.
            # async_release looks up the original UID and leaves a Repair when
            # the original valve cannot be reached.
            if (
                name not in requested
                and (current := thermostats.get(name))
                and name in existing
                and existing[name] != current.unique_id
                and not er.async_get(hass).async_get_entity_id(
                    "climate", "mqtt", existing[name]
                )
            ):
                continue
            if controller.windows.saved is not None:
                return [], "active_ventilation"
            if controller.schedule.active:
                return [], "active_schedule"
    # Saving a pre-filled list (e.g. to change sync) must never adopt a new
    # physical E1. Remove the old binding first, then explicitly add the new one.
    if any(
        existing[name] != requested[name] for name in existing.keys() & requested.keys()
    ):
        return [], "replaced_thermostat"
    # The HA thermostat form keeps the saved plan. The full room editor can
    # disable it in the same revision that adds an E1 with its own program.
    if schedule_enabled is None:
        schedule_enabled = entry.options.get(CONF_SCHEDULE, {}).get("enabled", False)
    if schedule_enabled and any(
        uid not in existing.values() and native_state(hass, name) is not False
        for name, uid in requested.items()
    ):
        return [], "native_schedule"
    return devices, None


def _thermostat_selector(
    thermostats: dict[str, er.RegistryEntry], primary: str | None = None
) -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(
            domain="climate",
            include_entities=list(thermostats),
            exclude_entities=[primary] if primary else [],
            multiple=True,
            reorder=primary is None,
        )
    )


def _settings_schema(
    hass: HomeAssistant,
    thermostats: dict[str, er.RegistryEntry],
    section: str,
    primary: str | None = None,
) -> probatio.Schema:
    """Use the same fields for the wizard and the individual settings screens."""
    if section == "thermostats":
        selection = (
            probatio.Optional(CONF_EXTRA_THERMOSTATS, default=list)
            if primary
            else probatio.Required(CONF_CLIMATE)
        )
        return probatio.Schema(
            {
                selection: _thermostat_selector(thermostats, primary),
                probatio.Required(
                    CONF_SYNC_TEMPERATURE, default=False
                ): selector.BooleanSelector(),
                probatio.Required(
                    CONF_SYNC_MODE, default=False
                ): selector.BooleanSelector(),
            }
        )

    # Keep local thermostat readings and calculated averages out of the inputs.
    excluded_devices = {item.device_id for item in thermostats.values()}
    excluded = [
        item.entity_id
        for item in er.async_get(hass).entities.values()
        if item.domain in ("sensor", "binary_sensor")
        and (item.platform == DOMAIN or item.device_id in excluded_devices)
    ]
    if section == "temperature":
        return probatio.Schema(
            {
                probatio.Required(CONF_TEMPERATURES): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="sensor",
                        device_class="temperature",
                        multiple=True,
                        reorder=True,
                        exclude_entities=excluded,
                    )
                ),
                probatio.Required(
                    CONF_TEMPERATURE_MODE, default="average"
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=["average", "priority"],
                        translation_key=CONF_TEMPERATURE_MODE,
                        mode=selector.SelectSelectorMode.LIST,
                        sort=False,
                    )
                ),
                probatio.Required(
                    CONF_FALLBACK_DELAY, default=DEFAULT_FALLBACK_DELAY
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=1, max=60, step=1)
                ),
            }
        )
    return probatio.Schema(
        {
            probatio.Optional(CONF_WINDOWS, default=list): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="binary_sensor",
                    multiple=True,
                    exclude_entities=excluded,
                )
            ),
            probatio.Required(CONF_ACTION, default="away"): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=["away", "off"],
                    translation_key=CONF_ACTION,
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            probatio.Required(CONF_OPEN_DELAY, default=3): selector.NumberSelector(
                selector.NumberSelectorConfig(min=3, max=5, step=1)
            ),
            probatio.Required(CONF_CLOSE_DELAY, default=20): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=60, step=1)
            ),
        }
    )


def _is_temperature(hass: HomeAssistant, entity_id: str) -> bool:
    """Keep the outage delay editable when a sensor has lost its live attributes."""
    state = hass.states.get(entity_id)
    if state and (device_class := state.attributes.get("device_class")):
        return device_class == "temperature"
    item = er.async_get(hass).async_get(entity_id)
    return bool(
        item and (item.device_class or item.original_device_class) == "temperature"
    )


def _input_ids(hass: HomeAssistant, domain: str) -> dict[str, tuple]:
    """Remember the registry identities shown in one sensor picker."""
    return {
        item.entity_id: (item.id, item.unique_id, item.device_id)
        for item in er.async_get(hass).entities.values()
        if item.domain == domain
    }


def _validate(
    hass: HomeAssistant, options: dict[str, Any], offered: dict[str, tuple]
) -> dict[str, str]:
    """Validate device classes, unique inputs and whole-minute delays."""

    def unchanged(name: str) -> bool:
        # State-only inputs have no registry identity. Never accept a newly
        # registered entity in their place, including the room's own outputs.
        item = er.async_get(hass).async_get(name)
        return offered.get(name) == (
            (item.id, item.unique_id, item.device_id) if item else None
        )

    errors = {}
    temperatures = options.get(CONF_TEMPERATURES)
    windows = options.get(CONF_WINDOWS, [])
    if temperatures is not None and (
        not temperatures
        or not all(unchanged(s) and _is_temperature(hass, s) for s in temperatures)
    ):
        errors[CONF_TEMPERATURES] = "invalid_temperature"
    if len(windows) > 5 or any(
        not unchanged(name) or not hass.states.get(name) for name in windows
    ):
        errors[CONF_WINDOWS] = "invalid_windows"
    for field in (CONF_TEMPERATURES, CONF_WINDOWS):
        if field in options and len(set(options[field])) != len(options[field]):
            errors[field] = "duplicate"
    for field in (CONF_OPEN_DELAY, CONF_CLOSE_DELAY, CONF_FALLBACK_DELAY):
        if field not in options:
            continue
        if not float(options[field]).is_integer():
            errors[field] = "whole_minutes"
        else:
            options[field] = int(options[field])
    return errors


@dataclass(frozen=True)
class _PreparedRoom:
    """Only the administrator API can prepare this non-JSON input."""

    devices: list[dict[str, str]]
    options: dict[str, Any]


async def async_create_room(
    hass: HomeAssistant, devices: list[dict[str, str]], options: dict[str, Any]
) -> config_entries.ConfigEntry:
    """Finish the graphical wizard via Core's normal create-entry lifecycle."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={"prepared_room": _PreparedRoom(devices, options)},
    )
    if result["type"] is not FlowResultType.CREATE_ENTRY:
        raise ValueError(result.get("reason", "settings_changed"))
    return result["result"]


class AqaraE1ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up a room in order, then offer the optional editor for the saved room."""

    _offered: dict[str, str] | None = None
    _temperature_ids: dict[str, tuple]
    _window_ids: dict[str, tuple]
    _selected: list[str]
    _identities: list[str]
    _sync: dict[str, bool]
    _temperature: dict[str, Any]

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return AqaraE1OptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input and isinstance(
            draft := user_input.get("prepared_room"), _PreparedRoom
        ):
            selected = [d[CONF_CLIMATE] for d in draft.devices]
            if not selected:
                return self.async_abort(reason="no_thermostats")
            await self.async_set_unique_id(draft.devices[0][CONF_UNIQUE_ID])
            self._abort_if_unique_id_configured()
            devices, error = _resolve(self.hass, _thermostats(self.hass), selected)
            if error or devices != draft.devices:
                return self.async_abort(reason=error or "thermostat_changed")
            primary = dict(devices[0])
            primary.pop(CONF_UNIQUE_ID)
            options = {**draft.options, CONF_EXTRA_THERMOSTATS: devices[1:]}
            if options.get(CONF_SCHEDULE, {}).get("enabled") and any(
                native_state(self.hass, name) is not False for name in selected
            ):
                return self.async_abort(reason="native_schedule")
            refreshed = dict(options)
            bind_inputs(self.hass, refreshed, options)
            if (
                refreshed != options
                or not all(
                    _is_temperature(self.hass, name)
                    for name in options[CONF_TEMPERATURES]
                )
                or not all(self.hass.states.get(name) for name in options[CONF_WINDOWS])
                or any(
                    not trusted_input(
                        self.hass, options.get(CONF_INPUT_BINDINGS, {}), name
                    )
                    for name in (*options[CONF_TEMPERATURES], *options[CONF_WINDOWS])
                )
            ):
                return self.async_abort(reason="settings_changed")
            return self.async_create_entry(
                title=group_title(self.hass, primary, options),
                data=primary,
                options=options,
            )
        thermostats = _thermostats(self.hass)
        if not thermostats:
            return self.async_abort(reason="no_thermostats")
        errors = {}
        if user_input is not None:
            selected = user_input[CONF_CLIMATE]
            devices, error = _resolve(self.hass, thermostats, selected)
            if error is None:
                if self._offered is not None and any(
                    self._offered.get(device[CONF_CLIMATE]) != device[CONF_UNIQUE_ID]
                    for device in devices
                ):
                    return self.async_abort(reason="thermostat_changed")
                await self.async_set_unique_id(devices[0][CONF_UNIQUE_ID])
                self._abort_if_unique_id_configured()
                self._selected = selected
                self._identities = [device[CONF_UNIQUE_ID] for device in devices]
                self._sync = {
                    key: user_input[key]
                    for key in (CONF_SYNC_TEMPERATURE, CONF_SYNC_MODE)
                }
                return await self.async_step_temperature()
            errors[CONF_CLIMATE] = error
        self._offered = {name: item.unique_id for name, item in thermostats.items()}
        # A first installation has no loaded entry to register the panel yet.
        if "frontend" in self.hass.config.components:
            from .panel import async_setup_panel

            await async_setup_panel(self.hass)
        schema = _settings_schema(self.hass, thermostats, "thermostats")
        return self.async_show_form(
            step_id="user",
            description_placeholders={"url": f"/{PANEL_PATH}?entry_id=new&room=1"},
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
            last_step=False,
        )

    async def async_step_temperature(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None and not (
            errors := _validate(self.hass, user_input, self._temperature_ids)
        ):
            self._temperature = user_input
            return await self.async_step_ventilation()
        self._temperature_ids = _input_ids(self.hass, "sensor")
        return self.async_show_form(
            step_id="temperature",
            data_schema=self.add_suggested_values_to_schema(
                _settings_schema(self.hass, _thermostats(self.hass), "temperature"),
                user_input,
            ),
            errors=errors,
            last_step=False,
        )

    async def async_step_ventilation(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        thermostats = _thermostats(self.hass)
        errors = {}
        if user_input is not None:
            # A device may have been replaced or claimed while the wizard was open.
            devices, error = _resolve(self.hass, thermostats, self._selected)
            if error:
                return self.async_abort(reason=error)
            if [device[CONF_UNIQUE_ID] for device in devices] != self._identities:
                return self.async_abort(reason="thermostat_changed")
            primary, *extras = devices
            primary.pop(CONF_UNIQUE_ID)
            if _validate(self.hass, self._temperature, self._temperature_ids):
                return await self.async_step_temperature(self._temperature)
            if not (errors := _validate(self.hass, user_input, self._window_ids)):
                options = {
                    **self._sync,
                    **self._temperature,
                    **user_input,
                    CONF_EXTRA_THERMOSTATS: extras,
                }
                bind_inputs(self.hass, options)
                return self.async_create_entry(
                    title=group_title(self.hass, primary, options),
                    data=primary,
                    options=options,
                )
        self._window_ids = _input_ids(self.hass, "binary_sensor")
        return self.async_show_form(
            step_id="ventilation",
            data_schema=self.add_suggested_values_to_schema(
                _settings_schema(self.hass, thermostats, "ventilation"), user_input
            ),
            errors=errors,
            last_step=True,
        )

    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Only now is the entry ID available to the optional fourth step."""
        result["description"] = "schedule"
        result["description_placeholders"] = _editor_link(result["result"])
        return result


class AqaraE1OptionsFlow(config_entries.OptionsFlow):
    """Edit one section at a time without overwriting the rest of the room."""

    _input_ids: dict[str, tuple]
    _original: dict[str, Any]
    _offered: dict[str, str]
    _pending: dict[str, Any]
    _lost: tuple[str, ...]
    _omitted: tuple[str, ...]
    _hidden: tuple[str, ...]
    _input_section: str

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        # Older releases used "init" for a single form with a primary placeholder.
        return await self.async_step_sections()

    async def async_step_sections(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="sections",
            menu_options=[*_SECTIONS, "schedule", "protection"],
            description_placeholders={
                "url": _editor_link(self.config_entry)["url"] + "&room=1"
            },
        )

    async def async_step_protection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Open the room editor with the per-device policies selected."""
        if user_input is not None:
            return self.async_create_entry(data=self.config_entry.options)
        url = _editor_link(self.config_entry)["url"] + "&room=1&step=4"
        return self.async_show_form(
            step_id="protection",
            data_schema=probatio.Schema({}),
            description_placeholders={"url": url},
            last_step=True,
        )

    async def async_step_thermostats(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._section("thermostats", user_input)

    async def async_step_confirm_inputs(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Dropping hidden inputs can change heating even on a delay-only edit."""
        if user_input is not None:
            if not user_input["confirm"]:
                return self.async_abort(reason="removal_cancelled")
            return await self._section(
                self._input_section, self._pending, confirmed=self._omitted
            )
        return self.async_show_form(
            step_id="confirm_inputs",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        "confirm", default=False
                    ): selector.BooleanSelector()
                }
            ),
            description_placeholders={
                "inputs": ", ".join(f"`{name}`" for name in self._omitted)
            },
            last_step=True,
        )

    async def async_step_confirm_removal(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Only explicit consent may discard a lost valve's pending restoration."""
        if user_input is not None:
            if not user_input["confirm"]:
                return self.async_abort(reason="removal_cancelled")
            return await self._section(
                "thermostats", self._pending, confirmed=self._lost
            )
        return self.async_show_form(
            step_id="confirm_removal",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        "confirm", default=False
                    ): selector.BooleanSelector()
                }
            ),
            description_placeholders={
                "thermostats": ", ".join(f"`{name}`" for name in self._lost)
            },
            last_step=True,
        )

    async def async_step_temperature(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._section("temperature", user_input)

    async def async_step_ventilation(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._section("ventilation", user_input)

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Only the graphical editor writes schedules. Closing must be a no-op."""
        entry = self.config_entry
        if user_input is not None:
            return self.async_create_entry(data=entry.options)
        return self.async_show_form(
            step_id="schedule",
            data_schema=probatio.Schema({}),
            description_placeholders=_editor_link(entry),
            last_step=True,
        )

    async def _section(
        self,
        section: str,
        user_input: dict[str, Any] | None,
        *,
        confirmed: tuple[str, ...] = (),
    ) -> ConfigFlowResult:
        entry = self.config_entry
        primary = entry.data[CONF_CLIMATE]
        thermostats = _thermostats(self.hass)
        current = {k: entry.options.get(k) for k in _SECTIONS[section]}
        if section != "thermostats":
            key = CONF_TEMPERATURES if section == "temperature" else CONF_WINDOWS
            bindings = entry.options.get(CONF_INPUT_BINDINGS, {})
            current[CONF_INPUT_BINDINGS] = {
                name: bindings.get(name) for name in entry.options.get(key, [])
            }
            hidden = tuple(
                name
                for name in entry.options.get(key, [])
                if not trusted_input(self.hass, bindings, name)
            )
        errors = {}
        if user_input is not None:
            if current != self._original:
                return self.async_abort(reason="settings_changed")
            if section != "thermostats":
                if hidden != self._hidden:
                    return self.async_abort(reason="settings_changed")
                omitted = tuple(name for name in hidden if name not in user_input[key])
                if confirmed and omitted != confirmed:
                    return self.async_abort(reason="settings_changed")
                errors = _validate(self.hass, user_input, self._input_ids)
                if omitted and not errors and not confirmed:
                    self._pending = user_input
                    self._input_section = section
                    self._omitted = omitted
                    return await self.async_step_confirm_inputs()
            else:
                selected = [primary, *user_input[CONF_EXTRA_THERMOSTATS]]
                lost = _lost_extras(self.hass, entry, selected)
                if confirmed and lost != confirmed:
                    return self.async_abort(reason="settings_changed")
                # The loaded room releases each dropped member on reload and
                # leaves a persistent Repair with the saved heating settings.
                removed = {
                    item[CONF_CLIMATE]
                    for item in entry.options.get(CONF_EXTRA_THERMOSTATS, [])
                    if item[CONF_CLIMATE] not in selected
                }
                if removed and (
                    entry.state is not config_entries.ConfigEntryState.LOADED
                    or not removed.issubset(entry.runtime_data.controllers)
                ):
                    return self.async_abort(reason="room_not_loaded")
                devices, error = _resolve(self.hass, thermostats, selected, entry, lost)
                if error:
                    errors[CONF_EXTRA_THERMOSTATS] = error
                elif any(
                    self._offered.get(device[CONF_CLIMATE]) != device[CONF_UNIQUE_ID]
                    for device in devices[1:]
                ):
                    # A new selection also needs to match the valve the user saw.
                    return self.async_abort(reason="settings_changed")
                elif lost and not confirmed:
                    self._pending = user_input
                    self._lost = lost
                    return await self.async_step_confirm_removal()
                else:
                    user_input[CONF_EXTRA_THERMOSTATS] = devices[1:]
            if not errors:
                options = {
                    CONF_FALLBACK_DELAY: DEFAULT_FALLBACK_DELAY,
                    **entry.options,
                    **user_input,
                }
                bind_inputs(self.hass, options, user_input)
                if section == "thermostats" and CONF_PROTECTION in options:
                    uids = {entry.unique_id} | {
                        item[CONF_UNIQUE_ID] for item in options[CONF_EXTRA_THERMOSTATS]
                    }
                    saved = options[CONF_PROTECTION]
                    options[CONF_PROTECTION] = {
                        **saved,
                        "members": {
                            uid: rule
                            for uid, rule in saved.get("members", {}).items()
                            if uid in uids
                        },
                    }
                return self.async_create_entry(data=options)
        else:
            self._original = current
            user_input = dict(entry.options)
            if section != "thermostats":
                self._hidden = hidden
                # A different owner of the previous name needs an explicit choice.
                user_input[key] = [
                    name for name in user_input.get(key, []) if name not in hidden
                ]
            if section == "thermostats":
                self._offered = {
                    name: valve.unique_id for name, valve in thermostats.items()
                }
                user_input[CONF_EXTRA_THERMOSTATS] = [
                    item[CONF_CLIMATE]
                    for item in entry.options.get(CONF_EXTRA_THERMOSTATS, [])
                ]
        if section != "thermostats":
            # A validation warning shows a fresh picker. A subsequent choice
            # must match the identities on that screen, not the original one.
            self._input_ids = _input_ids(
                self.hass, "sensor" if section == "temperature" else "binary_sensor"
            )
        placeholders = None
        if section == "thermostats":
            placeholders = {"primary": primary}
        elif section == "temperature":
            # Show the saved order separately from the editable HA drag handles.
            # Use entity IDs so sensors sharing the same display name stay distinct.
            placeholders = {
                "sensor_order": "\n".join(
                    f"{index}. `{source}`"
                    for index, source in enumerate(entry.options[CONF_TEMPERATURES], 1)
                )
            }
        return self.async_show_form(
            step_id=section,
            description_placeholders=placeholders,
            data_schema=self.add_suggested_values_to_schema(
                _settings_schema(self.hass, thermostats, section, primary),
                user_input,
            ),
            errors=errors,
            last_step=True,
        )
