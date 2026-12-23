"""Weekly room plan and per-valve manual settings, independent of the E1 program."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta

from homeassistant.const import EVENT_CALL_SERVICE, UnitOfTemperature
from homeassistant.core import Context, Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .discovery import mqtt_sibling
from .setpoints import (
    confirms_target,
    convert_target,
    matches_target,
    reported_target,
    restored_target,
    target_unit,
    within_limits,
)
from .switch_targets import async_targeted_switches, switch_command

_LOGGER = logging.getLogger(__name__)
_C = UnitOfTemperature.CELSIUS
_CONFIRM_SECONDS = 12
RESUME_DELAY = timedelta(seconds=5)


def empty_schedule() -> dict:
    """Do not enable heating or install sample intervals on upgrade."""
    return {"enabled": False, "week": [[] for _ in range(7)]}


def validate_schedule(raw: object) -> dict:
    """Validate the entire Monday-first plan before touching devices or storage."""
    if (
        not isinstance(raw, dict)
        or raw.keys() != {"enabled", "week"}
        or not isinstance(raw["enabled"], bool)
        or not isinstance(week := raw["week"], list)
        or len(week) != 7
        or (raw["enabled"] and not any(week))
    ):
        raise ValueError("Invalid weekly schedule")
    for day in week:
        if not isinstance(day, list) or len(day) > 96:
            raise ValueError("Invalid day")
        previous_end = 0
        for row in day:
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError("Invalid interval")
            start, end, target = row
            if (
                type(start) is not int
                or type(end) is not int
                or not previous_end <= start < end <= 1440
                or start % 15
                or end % 15
                or type(target) not in (int, float)
                or not 5 <= target <= 30
                or target % 0.5
            ):
                raise ValueError("Invalid time range or temperature")
            previous_end = end
    return raw


def current_interval(plan: dict, now: datetime) -> tuple[str, float] | None:
    """Evaluate local wall time, including on startup and after a missed boundary."""
    if not plan["enabled"]:
        return None
    local = dt_util.as_local(now)
    minute = local.hour * 60 + local.minute
    for start, end, target in plan["week"][local.weekday()]:
        if start <= minute < end:
            return f"{local.date()}-{start}-{end}-{target:g}", target
    return None


def next_boundary(now: datetime) -> datetime:
    """Next local quarter hour. Re-evaluation from UTC also handles DST changes."""
    local = dt_util.as_local(now)
    return now.replace(second=0, microsecond=0) + timedelta(
        minutes=15 - local.minute % 15
    )


def native_switch(hass: HomeAssistant, climate: str) -> str | None:
    """Resolve the matching Zigbee2MQTT switch without guessing its entity ID."""
    registry = er.async_get(hass)
    return mqtt_sibling(
        registry, registry.async_get(climate), "switch", "switch_schedule"
    )


def native_state(hass: HomeAssistant, climate: str) -> bool | None:
    """None means we cannot confirm who controls this radiator."""
    valve = hass.states.get(climate)
    if (
        not valve
        or valve.state in ("unavailable", "unknown")
        or valve.attributes.get("restored")
    ):
        return None
    entity_id = native_switch(hass, climate)
    state = hass.states.get(entity_id) if entity_id else None
    if (
        not state
        or state.attributes.get("restored")
        or state.attributes.get("assumed_state")
    ):
        return None
    return {"on": True, "off": False}.get(state.state)


async def async_disable_programs(
    hass: HomeAssistant,
    climates: list[str],
    *,
    owns: Callable[[str], bool],
    valid: Callable[[], bool],
    outcomes: dict[str, str] | None = None,
) -> bool:
    """Hand off native schedules only for an explicit, still-current editor save."""
    switches: dict[str, str] = {}
    active: list[str] = []
    for climate in climates:
        switch = native_switch(hass, climate)
        enabled = native_state(hass, climate)
        if not owns(climate) or not switch or enabled is None:
            return False
        switches[climate] = switch
        if enabled:
            active.append(climate)
    if not active:
        return valid()
    if not valid():
        return False

    def current(name: str) -> bool | None:
        # A replacement device can inherit the old entity_id during a save.
        if not owns(name) or native_switch(hass, name) != switches[name]:
            return None
        return native_state(hass, name)

    changed = asyncio.Event()
    edited: set[str] = set()
    manual_off: set[str] = set()
    context = Context()
    restoring = False

    async def requested(event: Event) -> None:
        if event.context.id == context.id:
            return
        selected = await async_targeted_switches(hass, event, set(switches.values()))
        # A repeated OFF may produce no state change. It agrees with the save,
        # but must prevent a later rollback from enabling this program.
        if event.data["service"] == "turn_off":
            manual_off.update(selected)
        else:
            edited.update(selected)
        if selected:
            changed.set()

    @callback
    def observe(event) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if not restoring and (
            not old
            or not new
            or new.context.user_id
            or old.state not in ("on", "off")
            or new.state not in ("on", "off")
            or (old.state == "off" and new.state == "on")
        ):
            # Even off -> on -> off is a later choice, not our original ACK.
            edited.add(event.data["entity_id"])
        changed.set()

    async def command(targets: list[str], enable: bool) -> None:
        """Allow late acknowledgements even if a sibling's service call failed."""
        service_error = None
        try:
            async with asyncio.timeout(_CONFIRM_SECONDS):
                try:
                    await hass.services.async_call(
                        "switch",
                        "turn_on" if enable else "turn_off",
                        target={"entity_id": [switches[name] for name in targets]},
                        blocking=True,
                        context=context,
                    )
                except (HomeAssistantError, TimeoutError) as err:
                    service_error = err
                while not all(
                    current(name) is enable or (enable and switches[name] in manual_off)
                    for name in targets
                ):
                    changed.clear()
                    await changed.wait()
        except TimeoutError:
            if service_error is None:
                raise
        if service_error is not None:
            raise HomeAssistantError("Schedule command failed") from service_error

    async def restore() -> None:
        """Undo only confirmed transitions on the same, still-owned switches."""
        result = outcomes if outcomes is not None else {}
        retry = []
        for name, switch in switches.items():
            state = current(name)
            if state is None:
                result[name] = "unavailable"
            elif switch in edited:
                result[name] = "changed"
            elif name not in active:
                result[name] = "unchanged"
            elif state:
                result[name] = "unconfirmed"
            elif switch in manual_off:
                result[name] = "changed"
            else:
                retry.append(name)
        if not retry:
            return
        try:
            await command(retry, True)
        except (HomeAssistantError, TimeoutError):
            # Inspect each confirmation independently even on a group error.
            pass
        for name in retry:
            if switches[name] in manual_off:
                result[name] = "changed"
            else:
                result[name] = "restored" if current(name) is True else "restore_failed"

    unsub = async_track_state_change_event(hass, list(switches.values()), observe)
    cancel_request = hass.bus.async_listen(
        EVENT_CALL_SERVICE, requested, event_filter=switch_command
    )
    committed = False
    try:
        try:
            await command(active, False)
            committed = (
                not edited
                and valid()
                and all(current(name) is False for name in climates)
            )
            return committed
        except TimeoutError:
            return False
        finally:
            if not committed:
                restoring = True
                await restore()
    finally:
        cancel_request()
        unsub()


def schedule_store(hass: HomeAssistant, key: str) -> Store:
    return Store(hass, 1, f"{DOMAIN}.schedule.{key}", atomic_writes=True)


@dataclass(frozen=True)
class TemporaryTarget:
    """Persist the original setpoint before any temporary change."""

    manual: float
    period: str
    overridden: bool = False

    def manual_for(self, hass: HomeAssistant) -> float:
        """Use the current service unit even after an HA unit system change."""
        return restored_target(self.manual, hass.config.units.temperature_unit)

    def scheduled_value(self, hass: HomeAssistant) -> float:
        """Recover the slot target even if the plan has since changed."""
        celsius = float(self.period.rsplit("-", 1)[-1])
        unit = hass.config.units.temperature_unit
        return convert_target(celsius, unit, _C)


def manual_target(state: State | None) -> float | None:
    """Respect off, away, auto, unavailable or restored states."""
    if (
        not state
        or state.state != "heat"
        or state.attributes.get("restored")
        or state.attributes.get("preset_mode") != "manual"
    ):
        return None
    return reported_target(state.attributes)


@dataclass
class _Expected:
    """The last attempt and, at most, its still-unanswered predecessor."""

    deadline: datetime
    repeated: bool
    plan: dict
    manual: float | None = None


@dataclass(frozen=True)
class PendingSchedule:
    """Live reply filters for a room reload, never persisted or replayed."""

    identity: tuple[str, str, str]
    replies: dict[float, _Expected]
    waiting: float | None


@dataclass(frozen=True)
class _Correction:
    """A late post-interval return superseded a newer manual report."""

    stale: float
    manual: float
    until: datetime


class ValveSchedule:
    """A schedule never changes the operating mode or starts a stopped E1."""

    def __init__(self, hass: HomeAssistant, climate: str, key: str, plan: dict) -> None:
        self.hass = hass
        self.climate = climate
        self.plan = plan
        item = er.async_get(hass).async_get(climate)
        self._identity = (
            (item.id, item.unique_id, item.device_id)
            if item and item.platform == "mqtt" and item.device_id
            else None
        )
        self._store = schedule_store(hass, key)
        self._record: TemporaryTarget | None = None
        self._persisted: TemporaryTarget | None = None
        self._interrupted = False
        self._reload_pending = False
        self.resume_at: datetime | None = None
        self._expected: dict[float, _Expected] = {}
        self._correction: _Correction | None = None
        self._window_return: TemporaryTarget | None = None
        self._last_request: float | None = None
        self._retry: datetime | None = None

    @property
    def active(self) -> bool:
        return self._record is not None

    def phase(self, now: datetime, *, connected: bool, paused: bool) -> str:
        """Report what controls this valve, independently of other room members."""
        if not self.plan["enabled"]:
            return "disabled"
        state = self.hass.states.get(self.climate)
        if (
            not connected
            or not state
            or state.state in ("unknown", "unavailable")
            or state.attributes.get("restored")
            or native_state(self.hass, self.climate) is not False
        ):
            return "unavailable"
        if paused or manual_target(state) is None:
            return "paused"
        if not (slot := current_interval(self.plan, now)):
            return "manual"
        if self._record and self._record.period == slot[0] and self._record.overridden:
            return "overridden"
        return "active"

    async def async_load(self) -> None:
        if data := await self._store.async_load():
            self._record = self._persisted = TemporaryTarget(**data)
            self.interrupted()

    def pending_replies(self, now: datetime) -> PendingSchedule | None:
        """Freeze only unexpired replies from this plan before names may change."""
        if not self._identity:
            return None
        replies = {
            value: replace(reply)
            for value, reply in self._expected.items()
            if now <= reply.deadline and reply.plan == self.plan
        }
        if not replies:
            return None
        return PendingSchedule(
            self._identity,
            replies,
            self._last_request if self._retry else None,
        )

    def resume_replies(self, pending: PendingSchedule | None) -> None:
        """Renames keep the registry binding. Replacements or changed plans do not."""
        if not pending or pending.identity != self._identity:
            return
        now = dt_util.utcnow()
        self._expected = {
            value: reply
            for value, reply in pending.replies.items()
            if now <= reply.deadline and reply.plan == self.plan
        }
        if self._expected:
            self._reload_pending = self._interrupted
        # A reload cannot restart the wait or cause an early second send.
        if pending.waiting is not None and pending.waiting in self._expected:
            self._last_request = pending.waiting
            self._retry = self._expected[pending.waiting].deadline

    def interrupted(self) -> None:
        """Check the next live target before replaying a stored manual value."""
        self._clear_corrections()
        self._interrupted = self.active
        self._reload_pending = False
        self.resume_at = None

    def _finish_gap(self) -> None:
        self._interrupted = False
        self._reload_pending = False
        self.resume_at = None

    def _clear_corrections(self) -> None:
        self._correction = None
        for reply in self._expected.values():
            reply.manual = None

    def preserve_manual(self) -> None:
        """A service reset invalidates the reported target, even on reconnect."""
        self._clear_corrections()
        self._finish_gap()
        self._retry = None

    async def _save(self) -> None:
        current = self._record
        if current == self._persisted:
            return
        if current:
            await self._store.async_save(asdict(current))
        else:
            await self._store.async_remove()
        self._persisted = current

    def manual_celsius(self, fallback: float | None = None) -> float | None:
        """Expose a preview only. The editor cannot write a manual baseline."""
        if self._record:
            return convert_target(self._record.manual, _C)
        if self._correction and dt_util.utcnow() < self._correction.until:
            return convert_target(self._correction.manual, _C)
        value = fallback
        if value is None:
            value = manual_target(self.hass.states.get(self.climate))
        if value is None:
            return None
        return convert_target(value, _C)

    def _pending(self, target: float, deadline: datetime, now: datetime) -> bool:
        # Keep a superseded command as an echo filter only until its first
        # retry deadline. A later manual choice must not become a new ACK.
        if now <= deadline:
            return True
        # A sleeping E1 may answer after the retry became due but before
        # the next reconciliation. Only the same active slot can still own it.
        record = self._record
        return bool(
            self._retry
            and self._last_request == target
            and record
            and not record.overridden
            and (slot := current_interval(self.plan, now))
            and record.period == slot[0]
            and matches_target(target, slot[1])
        )

    def _pending_target(self, value: object, now: datetime) -> float | None:
        for target, reply in self._expected.items():
            if self._pending(target, reply.deadline, now) and confirms_target(
                value, target
            ):
                return target
        return None

    def expects(self, value: object) -> bool:
        """An explicit 5 °C schedule request is not an Away transition."""
        return self._pending_target(value, dt_util.utcnow()) is not None

    def shares_override(self, origin: "ValveSchedule", value: float) -> bool:
        """A mirrored manual choice can match this valve's pending slot target."""
        current = self._record
        choice = origin._record
        # A previous override on this E1 does not disqualify a newer
        # manual choice. The original slot reply may still be outstanding.
        return bool(
            current
            and choice
            and choice.overridden
            and choice.period == current.period
            and (slot := current_interval(self.plan, dt_util.utcnow()))
            and slot[0] == current.period
            and matches_target(value, choice.manual)
            and self.expects(value)
        )

    def accept_override(self, now: datetime, value: float | None) -> None:
        """A newer manual choice supersedes the previous schedule baseline."""
        self._finish_gap()
        slot = current_interval(self.plan, now)
        self._correction = None
        for reply in self._expected.values():
            # No durable schedule record remains between intervals. Keep a
            # later manual choice only on the already-pending return.
            reply.manual = value if not slot and now <= reply.deadline else None
        self._record = (
            TemporaryTarget(value, slot[0], True)
            if slot and value is not None
            else None
        )
        self._retry = None

    def observe(
        self,
        old: State | None,
        new: State | None,
        paused: bool,
        *,
        explicit: bool = False,
    ) -> bool:
        """Filter our own setpoints before sync. Accept a dial edit until the next slot."""
        if (
            not new
            or new.state in ("unavailable", "unknown")
            or new.attributes.get("restored")
        ):
            self.interrupted()
            return False
        value = manual_target(new)
        previous = manual_target(old)
        if paused or value is None or previous is None:
            self._clear_corrections()
        if value is None or value == previous:
            return False
        now = dt_util.utcnow()
        self._expected = {
            v: reply
            for v, reply in self._expected.items()
            if self._pending(v, reply.deadline, now)
        }
        self._correction = None
        # An unrelated MQTT reply can inherit a user context. Only an
        # exact service match from RoomSync can override a pending reply.
        # Cached reports still need the normal reconnect grace period. A
        # fresh HA edit during a room reload can supersede an inherited
        # request immediately, including an explicit choice of that value.
        if self._interrupted and not (
            self._reload_pending and explicit and not paused and previous is not None
        ):
            return True
        if (target := self._pending_target(value, now)) is not None:
            reply = self._expected[target]
            if reply.repeated and not explicit:
                reply.repeated = False
            else:
                del self._expected[target]
            if not explicit:
                if (
                    reply.manual is not None
                    and previous == reply.manual
                    and not self.active
                    and not current_interval(self.plan, now)
                ):
                    self._correction = _Correction(
                        value, reply.manual, now + timedelta(minutes=1)
                    )
                return True
        if (
            previous is not None
            and target_unit(value) != target_unit(previous)
            and (matches_target(value, previous) or matches_target(previous, value))
        ):
            return True
        if previous is None or paused or not (self.active or self._expected):
            return False
        if native_state(self.hass, self.climate) is False and (
            self.active or not current_interval(self.plan, now)
        ):
            self.accept_override(now, value)
        return False

    async def async_target(self, now: datetime, manual: float) -> float:
        """The window controller owns the restore until it confirms the target."""
        target = await self._resolve_target(now, manual)
        self._window_return = (
            self._record if not current_interval(self.plan, now) else None
        )
        return target

    async def _resolve_target(self, now: datetime, manual: float) -> float:
        if native_state(self.hass, self.climate) is not False:
            return restored_target(manual, self.hass.config.units.temperature_unit)
        slot = current_interval(self.plan, now)
        if not slot:
            if self._record:
                return self._record.manual_for(self.hass)
            return restored_target(manual, self.hass.config.units.temperature_unit)
        period, target = slot
        if not self._record:
            self._record = TemporaryTarget(manual, period)
        elif self._record.period != period:
            self._record = replace(self._record, period=period, overridden=False)
        await self._save()
        if self._record and self._record.overridden:
            return self._record.manual_for(self.hass)
        unit = self.hass.config.units.temperature_unit
        return convert_target(target, unit, _C)

    async def _recover_manual(self, now: datetime, current: float) -> bool:
        """Return True while waiting for a live target or after accepting it."""
        # Allow a fresh MQTT report to follow availability, without sleeping
        # under the valve lock. The room wakes at this deadline.
        if self.resume_at is None:
            self.resume_at = now + RESUME_DELAY
        if now < self.resume_at:
            return True
        self._finish_gap()
        record = self._record
        if (
            not record
            or matches_target(current, record.manual_for(self.hass))
            or (
                not record.overridden
                and confirms_target(current, record.scheduled_value(self.hass))
            )
            or self.expects(current)
        ):
            return False
        slot = current_interval(self.plan, now)
        if slot and slot[0] != record.period:
            # A different interval has started. Let async_target capture
            # the recovered manual choice as the new interval's baseline.
            self._record = None
            return False
        self.accept_override(now, current)
        await self._save()
        return True

    def _at_target(
        self,
        now: datetime,
        current: float,
        target: float,
        previous: TemporaryTarget | None,
    ) -> bool:
        """Distinguish a rounded reply from a new command at a slot boundary."""
        if previous is not None and not previous.overridden:
            if previous is self._record and current_interval(self.plan, now):
                # The active target may also have been sent by a window restore.
                return confirms_target(current, target)
            if (
                previous is not self._window_return
                and type(current) is int
                and target_unit(current) == _C
                and (self._last_request != target or self._retry is None)
            ):
                # A 22 → 21.5 → 22 °C cycle can display 22 throughout.
                # Dispatch the exact return step once even without a visible delta.
                old = previous.scheduled_value(self.hass)
                if old != target and confirms_target(current, old):
                    return False
        return matches_target(current, target)

    async def async_update(
        self, now: datetime, blocked, baseline: float | None = None
    ) -> None:
        """Execute at boundaries, on reconnect and on reports. Skip redundant writes."""
        await self._save()
        if blocked() or not (self.plan["enabled"] or self.active):
            return
        native = native_state(self.hass, self.climate)
        if native is not False:
            self._clear_corrections()
            if native and self.active:
                # The user selected the built-in program. Do not replay an old target.
                self._finish_gap()
                self._record = None
                await self._save()
            return
        state = self.hass.states.get(self.climate)
        if state is None:
            return
        current = manual_target(state)
        if current is None:
            if state.state == "off" or state.attributes.get("preset_mode") in (
                "away",
                "auto",
            ):
                self._finish_gap()
            return
        plan = self.plan
        if baseline is not None:
            # RoomSync has already identified this as a split Away response.
            self._finish_gap()
        elif self._interrupted and await self._recover_manual(now, current):
            return
        # A slot can begin while Away. Never save its frost value as manual.
        previous = self._record
        correction = self._correction
        if (
            correction
            and now < correction.until
            and current == correction.stale
            and baseline is None
            and not self.active
            and not current_interval(self.plan, now)
        ):
            target = restored_target(
                correction.manual, self.hass.config.units.temperature_unit
            )
        else:
            self._correction = None
            target = await self._resolve_target(
                now, current if baseline is None else baseline
            )
        record = self._record
        unit = self.hass.config.units.temperature_unit
        matches = self._at_target(now, current, target, previous)
        if not matches:
            # A sibling MQTT update may wake us before the climate listener
            # processes a simultaneous dial edit. Give that edit priority.
            await asyncio.sleep(0)
        if (
            self._record is not record
            or self.hass.config.units.temperature_unit != unit
            or self.plan is not plan
            or blocked()
            or state != self.hass.states.get(self.climate)
            or native_state(self.hass, self.climate) is not False
        ):
            return
        if matches:
            self._retry = None
            if self.active and not current_interval(self.plan, now):
                self._record = None
                await self._save()
            return
        if (
            baseline is None
            and self._last_request == target
            and self._retry
            and now < self._retry
        ):
            return
        if not within_limits(state.attributes, target):
            _LOGGER.warning(
                "Outside the allowed temperature range for %s", self.climate
            )
            return
        # An unanswered request and its retry can both be acknowledged.
        # Consume at most one older echo, never an unbounded retry history.
        repeated = target in self._expected and self._pending(
            target, self._expected[target].deadline, now
        )
        self._last_request = target
        self._retry = now + timedelta(minutes=1)
        self._expected[target] = _Expected(self._retry, repeated, plan)
        await self.hass.services.async_call(
            "climate",
            "set_temperature",
            {"temperature": target},
            target={"entity_id": self.climate},
            blocking=True,
        )
