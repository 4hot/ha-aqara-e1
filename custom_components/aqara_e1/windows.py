"""One ventilation cycle per E1, shared by all of its window contacts."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ACTION,
    CONF_CLOSE_DELAY,
    CONF_INPUT_BINDINGS,
    CONF_OPEN_DELAY,
    CONF_WINDOWS,
    DOMAIN,
)
from .discovery import trusted_input
from .restore_choice import RestoreChoice
from .setpoints import (
    confirms_target,
    matches_target,
    reported_target,
    restored_target,
    within_limits,
)


def _reports_open(state: State | None) -> bool:
    return bool(state and state.state == "on" and not state.attributes.get("restored"))


def confirmed_closed(state: State | None) -> bool:
    """An optimistic contact value cannot end a ventilation pause."""
    return bool(
        state
        and state.state == "off"
        and not state.attributes.get("restored")
        and not state.attributes.get("assumed_state")
    )


@dataclass(frozen=True)
class Snapshot:
    """Original thermostat settings and the intervention made in this cycle."""

    mode: str
    preset: str
    temperature: float
    action: str
    deferred: bool = False
    pause_confirmed: bool = False

    def temperature_for(self, hass: HomeAssistant) -> float:
        """Convert only at use time so reloads never double-convert a target."""
        return restored_target(self.temperature, hass.config.units.temperature_unit)

    def matches_pause(self, state: State | None) -> bool:
        """A different intervention or a restored entity never confirms ours."""
        if not state or state.attributes.get("restored"):
            return False
        if self.action == "off":
            return (
                state.state == "off"
                and state.attributes.get("preset_mode") == self.preset
                and matches_target(reported_target(state.attributes), self.temperature)
            )
        return (
            self.action == "away"
            and state.state == "heat"
            and state.attributes.get("preset_mode") == "away"
        )

    @classmethod
    def from_store(cls, hass: HomeAssistant, key: str, data: dict) -> "Snapshot":
        """Old deferred snapshots implied a confirmed pause. Offline ones did not."""
        if "pause_confirmed" not in data:
            if data.get("deferred"):
                data = dict(data, pause_confirmed=True)
            elif ir.async_get(hass).async_get_issue(DOMAIN, f"disable_recovery_{key}"):
                data = dict(data, deferred=True)
        return cls(**data)


@dataclass(frozen=True)
class PendingChoice:
    """An outstanding user request, scoped to this E1 and ventilation cycle."""

    uid: str
    snapshot: Snapshot
    target: float
    retry_at: datetime


def snapshot_store(hass: HomeAssistant, key: str) -> Store:
    """Use one independent, atomic HA store per radiator."""
    return Store(hass, 1, f"{DOMAIN}.{key}", atomic_writes=True)


class Ventilation:
    """Only confirmed closed contacts permit a return to heating."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        climate: str,
        key: str,
        can_write: Callable[[], bool],
    ) -> None:
        self.hass = hass
        self.climate = climate
        self._can_write = can_write
        self.contacts = entry.options[CONF_WINDOWS]
        self._bindings = entry.options.get(CONF_INPUT_BINDINGS, {})
        self._states: dict[str, State | None] = {}
        self.action = entry.options[CONF_ACTION]
        self.open_delay = timedelta(minutes=entry.options[CONF_OPEN_DELAY])
        self.close_delay = timedelta(minutes=entry.options[CONF_CLOSE_DELAY])
        self.key = key
        self.store = snapshot_store(hass, key)
        self._acknowledged: Snapshot | None = None
        self._review = False
        self.saved: Snapshot | None = None
        self.open: bool | None = None
        self.awaiting_close = False
        self.deadline: datetime | None = None
        self._skipped = False
        self._retry_at: datetime | None = None
        self._attempts = 0
        self._unconfirmed = False
        self._choice = RestoreChoice()
        self._cancel_choice: Callable[[], None] | None = None
        entry.async_on_unload(self._stop_choice)

    async def async_load(self) -> None:
        """Recover the snapshot. Count only uninterrupted, observed delays."""
        if data := await self.store.async_load():
            self.saved = Snapshot.from_store(self.hass, self.key, data)
            if "pause_confirmed" not in data and self.saved.deferred:
                await self.store.async_save(asdict(self.saved))

    def observe_pause(self, state: State | None) -> None:
        """Keep even a brief live acknowledgment until the controller takes its lock."""
        if (
            self.saved
            and not self.saved.deferred
            and not self.saved.pause_confirmed
            and self.saved.matches_pause(state)
        ):
            self._acknowledged = self.saved

    async def async_record_pause(self) -> None:
        """Persist receipt for this intervention only, never for a later cycle."""
        if self.saved and self._acknowledged is self.saved:
            confirmed = replace(self.saved, pause_confirmed=True)
            await self.store.async_save(asdict(confirmed))
            self.saved = confirmed
            self._acknowledged = None

    def recovery_blocked(self, state: State | None) -> bool:
        """A report first seen after Disable cannot prove ownership of a pause."""
        if not self.saved or not self.saved.deferred:
            return False
        if self.saved.pause_confirmed and self.saved.matches_pause(state):
            self.clear_review()
            return False
        if not self._review:
            self._review = True
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"window_recovery_{self.key}",
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="window_recovery",
                translation_placeholders={"climate": self.climate},
            )
        return True

    def clear_review(self) -> None:
        if self._review:
            ir.async_delete_issue(self.hass, DOMAIN, f"window_recovery_{self.key}")
            self._review = False

    def start(self, *, awaiting_close: bool) -> None:
        """Observe all contacts after the room finishes loading."""
        # A reload restarts delays. Unknown contacts preserve a known opening
        # until every contact reports a confirmed close.
        self.awaiting_close = awaiting_close
        self._states = {
            s: self.hass.states.get(s)
            if trusted_input(self.hass, self._bindings, s)
            else None
            for s in self.contacts
        }
        self.observe()

    def observe(self, entity_id: str | None = None, state: State | None = None) -> None:
        """Capture a change synchronously, including brief reopenings during I/O."""
        if entity_id is not None:
            self._states[entity_id] = state
        states = self._states.values()
        if any(map(_reports_open, states)):
            opened = True
        elif all(map(confirmed_closed, states)):
            opened = False
        else:
            opened = None

        if opened == self.open:
            return
        self.open = opened
        # A lost contact cancels the delay, but cannot undo an observed
        # opening. Keep automatic returns on hold until all contacts close.
        if opened is not None:
            self.awaiting_close = opened
        self.deadline = None
        # Unknown → closed restarts the contact delay, not the old command.
        # Only an observed opening begins a new ventilation cycle.
        self.reset_attempts(keep_choice=opened is not True)
        self._skipped = False
        if opened and not self.saved:
            self.deadline = dt_util.utcnow() + self.open_delay
        elif opened is False and self.saved:
            # Removing every contact in Options explicitly disables ventilation.
            delay = self.close_delay if self.contacts else timedelta()
            self.deadline = dt_util.utcnow() + delay

    @property
    def phase(self) -> str:
        """Expose why the controller is waiting."""
        if not self.contacts and not self.saved:
            return "disabled"
        if self.open is None:
            return "unknown_contacts"
        if self._unconfirmed or self._review:
            return "unconfirmed"
        if self.open:
            if self._skipped:
                return "unchanged"
            return "paused" if self.saved else "waiting_open"
        if self.saved:
            return "restoring" if self._attempts else "waiting_close"
        return "idle"

    def _capture(
        self, state: State | None, can_capture: Callable[[State], bool]
    ) -> Snapshot | None:
        """Never replace a missing setpoint with a guessed one."""
        if not state or state.attributes.get("restored"):
            return None
        preset = state.attributes.get("preset_mode")
        if state.state == "off" or (self.action == "away" and preset == "away"):
            self._skipped = True
            self.deadline = None
            return None
        temperature = reported_target(state.attributes)
        if (
            state.state != "heat"
            or preset not in ("manual", "auto", "away")
            or temperature is None
            or not can_capture(state)
        ):
            return None
        return Snapshot(state.state, preset, temperature, self.action)

    def _stop_choice(self) -> None:
        if self._cancel_choice:
            self._cancel_choice()
            self._cancel_choice = None

    def pending_choice(self, uid: str | None) -> PendingChoice | None:
        """Pass only data across reload, never a listener or a command to send."""
        if uid and self.saved and self._choice.target is not None and self._retry_at:
            return PendingChoice(uid, self.saved, self._choice.target, self._retry_at)
        return None

    def resume_choice(self, uid: str | None, pending: PendingChoice | None) -> None:
        """Await the same reply after reload, without extending its deadline."""
        if (
            not pending
            or pending.uid != uid
            or pending.snapshot != self.saved
            or self.open is True
        ):
            return
        self._choice = RestoreChoice(pending.target)
        self._cancel_choice = self._choice.watch(self.hass, self.climate)
        self._retry_at = pending.retry_at
        self._attempts = 1
        self._unconfirmed = dt_util.utcnow() >= pending.retry_at

    def reset_attempts(self, *, keep_choice: bool = False) -> None:
        """An outage alone cannot authorize a retry of the previous target."""
        if keep_choice and self.saved and self._choice.target is not None:
            return
        self._stop_choice()
        self._choice = RestoreChoice()
        self._attempts = 0
        self._retry_at = None
        self._unconfirmed = False

    def manually_resumed(self, state: State | None) -> bool:
        """Respect a manual restart after a confirmed intervention or Disable."""
        saved = self.saved
        if saved and self.open is False and self._choice.target is not None:
            # Follow the normal manual-resume path, including a schedule
            # override. The initial HEAT report may still show the old target.
            return self._choice.confirmed(state)
        if (
            not saved
            or not (saved.deferred or saved.pause_confirmed)
            or self._attempts
            or self.open is not False
            or not state
            or state.attributes.get("restored")
        ):
            return False
        if state.state == "off":
            return saved.action == "away" and saved.pause_confirmed
        preset = state.attributes.get("preset_mode")
        target = reported_target(state.attributes)
        return (
            state.state == "heat"
            and (
                preset in ("manual", "auto")
                or (saved.action == "off" and preset == "away")
            )
            and target is not None
        )

    async def async_finish(self) -> None:
        """Clear an acknowledged or manually superseded intervention."""
        self.clear_review()
        self._acknowledged = None
        self.saved = None
        self.deadline = None
        self.reset_attempts()
        await self.store.async_remove()

    def _start_attempt(self, now: datetime) -> bool:
        """Avoid writing an old setpoint forever if the E1 does not confirm."""
        if self._retry_at and now < self._retry_at:
            return False
        backoff = (1, 2, 4, 8)
        if self._attempts >= len(backoff):
            self._unconfirmed = True
            return False
        self._retry_at = now + timedelta(minutes=backoff[self._attempts])
        self._attempts += 1
        return True

    async def _command(self, service: str, **data) -> None:
        # A previous service call or snapshot write may have yielded while
        # MQTT discovery replaced the valve or the room was unloaded.
        if not self._can_write():
            return
        await self.hass.services.async_call(
            "climate", service, data, target={"entity_id": self.climate}, blocking=True
        )

    async def async_update(
        self,
        now: datetime,
        restore_target: float | None,
        can_intervene: Callable[[], bool],
        can_capture: Callable[[State], bool],
    ) -> None:
        """Save before changing anything. Clear only on a matching state report."""
        if self.open is None or self._skipped or self._review:
            return
        if self._choice.target is not None:
            # A command is not an acknowledgment. Keep the snapshot while
            # the E1 answers, without retrying the superseded temperature.
            if self._retry_at and now >= self._retry_at:
                self._unconfirmed = True
            return
        if self.deadline and now < self.deadline:
            return
        state = self.hass.states.get(self.climate)
        if (
            not state
            or state.state not in ("heat", "off")
            or state.attributes.get("restored")
        ):
            self.reset_attempts(keep_choice=True)
            return

        if self.open:
            # A reset may report the frost minimum while the opening delay
            # expires. Leave the delay due until the E1 settles.
            if not can_intervene():
                return
            if not self.saved:
                snapshot = self._capture(state, can_capture)
                if snapshot is None:
                    return
                deadline = self.deadline
                await self.store.async_save(asdict(snapshot))
                # Until the first command, even a matching Off or Away is
                # someone else's decision. Discard a superseded snapshot.
                if (
                    not self.open
                    or deadline != self.deadline
                    or not self._can_write()
                    or not can_intervene()
                    or not any(
                        trusted_input(self.hass, self._bindings, name)
                        and _reports_open(self.hass.states.get(name))
                        for name in self.contacts
                    )
                    or self._capture(self.hass.states.get(self.climate), can_capture)
                    != snapshot
                ):
                    await self.store.async_remove()
                    return
                self.saved = snapshot
                self.deadline = None
            if state.state == "off" or (
                self.saved.action == "away"
                and state.attributes.get("preset_mode") == "away"
            ):
                self.reset_attempts()
                return
            if not self._start_attempt(now):
                return
            if self.saved.action == "away":
                await self._command("set_preset_mode", preset_mode="away")
            else:
                await self._command("set_hvac_mode", hvac_mode="off")
            return

        if not (saved := self.saved):
            return
        deadline = self.deadline
        unit = self.hass.config.units.temperature_unit

        def ready() -> bool:
            # A contact, timer or fault can change between service calls,
            # even before its state listener has run.
            return (
                self.open is False
                and self.deadline == deadline
                and self.hass.config.units.temperature_unit == unit
                and self._can_write()
                and can_intervene()
                and all(
                    trusted_input(self.hass, self._bindings, name)
                    and confirmed_closed(self.hass.states.get(name))
                    for name in self.contacts
                )
            )

        if not ready():
            return
        mode_ok = state.state == saved.mode
        preset_ok = state.attributes.get("preset_mode") == saved.preset
        target = (
            saved.temperature_for(self.hass)
            if restore_target is None
            else restore_target
        )
        if not within_limits(state.attributes, target):
            return
        reported = reported_target(state.attributes)
        # Allow rounding only after an attempt, not when deciding whether
        # to issue a fresh half-degree command.
        target_ok = (confirms_target if self._attempts else matches_target)(
            reported, target
        )
        if mode_ok and preset_ok and target_ok:
            await self.async_finish()
            return
        if not self._start_attempt(now):
            return
        if not self._cancel_choice:
            self._cancel_choice = self._choice.watch(self.hass, self.climate)
        # Z2M uses one converter for mode and preset. Send individual commands.
        # Re-check the deadline between calls in case a contact reopens.
        if saved.deferred or saved.pause_confirmed:
            # From the first restore command onwards a heat report can be our
            # own partial result. Do not treat it as a new decision on retry.
            restoring = replace(saved, deferred=False, pause_confirmed=False)
            await self.store.async_save(asdict(restoring))
            if self._choice.target is not None:
                self.saved = restoring
                return
            if self.hass.states.get(self.climate) is not state or not ready():
                self.reset_attempts()
                await self.store.async_save(asdict(saved))
                return
            self.saved = restoring
        if not mode_ok:
            await self._command("set_hvac_mode", hvac_mode=saved.mode)
        if self._choice.target is not None:
            return
        if not ready():
            self.reset_attempts()
            return
        if not preset_ok or not mode_ok:
            await self._command("set_preset_mode", preset_mode=saved.preset)
        if self._choice.target is not None:
            return
        if ready():
            await self._command("set_temperature", temperature=target)
        else:
            self.reset_attempts()
