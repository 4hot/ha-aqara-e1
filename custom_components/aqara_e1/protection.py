"""Room recovery settings. Never take device identifiers from an unverified draft."""

from collections.abc import Mapping

CONF_PROTECTION = "protection"
_ROOM = {
    "enabled": True,
    "calibration_alerts": True,
    "delay": 30,
    "retries": 3,
    "retry_delay": 10,
    "notify_error": True,
    "notify_success": False,
}
_LIMITS = {"delay": (15, 120), "retries": (1, 5), "retry_delay": (5, 60)}
_TOGGLE = ("remember", "on", "off", "ignore")
_CHOICES = {
    "child_lock": _TOGGLE,
    "window_detection": ("auto", *_TOGGLE),
    "valve_detection": _TOGGLE,
    "sensor": ("auto", "internal", "external", "ignore"),
    "schedule": ("auto", "off", "remember", "ignore"),
    "calibration": ("prompt", "notify", "indicator"),
}
_DEFAULTS = {name: choices[0] for name, choices in _CHOICES.items()}


def validate_protection(raw: object, allowed_ids: set[str]) -> dict:
    """Validate the entire policy before any part of the room is applied."""
    if not isinstance(raw, Mapping) or raw.keys() - _ROOM.keys() - {"members"}:
        raise ValueError("Invalid protection options")
    result = {**_ROOM, **raw}
    for key in _ROOM:
        value = result[key]
        if key in _LIMITS:
            low, high = _LIMITS[key]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(key)
        elif type(value) is not bool:
            raise ValueError(key)
    members = raw.get("members", {})
    if not isinstance(members, Mapping) or members.keys() - allowed_ids:
        raise ValueError("Unexpected thermostat")
    policies = {}
    for uid in sorted(allowed_ids):
        policy = members.get(uid, {})
        if not isinstance(policy, Mapping) or any(
            name not in _CHOICES or value not in _CHOICES[name]
            for name, value in policy.items()
        ):
            raise ValueError("Invalid thermostat policy")
        policies[uid] = {**_DEFAULTS, **policy}
    return {**result, "members": policies}


def protection_options(options: Mapping) -> dict:
    """Support entries configured before per-valve protection was introduced."""
    raw = options.get(CONF_PROTECTION, {})
    return validate_protection(raw, set(raw.get("members", {})))


def member_policy(options: Mapping, unique_id: str | None) -> dict:
    """Return a separate copy even when two E1s use the same defaults."""
    members = options.get(CONF_PROTECTION, {}).get("members", {})
    return {**_DEFAULTS, **members.get(unique_id, {})}
