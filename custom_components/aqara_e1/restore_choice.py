"""Recognize a newer HA setpoint during a multi-command return from airing."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, State, callback

from .setpoints import confirms_target, reported_target, within_limits
from .switch_targets import async_targeted_entities


@callback
def _set_temperature(data: Mapping) -> bool:
    return data["domain"] == "climate" and data["service"] == "set_temperature"


@dataclass(slots=True)
class RestoreChoice:
    """Veto further writes immediately, but only accept an actual device report."""

    target: float | None = None

    def watch(self, hass: HomeAssistant, climate: str) -> Callable[[], None]:
        async def requested(event: Event) -> None:
            if not event.context.user_id:
                return
            try:
                target = float(event.data["service_data"]["temperature"])
            except (KeyError, ValueError, TypeError, OverflowError):
                return
            if not (5 <= target <= 30 or 41 <= target <= 86):
                return
            # Core fires the service event before checking permissions. Reuse
            # the same HA target and exclusion rules as our switch listeners.
            if not await async_targeted_entities(hass, event, {climate}):
                return
            state = hass.states.get(climate)
            if state and within_limits(state.attributes, target):
                self.target = target

        return hass.bus.async_listen(
            EVENT_CALL_SERVICE, requested, event_filter=_set_temperature
        )

    def confirmed(self, state: State | None) -> bool:
        return bool(
            self.target is not None
            and state
            and state.state == "heat"
            and state.attributes.get("preset_mode") == "manual"
            and not state.attributes.get("restored")
            and not state.attributes.get("assumed_state")
            and confirms_target(reported_target(state.attributes), self.target)
        )
