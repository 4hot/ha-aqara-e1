"""Resolve HA service targets even when a repeated command changes no state."""

from collections.abc import Mapping

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.const import ENTITY_MATCH_ALL, STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import target


@callback
def switch_command(data: Mapping) -> bool:
    """Generic homeassistant actions also dispatch the concrete switch service."""
    return data["domain"] == "switch" and data["service"] in (
        "turn_on",
        "turn_off",
        "toggle",
    )


async def async_targeted_entities(
    hass: HomeAssistant, event: Event, names: set[str]
) -> set[str]:
    """Restrict the observed command to live candidates selected by Core."""
    if not names:
        return set()

    # EVENT_CALL_SERVICE contains the original data, not the normalized target.
    # Climate calls include the requested temperature alongside the target.
    data = cv.BASE_ENTITY_SCHEMA(
        {
            key: value
            for key, value in event.data["service_data"].items()
            if key in cv.ENTITY_SERVICE_FIELDS
        }
    )
    selection = target.TargetSelection(data)
    if data.get("entity_id") == ENTITY_MATCH_ALL:
        required = None
        # Core 2026.10 lacks exclude. On newer Core explicit targets below
        # already take exclusions into account, but "all" needs this step.
        if "exclude" in data:
            names = names - target.async_extract_excluded_entity_ids(hass, selection)
    else:
        selected = target.async_extract_referenced_entity_ids(hass, selection)
        required = selected.referenced | selected.indirectly_referenced
        names = names & required

    # Core fires the event before it checks access. Explicit targets are
    # authorized together, while "all" filters each candidate independently.
    if names and (user_id := event.context.user_id):
        user = await hass.auth.async_get_user(user_id)
        if user is None:
            return set()
        if not user.is_admin:
            allowed = user.permissions.check_entity
            if required is None:
                names = {name for name in names if allowed(name, POLICY_CONTROL)}
            elif not all(allowed(name, POLICY_CONTROL) for name in required):
                return set()

    return {
        name
        for name in names
        if (state := hass.states.get(name))
        and state.state != STATE_UNAVAILABLE
        and not state.attributes.get("restored")
    }


async_targeted_switches = async_targeted_entities
