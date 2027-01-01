"""Mirror reported E1 setpoints, operating modes and presets within one room."""

import logging
from collections import deque
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TypeGuard

from homeassistant.const import EVENT_CALL_SERVICE, UnitOfTemperature
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .away import MINIMUM_GAP, AwayTransition
from .const import (
    CONF_INPUT_BINDINGS,
    CONF_SYNC_MODE,
    CONF_SYNC_TEMPERATURE,
    CONF_WINDOWS,
    DOMAIN,
)
from .guard import GuardPause, ValveGuard
from .schedule import (
    RESUME_DELAY,
    ValveSchedule,
    current_interval,
    manual_target,
    native_state,
)
from .setpoints import (
    confirms_target,
    convert_target,
    reported_target,
    restored_target,
    same_target,
    target_unit,
    within_limits,
)

_LOGGER = logging.getLogger(__name__)

# A physical dial change and an MQTT confirmation arrive through the same
# climate entity. Keep a short history per property for out-of-order reports.
_ACK_TIMEOUT = timedelta(seconds=30)
_SERVICES = {
    "hvac_mode": "set_hvac_mode",
    "preset_mode": "set_preset_mode",
    "temperature": "set_temperature",
}
type Value = str | float


@dataclass
class _Reply:
    """Entering Away retires earlier targets but does not restart their timers."""

    deadline: datetime
    before_away: bool = False
    override_from: str | None = None


type _Replies = dict[Value, deque[_Reply]]


def _active(replies: _Replies) -> bool:
    """Only post-Away commands can still affect a pending restore."""
    return any(not queue[-1].before_away for queue in replies.values())


def _reply_key(replies: _Replies, value: Value | None) -> Value | None:
    """Queue temperatures in °C, but recognize HA's displayed replies in either scale."""
    if value in replies:
        return value
    if not isinstance(value, (int, float)):
        return None
    # Two distinct E1 steps may share a whole-degree reading. Consume
    # only one confirmation, keeping the other request's original timeout.
    return min(
        (
            request
            for request in replies
            if isinstance(request, (int, float)) and confirms_target(value, request)
        ),
        key=lambda request: replies[request][0].deadline,
        default=None,
    )


def _unchanged(key: str, left: Value | None, right: Value | None) -> bool:
    """A unit change alone is neither a dial edit nor a fresh confirmation."""
    return same_target(left, right) if key == "temperature" else left == right


def _consume(replies: _Replies, value: Value) -> bool:
    """Match one report to the oldest unexpired command for this value."""
    if (request := _reply_key(replies, value)) is None:
        return False
    deadlines = replies[request]
    deadlines.popleft()
    if not deadlines:
        del replies[request]
    return True


def _available(state: State | None) -> TypeGuard[State]:
    return bool(
        state
        and state.state in ("heat", "off")
        and not state.attributes.get("restored")
    )


def _value(state: State, key: str) -> Value | None:
    if key == "hvac_mode":
        return state.state
    value = state.attributes.get(key)
    if key == "preset_mode":
        return value if value in ("manual", "auto", "away") else None
    return reported_target(state.attributes)


def _ready(state: State | None) -> TypeGuard[State]:
    """MQTT discovery can leave a live climate with the placeholder preset 'none'."""
    return _available(state) and _value(state, "preset_mode") is not None


def _setpoint(state: State | None) -> float | None:
    """A trustworthy manual setpoint, including a powered-off E1."""
    if not _available(state) or _value(state, "preset_mode") != "manual":
        return None
    return reported_target(state.attributes)


@dataclass(frozen=True)
class _UserTarget:
    """Evidence for a direct HA edit, never a command to send on its own."""

    context_id: str
    target: float
    until: datetime


@callback
def _temperature_call(data: Mapping) -> bool:
    return data["domain"] == "climate" and data["service"] == "set_temperature"


@dataclass(frozen=True)
class _Confirmation:
    """A match for an already issued command, never an instruction to resend."""

    field: str
    value: Value
    reply: _Reply
    previous: Value | None


@dataclass(frozen=True)
class _Pause:
    """Protection for one known E1, without queued edits."""

    manual: float | None
    repair_pending: bool
    diagnostic: GuardPause | None
    minimum_until: datetime | None
    resume_at: datetime | None
    offline: bool
    confirmations: tuple[_Confirmation, ...]


type _Identity = tuple[str, str, str]


@dataclass(frozen=True)
class _RoomPause:
    """Keep window evidence separate from individual valve identities."""

    awaiting_close: frozenset[tuple[str, ...]]
    valves: dict[_Identity, _Pause]


_PAUSES = HassKey[dict[str, _RoomPause]](f"{DOMAIN}.sync_pauses")


def forget_pauses(hass: HomeAssistant, entry_id: str) -> None:
    hass.data.get(_PAUSES, {}).pop(entry_id, None)


class RoomSync:
    """Queue only changed fields. Each valve drains its own queue under its lock."""

    def __init__(
        self,
        hass: HomeAssistant,
        options: Mapping,
        members: Mapping[str, ValveSchedule],
        paused: Callable[[], bool],
        trusted: Callable[[str], bool],
    ) -> None:
        self.hass = hass
        self._members = members
        self._paused = paused
        self._trusted = trusted
        self._keys = []
        if options.get(CONF_SYNC_MODE):
            self._keys.extend(("hvac_mode", "preset_mode"))
        if options.get(CONF_SYNC_TEMPERATURE):
            self._keys.append("temperature")
        # Keep the origin until the target lock is acquired. A late alarm can
        # cancel this valve's edits without losing another healthy peer's edit.
        self._pending: dict[str, dict[str, tuple[str, Value]]] = {
            member: {} for member in members
        }
        self._expected: dict[tuple[str, str], _Replies] = {}
        self._user_targets: dict[str, _UserTarget] = {}
        # A whole-degree display may not change when moving back from a
        # half step. Keep this hint only for deduplicating peer commands.
        self._rounded_steps: dict[str, float] = {}
        self._before_offline: dict[str, dict[str, Value | None]] = {}
        self._away = {member: AwayTransition() for member in members}
        self._resume_at: dict[str, datetime | None] = {}
        self._guards = {name: ValveGuard(hass, name) for name in members}
        # Only a detected incident arms a repair. Remember the pre-reset
        # baseline once, before a second warning can replace it with frost.
        self._repairs: dict[str, float | None] = {}
        self._last_manual: dict[str, float | None] = {}

        # Capture identity before HA can rename any of the controls.
        registry = er.async_get(hass)
        bindings = options.get(CONF_INPUT_BINDINGS, {})
        self._contacts = frozenset(
            tuple(bindings.get(name, (name,))) for name in options[CONF_WINDOWS]
        )
        self._identities = {
            name: (item.id, item.unique_id, item.device_id)
            for name in members
            if (item := registry.async_get(name)) and item.device_id and trusted(name)
        }
        self._minimum_until: dict[str, datetime] = {}

    def _confirmations(
        self, name: str, identity: _Identity
    ) -> tuple[_Confirmation, ...]:
        """Resolve the same registry entry even if HA already renamed its climate."""
        registry = er.async_get(self.hass)
        item_id, uid, device_id = identity
        current = registry.async_get_entity_id("climate", "mqtt", uid)
        if not current or not (item := registry.async_get(current)):
            return ()
        state = self.hass.states.get(current)
        if item.id != item_id or item.device_id != device_id:
            return ()
        previous = self._before_offline.get(name, {})
        return tuple(
            _Confirmation(
                key,
                value,
                reply,
                _value(state, key) if _available(state) else previous.get(key),
            )
            for key in self._keys
            if _available(state) or key in previous
            for value, queue in self._outstanding(name, key).items()
            for reply in queue
        )

    def save_pauses(self, entry_id: str, *, awaiting_close: bool) -> None:
        """Transfer only active protection and unexpired confirmation filters."""
        now = dt_util.utcnow()
        pauses = {}
        for name, identity in self._identities.items():
            diagnostic = self._guards[name].snapshot()
            until = self._minimum_until.get(name)
            resume = self._resume_at.get(name)
            offline = name in self._resume_at and resume is None
            confirmations = self._confirmations(name, identity)
            if (
                diagnostic
                or name in self._repairs
                or (until and until > now)
                or (resume and resume > now)
                or offline
                or confirmations
            ):
                pauses[identity] = _Pause(
                    self._repairs.get(name, self._last_manual.get(name)),
                    name in self._repairs,
                    diagnostic,
                    until,
                    resume,
                    offline,
                    confirmations,
                )
        if pauses or awaiting_close:
            self.hass.data.setdefault(_PAUSES, {})[entry_id] = _RoomPause(
                self._contacts if awaiting_close else frozenset(), pauses
            )

    def awaiting_close(self, entry_id: str) -> bool:
        """Only the same contacts can inherit an unconfirmed opening."""
        pause = self.hass.data.get(_PAUSES, {}).get(entry_id)
        return bool(pause and self._contacts and pause.awaiting_close == self._contacts)

    def _discard_edits(self, name: str, *, keep_confirmations: bool = False) -> None:
        """Cancel both directions, including edits queued behind a peer lock."""
        self._user_targets.pop(name, None)
        self._pending[name].clear()
        self._rounded_steps.pop(name, None)
        for pending in self._pending.values():
            for key, (origin, _) in list(pending.items()):
                if origin == name:
                    del pending[key]
        self._away[name].reset()
        if not keep_confirmations:
            self._before_offline.pop(name, None)
            for key in _SERVICES:
                self._expected.pop((name, key), None)

    def start(
        self, changed: Callable[[str], None], entry_id: str
    ) -> Iterator[Callable[[], None]]:
        """Track live diagnostics and include their deadlines in the room timer."""

        def isolate(name: str) -> None:
            # The live HA state may already contain the reset minimum when
            # diagnostics and climate reports arrive in the same event loop.
            self._repairs.setdefault(name, self._last_manual.get(name))
            self._discard_edits(name)
            self._minimum_until.pop(name, None)
            self._members[name].preserve_manual()
            changed(name)

        # A schedule can be enabled live, including in a single-valve room.
        yield self.hass.bus.async_listen(
            EVENT_CALL_SERVICE, self._requested, event_filter=_temperature_call
        )

        room = self.hass.data.get(_PAUSES, {}).pop(entry_id, None)
        now = dt_util.utcnow()
        for name, guard in self._guards.items():
            state = self.hass.states.get(name)
            self._last_manual[name] = _setpoint(state)
            pause = room.valves.get(self._identities.get(name)) if room else None
            diagnostic = None
            if pause:
                # Keep the original deadline, even across repeated reloads.
                # A changed value already present at setup can be an answer
                # received during the gap. Do not mask a later user edit.
                for ack in pause.confirmations:
                    if ack.reply.deadline <= now or ack.field not in self._keys:
                        continue
                    replies = self._expected.setdefault((name, ack.field), {})
                    replies.setdefault(ack.value, deque()).append(ack.reply)
                    self._before_offline.setdefault(name, {})[ack.field] = ack.previous
                # One observed change can confirm just one of several identical
                # commands, whether it arrives here or on a later reconnect.
                self._acknowledge_paused(name, None, state)
                # Only a previously live E1 can be returning from an outage.
                # A room reload must neither restart the grace period nor
                # apply one to a newly discovered thermostat's first edit.
                if pause.offline:
                    self._resume_at[name] = (
                        state.last_changed + RESUME_DELAY if _available(state) else None
                    )
                elif pause.resume_at and pause.resume_at > now:
                    self._resume_at[name] = pause.resume_at
                diagnostic = pause.diagnostic
                if pause.repair_pending:
                    # The diagnostic timer can expire before a window closes.
                    # Re-evaluate the live valve, schedule and peers on release.
                    self._repairs[name] = self._last_manual[name] = pause.manual
                if diagnostic and (
                    diagnostic.faults or (diagnostic.until and diagnostic.until > now)
                ):
                    self._last_manual[name] = pause.manual
                elif (
                    pause.minimum_until
                    and pause.minimum_until > now
                    and (
                        not _available(state)
                        or same_target(
                            _value(state, "temperature"),
                            state.attributes.get("min_temp"),
                        )
                    )
                ):
                    # Retain evidence for a late OFF. Never replay a previous
                    # dial edit to newly added members after reconfiguration.
                    self._minimum_until[name] = pause.minimum_until
                    self._last_manual[name] = pause.manual
            yield guard.start(isolate, diagnostic)

    @callback
    def _requested(self, event: Event) -> None:
        """Disambiguate a direct user choice that matches an outstanding echo."""
        data = event.data["service_data"]
        name = data.get("entity_id")
        if isinstance(name, list) and len(name) == 1:
            name = name[0]
        if not isinstance(name, str) or name not in self._members:
            return
        self._user_targets.pop(name, None)
        if not event.context.user_id or self.isolated(name):
            return
        try:
            target = float(data["temperature"])
        except (KeyError, ValueError, TypeError, OverflowError):
            return
        if not (5 <= target <= 30 or 41 <= target <= 86):
            return
        schedule = self._members[name]
        if not (
            schedule.active
            or schedule.expects(target)
            or (not self._paused() and self._outstanding(name, "temperature"))
        ):
            return
        # Core can reuse the service context for unrelated MQTT reports
        # over the next five seconds. Require the actual matching state too.
        self._user_targets[name] = _UserTarget(
            event.context.id, target, dt_util.utcnow() + timedelta(seconds=5)
        )

    def _confirmed_edit(self, source: str, new: State, value: Value) -> bool:
        """A new user choice may intentionally repeat an older mirrored value."""
        edit = self._user_targets.get(source)
        if not edit:
            return False
        if dt_util.utcnow() > edit.until:
            self._user_targets.pop(source)
            return False
        if (
            new.context.id != edit.context_id
            or not new.context.user_id
            or not confirms_target(value, edit.target)
        ):
            return False
        del self._user_targets[source]
        return True

    def guard(self, member: str) -> ValveGuard:
        """Share the same validated diagnostics with settings recovery."""
        return self._guards[member]

    def can_capture(self, state: State) -> bool:
        """A cleared alarm is not proof that the reset setpoint has recovered."""
        name = state.entity_id
        value = _value(state, "temperature")
        return (
            name not in self._repairs
            or _value(state, "preset_mode") == "away"
            or not same_target(value, state.attributes.get("min_temp"))
            or same_target(self._repairs[name], value)
        )

    def isolated(self, member: str) -> bool:
        return self._guards[member].blocked()

    def schedule_paused(self, member: str) -> bool:
        return self._guards[member].active

    def pause_for_contact(self) -> None:
        """Stop mirroring immediately without losing an unfinished Away return."""
        self._user_targets.clear()
        self._rounded_steps.clear()
        for changes in self._pending.values():
            changes.clear()
        for transition in self._away.values():
            if transition.dial_from:
                # This might be the first part of a split Away report. Keep
                # its baseline, but never send a held dial edit after a pause.
                transition.local_dial = True

    def reset(self, *, keep_confirmations: bool = False) -> None:
        """Discard commands, retaining the deadline for a delayed reset report."""
        self._user_targets.clear()
        self._rounded_steps.clear()
        for changes in self._pending.values():
            changes.clear()
        if not keep_confirmations:
            self._expected.clear()
            self._before_offline.clear()
        for transition in self._away.values():
            transition.reset()

    def broker_reconnected(self) -> None:
        """Ignore replays even if HA kept cached climate states during the outage."""
        ready = dt_util.utcnow() + RESUME_DELAY
        self._resume_at = {
            name: ready if _available(self.hass.states.get(name)) else None
            for name in self._members
        }

    def _outstanding(self, member: str, key: str) -> _Replies:
        now = dt_util.utcnow()
        outstanding = self._expected.setdefault((member, key), {})
        for value, queue in list(outstanding.items()):
            while queue and queue[0].deadline <= now:
                queue.popleft()
            if not queue:
                del outstanding[value]
        return outstanding

    def _acknowledge_paused(
        self, source: str, old: State | None, new: State | None
    ) -> None:
        """Consume replies even while mirroring is paused, once per changed field."""
        if not _available(new):
            if _available(old):
                self._before_offline[source] = {
                    key: _value(old, key)
                    for key in self._keys
                    if self._outstanding(source, key)
                }
            return
        # A reply received offline can first become visible on reconnect.
        previous = self._before_offline.pop(source, {})
        for key in self._keys:
            value = _value(new, key)
            before = _value(old, key) if _available(old) else previous.get(key)
            # A cached Heat accompanying a sensor update is not the answer
            # to the second of two still outstanding Off and Heat commands.
            if value is not None and not _unchanged(key, value, before):
                _consume(self._outstanding(source, key), value)

    @property
    def deadlines(self) -> Iterator[datetime | None]:
        yield from (a.deadline for a in self._away.values())
        yield from (guard.until for guard in self._guards.values())
        yield from self._minimum_until.values()
        yield from (self._resume_at.get(name) for name in self._repairs)
        for replies in self._expected.values():
            for queue in replies.values():
                if queue[-1].override_from is not None:
                    yield queue[-1].deadline

    def awaiting_override(self, member: str) -> bool:
        """Defer schedule corrections while a newer manual mirror is in flight."""
        schedule = self._members[member]
        if not schedule.active:
            return False
        for value, queue in self._outstanding(member, "temperature").items():
            reply = queue[-1]
            origin = reply.override_from
            if (
                origin in self._members
                and not reply.before_away
                and self._trusted(origin)
                and not self.isolated(origin)
                and schedule.shares_override(self._members[origin], value)
            ):
                return True
        return False

    def waiting(self, source: str) -> bool:
        return self._away[source].deadline is not None or source in self._minimum_until

    def _paused_minimum(
        self, source: str, old: State | None, new: State | None
    ) -> None:
        """Remember a possible split reset without queuing a dial command."""
        if not _available(new):
            return
        value = _value(new, "temperature")
        if (
            new.state != "heat"
            or _value(new, "preset_mode") == "away"
            or value is None
            or not same_target(value, new.attributes.get("min_temp"))
        ):
            self._minimum_until.pop(source, None)
            return
        previous = (
            _value(old, "temperature")
            if _available(old)
            else self._last_manual.get(source)
        )
        if (
            isinstance(previous, (int, float))
            and convert_target(previous, UnitOfTemperature.CELSIUS)
            > convert_target(value, UnitOfTemperature.CELSIUS)
            and (not _available(old) or _value(old, "preset_mode") != "away")
            and _reply_key(self._outstanding(source, "temperature"), value) is None
            and "away" not in self._outstanding(source, "preset_mode")
            and not self._members[source].expects(value)
        ):
            self._minimum_until.setdefault(source, dt_util.utcnow() + MINIMUM_GAP)

    def observe(
        self,
        source: str,
        old: State | None,
        new: State | None,
        *,
        ventilating: bool,
        opening_delay: bool,
    ) -> set[str]:
        """Resolve ambiguous Away temperatures before either schedule or sync sees an edit."""
        schedule = self._members[source]
        transition = self._away[source]
        if source in self._rounded_steps and (
            not _available(new)
            or not _available(old)
            or old.state != new.state
            or _value(old, "preset_mode") != _value(new, "preset_mode")
            or (
                _value(old, "temperature") != _value(new, "temperature")
                and _value(new, "temperature") != round(self._rounded_steps[source])
            )
        ):
            self._rounded_steps.pop(source)
        # Only a previously live thermostat can have a stale state to replay.
        # Unknown startup states must not suppress the first real dial edit.
        if _available(old) and not _available(new):
            self._resume_at[source] = None
        elif source in self._resume_at and _available(new) and not _available(old):
            self._resume_at[source] = dt_util.utcnow() + RESUME_DELAY
        if self.isolated(source):
            schedule.preserve_manual()
            return set()
        if (
            _available(old)
            and _available(new)
            and _value(new, "preset_mode") == "away"
            and _value(old, "preset_mode") != "away"
        ):
            # A delayed pre-Away reply may still arrive after the return.
            # It must not block a restore or mask a reset to the minimum.
            targets = self._outstanding(source, "temperature")
            if (
                minimum_key := _reply_key(targets, new.attributes.get("min_temp"))
            ) is not None:
                targets.pop(minimum_key)
            for queue in targets.values():
                for reply in queue:
                    reply.before_away = True
            self._pending[source].pop("temperature", None)
        # Consume evidence once for both the schedule and the peer filter.
        # Neither an attribute-only update nor a different target consumes it.
        explicit = (
            source in self._user_targets
            and _available(old)
            and _available(new)
            and (reported := _value(new, "temperature")) is not None
            and not same_target(reported, _value(old, "temperature"))
            and self._confirmed_edit(source, new, reported)
        )
        if self._paused():
            local_edit = False
            # A brief opening may end before any ventilation command. Only
            # an actual intervention owns temporary Off and Away reports.
            if ventilating:
                self._minimum_until.pop(source, None)
                self.reset()
            else:
                self._paused_minimum(source, old, new)
                if _ready(old) and _ready(new):
                    expected = (
                        _reply_key(
                            self._outstanding(source, "temperature"),
                            _value(new, "temperature"),
                        )
                        is not None
                    )
                    # A fresh manual target above the minimum supersedes a
                    # pending reset. Repeated reports and attribute updates
                    # must not turn a cached frost value into a user choice.
                    if (
                        (manual := _setpoint(new)) is not None
                        and not same_target(manual, new.attributes["min_temp"])
                        and not same_target(manual, _value(old, "temperature"))
                    ):
                        # Keep a local edit during the opening delay. The room
                        # must still suppress mirroring and delayed peer replies.
                        resume = self._resume_at.get(source)
                        local_edit = (
                            opening_delay
                            and not expected
                            and source not in self._repairs
                            and not self.waiting(source)
                            and (resume is None or dt_util.utcnow() >= resume)
                        )
                        self._repairs.pop(source, None)
                        self._last_manual[source] = manual
                    # A manual edit or a self-recovery during the opening
                    # delay cancels the return just as it would when closed.
                    transition.observe(
                        self.hass,
                        old,
                        new,
                        expected=expected,
                    )
                else:
                    transition.reset()
                self._acknowledge_paused(source, old, new)
                self.pause_for_contact()
            schedule.observe(
                old,
                new,
                paused=not local_edit or self.waiting(source),
                explicit=local_edit and explicit,
            )
            return set()
        if not _ready(old) or not _ready(new):
            # Partial reports and the first complete sample are not edits.
            # Keep matching real replies, but never use a placeholder's target
            # as an Away baseline or replay a change queued before discovery.
            if source not in self._resume_at and not _available(old) and _ready(new):
                self._last_manual[source] = _setpoint(new)
            elif source not in self._repairs:
                # An actual reset already has its own recovery deadline.
                self._paused_minimum(source, old, new)
            self._acknowledge_paused(source, old, new)
            # Discard unsent edits, but keep the original minimum deadline
            # and filters for commands already sent before the outage.
            self._discard_edits(source, keep_confirmations=True)
            schedule.observe(old, new, paused=True)
            return set()

        resume = self._resume_at.get(source)
        if resume is not None and dt_util.utcnow() < resume:
            self._paused_minimum(source, old, new)
            # MQTT can expose a cached state before the live report. Keep
            # corrections local, including any delayed frost setpoint.
            if transition.before is not None or "away" in self._outstanding(
                source, "preset_mode"
            ):
                # A live peer can still initiate a split Away handoff.
                transition.observe(self.hass, old, new, expected=False)
            self._acknowledge_paused(source, old, new)
            schedule.observe(old, new, paused=True)
            return set()
        self._resume_at.pop(source, None)

        before = transition.before
        value = _value(new, "temperature")
        minimum = self._minimum_until.get(source)
        if minimum and (
            dt_util.utcnow() >= minimum
            or not same_target(value, new.attributes.get("min_temp"))
            or _value(new, "preset_mode") == "away"
        ):
            self._minimum_until.pop(source)
            minimum = None
        # A reset can precede every diagnostic. Catch a sudden drop to the
        # minimum followed by Off (one or two reports). An ordinary Off at
        # an already established minimum remains a valid room command.
        if (
            old.state == "heat"
            and new.state == "off"
            and _value(old, "preset_mode") != "away"
            and _value(new, "preset_mode") != "away"
            and value is not None
            and same_target(value, new.attributes.get("min_temp"))
            and (
                minimum is not None
                or transition.dial_from is not None
                or not same_target(_value(old, "temperature"), value)
            )
            and "off" not in self._outstanding(source, "hvac_mode")
            and _reply_key(self._outstanding(source, "temperature"), value) is None
            and not schedule.expects(value)
        ):
            self._guards[source].hold()
            return set()
        outstanding = self._outstanding(source, "temperature")
        match = _reply_key(outstanding, value)
        replies = outstanding[match] if match is not None else None
        stale = bool(
            replies
            and replies[0].before_away
            and not same_target(value, _value(old, "temperature"))
        )
        recovered = (
            before is not None
            and same_target(value, before)
            and _value(old, "preset_mode") != "away"
        )
        transition.observe(
            self.hass,
            old,
            new,
            expected=bool(replies) or schedule.expects(value) or recovered,
        )
        # A registry rename may reset every queued edit before unloading.
        # Keep the original deadline independently, never the queued command.
        if (
            transition.dial_from
            and transition.deadline
            and same_target(value, new.attributes.get("min_temp"))
        ):
            self._minimum_until[source] = transition.deadline
        waiting = self.waiting(source) or recovered or stale
        # A confirmed user choice may equal both valves' pending slot. Preserve
        # it on the peer only on its own matching reply. Still consume the
        # mirror ACK below so the choice never bounces back to its origin.
        shared = bool(
            replies
            and not waiting
            and (origin := replies[0].override_from) is not None
            and origin in self._members
            and self._trusted(origin)
            and not self.isolated(origin)
            and (target := manual_target(new)) is not None
            and schedule.expects(target)
            and schedule.shares_override(self._members[origin], target)
        )
        generated = schedule.observe(
            old,
            new,
            paused=waiting,
            explicit=explicit or shared,
            mirrored=bool(replies),
        )
        if (
            not stale
            and not self.waiting(source)
            and (manual := _setpoint(new)) is not None
        ):
            self._last_manual[source] = manual
        return self._mirror(
            source, old, new, waiting or generated, before, explicit=explicit
        )

    def release_dials(self, now: datetime) -> None:
        """No Away report followed. Process only the held temperature, once."""
        for source, transition in self._away.items():
            if source in self._minimum_until and self._minimum_until[source] <= now:
                self._minimum_until.pop(source)
            old = transition.dial_from
            if (
                not old
                or not transition.deadline
                or transition.deadline > now
                or self.isolated(source)
            ):
                continue
            # A mirrored Away command can take longer than the unsolicited
            # split reports. Do not copy its frost target back to the sender.
            if deadlines := self._outstanding(source, "preset_mode").get("away"):
                transition.deadline = deadlines[-1].deadline
                continue
            local = transition.local_dial
            transition.reset()
            new = self.hass.states.get(source)
            if not self._trusted(source) or not _ready(new):
                continue
            # A settled local dial edit can establish a legitimate minimum
            # before a later alarm. It must never be mirrored after a pause.
            if source not in self._repairs:
                self._last_manual[source] = _setpoint(new)
            if not local and not self._paused():
                generated = self._members[source].observe(old, new, paused=False)
                self._mirror(source, old, new, generated, None, dial_only=True)

    def _mirror(
        self,
        source: str,
        old: State,
        new: State,
        skip_temperature: bool,
        before: float | None,
        *,
        dial_only: bool = False,
        explicit: bool = False,
    ) -> set[str]:
        away = new.attributes.get("preset_mode") == "away"

        # A report can acknowledge one command and carry an independent edit.
        # Acknowledging a temperature must never hide an actual mode change.
        mode_ack = False
        changes = {}
        for key in self._keys:
            if dial_only and key != "temperature":
                continue
            value = _value(new, key)
            previous = _value(old, key)
            if value is None or _unchanged(key, value, previous):
                continue
            outstanding = self._outstanding(source, key)
            if not (key == "temperature" and explicit) and _consume(outstanding, value):
                if key != "temperature":
                    mode_ack = True
                continue
            if key == "temperature":
                if away:
                    # The frost-protection target is local to each E1.
                    continue
                # Leaving Away may restore the old target in a separate report
                # before the new command arrives. Only filter that first value
                # while a different setpoint is still awaiting confirmation.
                if skip_temperature or (
                    _active(outstanding) and same_target(value, before)
                ):
                    continue
            if previous is None or (new.state == "off" and key != "hvac_mode"):
                continue

            changes[key] = value

        # A mode confirmation can include a temporary setpoint from the E1.
        if mode_ack:
            changes.pop("temperature", None)
            if self._away[source].dial_from and not same_target(
                _value(new, "temperature"), _value(old, "temperature")
            ):
                # A Heat reply with a sudden 5 °C is not a dial edit.
                # Keep the independent deadline for a delayed reset Off.
                self._away[source].reset()
        if not changes:
            return set()
        if "temperature" in changes:
            # This valve has made a newer choice of its own. Still filter
            # old mirror echoes, but never let them replace that choice
            # while the original sender is waiting to catch up.
            for queue in self._outstanding(source, "temperature").values():
                for reply in queue:
                    reply.override_from = None
        for key in changes:
            self._pending[source].pop(key, None)
        peers = set()
        for target in self._members:
            if (
                target != source
                and self._trusted(target)
                and not self.isolated(target)
                and _ready(self.hass.states.get(target))
            ):
                if "temperature" in changes and self._away[target].dial_from:
                    # Supersede the held dial edit. A request to change the
                    # target cannot prove the valve has left its minimum.
                    # observe() clears the Off guard on a live change or expiry.
                    self._away[target].reset()
                self._pending[target].update(
                    {key: (source, value) for key, value in changes.items()}
                )
                peers.add(target)
        return peers

    def _peer_target(self, target: str, now: datetime) -> tuple[str, float] | None:
        """Use live, settled peers only. Never resolve a tie by registry order."""
        candidate = None
        for peer in self._members:
            if (
                peer == target
                or not self._trusted(peer)
                or self.isolated(peer)
                or self.waiting(peer)
                or self._pending[peer]
                or (self._resume_at.get(peer) or now) > now
                or native_state(self.hass, peer) is not False
            ):
                continue
            state = self.hass.states.get(peer)
            value = _setpoint(state)
            if state is None or value is None:
                continue
            # Compare the native step for every peer. A rounded 72 °F must
            # never bridge two conflicting readings of 22 and 22.5 °C.
            native = convert_target(value, UnitOfTemperature.CELSIUS)
            if same_target(value, state.attributes["min_temp"]) or (
                candidate and native != candidate[1]
            ):
                return None
            candidate = (peer, native)
        return candidate

    def _repair(self, target: str, now: datetime) -> float | None:
        """Recheck under the valve lock. Never restore power or presets."""
        if self.isolated(target) or self._paused() or not self._trusted(target):
            return None
        state = self.hass.states.get(target)
        if not _ready(state) or (self._resume_at.get(target) or now) > now:
            return None
        baseline = self._repairs.pop(target)
        current = _setpoint(state)
        if current is not None and not same_target(
            current, state.attributes["min_temp"]
        ):
            self._last_manual[target] = current
        if (
            current is None
            or not same_target(current, state.attributes["min_temp"])
            or same_target(current, baseline)
            or self.waiting(target)
            or self._pending[target]
            or native_state(self.hass, target) is not False
        ):
            return None
        schedule = self._members[target]
        if state.state == "heat" and (
            schedule.active or current_interval(schedule.plan, now)
        ):
            # A slot can begin during calibration. Never use the reset
            # minimum as its manual baseline or issue a second sync write.
            return baseline
        if "temperature" in self._keys and (peer := self._peer_target(target, now)):
            self._pending[target]["temperature"] = peer
        return None

    def restore(self, source: str, now: datetime) -> float | None:
        """Repair a detected reset or split Away response. Let an HA slot win."""
        if source in self._repairs:
            return self._repair(source, now)
        transition = self._away[source]
        if (
            transition.dial_from
            or not transition.deadline
            or self.isolated(source)
            or self._paused()
        ):
            return None
        target = transition.before
        state = self.hass.states.get(source)
        if (
            target is None
            or not _available(state)
            or state.state != "heat"
            or _value(state, "preset_mode") not in ("manual", "auto")
            or same_target(_value(state, "temperature"), target)
            or native_state(self.hass, source) is True
        ):
            transition.reset()
            return None
        schedule = self._members[source]
        if manual_target(state) is not None and (
            schedule.active or current_interval(schedule.plan, now)
        ):
            transition.reset()
            return target
        if transition.deadline > now:
            return None
        # A publish is not confirmation. Retain the baseline across another
        # Away cycle if the E1 never reports a change, without periodic writes.
        transition.deadline = None
        if transition.early_target is not None:
            # The E1 may ignore a setpoint sent alongside the mode command
            # while still in Away. Retry once after a confirmed mode change.
            self._pending[source].setdefault(
                "temperature", (source, transition.early_target)
            )
        elif not _active(self._outstanding(source, "temperature")):
            self._pending[source].setdefault("temperature", (source, target))
        return None

    async def async_apply(self, target: str) -> None:
        """Issue individual commands, suppress confirmations and skip unchanged peers."""
        pending = self._pending[target]
        for key, service in _SERVICES.items():
            if key not in pending:
                continue
            if self._paused():
                self.pause_for_contact()
                return
            origin, value = pending.pop(key)
            if self.isolated(target):
                return
            if (
                not self._trusted(origin)
                or self.isolated(origin)
                or not _ready(self.hass.states.get(origin))
            ):
                continue
            state = self.hass.states.get(target)
            if not self._trusted(target) or not _ready(state):
                pending.clear()
                return
            outstanding = self._outstanding(target, key)
            current = _value(state, key)
            if (
                key == "temperature"
                and origin != target
                and type(current) is int
                and (step := self._rounded_steps.get(target)) is not None
                and current == round(step)
            ):
                # A confirmed 21.5 can display as 22. Still forward a new
                # precise 22 from the other dial, even after the ACK expired.
                current = step
            if _unchanged(key, current, value) and not _active(outstanding):
                continue
            command = value
            if key == "temperature":
                # E1 reports may be older than a live unit change. Resolve the
                # service argument only now, under this valve's lock.
                command = restored_target(
                    value, self.hass.config.units.temperature_unit
                )
                if not within_limits(state.attributes, command):
                    continue
                value = convert_target(command, UnitOfTemperature.CELSIUS)
                displayed = _value(state, key)
                if (
                    type(displayed) is int
                    and target_unit(displayed) == UnitOfTemperature.CELSIUS
                    and value % 1
                ):
                    self._rounded_steps[target] = value
                else:
                    self._rounded_steps.pop(target, None)
                self._away[target].early_target = (
                    value if _value(state, "preset_mode") == "away" else None
                )
            # Register before dispatch, including another command for the
            # same value. An E1 may answer during the service call itself.
            queue = outstanding.setdefault(value, deque())
            reply = _Reply(dt_util.utcnow() + _ACK_TIMEOUT)
            if (
                key == "temperature"
                and origin != target
                and self._members[target].shares_override(self._members[origin], value)
            ):
                reply.override_from = origin
            queue.append(reply)
            try:
                await self.hass.services.async_call(
                    "climate",
                    service,
                    {key: command},
                    target={"entity_id": target},
                    blocking=True,
                )
            except (HomeAssistantError, TimeoutError) as err:
                if key == "temperature":
                    self._rounded_steps.pop(target, None)
                # Roll back only this attempt, preserving older replies.
                if queue and queue[-1] is reply:
                    queue.pop()
                    if not queue:
                        del outstanding[value]
                _LOGGER.warning("Room sync failed for %s (%s)", key, type(err).__name__)
