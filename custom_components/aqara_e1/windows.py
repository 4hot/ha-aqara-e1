"""One ventilation cycle per E1, shared by all of its window contacts."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import isfinite

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ACTION,
    CONF_CLOSE_DELAY,
    CONF_OPEN_DELAY,
    CONF_WINDOWS,
    DOMAIN,
)


@dataclass(frozen=True)
class Snapshot:
    """Original thermostat settings and the intervention made in this cycle."""

    mode: str
    preset: str
    temperature: float
    action: str
    deferred: bool = False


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
        self._states: dict[str, State | None] = {}
        self.action = entry.options[CONF_ACTION]
        self.open_delay = timedelta(minutes=entry.options[CONF_OPEN_DELAY])
        self.close_delay = timedelta(minutes=entry.options[CONF_CLOSE_DELAY])
        self.store = snapshot_store(hass, key)
        self.saved: Snapshot | None = None
        self.open: bool | None = None
        self.deadline: datetime | None = None
        self._skipped = False
        self._retry_at: datetime | None = None
        self._attempts = 0
        self._unconfirmed = False

    async def async_load(self) -> None:
        """Recover the snapshot. Count only uninterrupted, observed delays."""
        if data := await self.store.async_load():
            self.saved = Snapshot(**data)

    def start(self) -> None:
        """Observe all contacts after the room finishes loading."""
        self._states = {s: self.hass.states.get(s) for s in self.contacts}
        self.observe()

    def observe(self, entity_id: str | None = None, state: State | None = None) -> None:
        """Capture a change synchronously, including brief reopenings during I/O."""
        if entity_id is not None:
            self._states[entity_id] = state
        states = self._states.values()
        if any(
            s and s.state == "on" and not s.attributes.get("restored") for s in states
        ):
            opened = True
        elif all(
            s and s.state == "off" and not s.attributes.get("restored") for s in states
        ):
            opened = False
        else:
            opened = None

        if opened == self.open:
            return
        self.open = opened
        self.deadline = None
        self.reset_attempts()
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
        if self._unconfirmed:
            return "unconfirmed"
        if self.open:
            if self._skipped:
                return "unchanged"
            return "paused" if self.saved else "waiting_open"
        if self.saved:
            return "restoring" if self._attempts else "waiting_close"
        return "idle"

    def _capture(self, state: State) -> Snapshot | None:
        """Never replace a missing setpoint with a guessed one."""
        preset = state.attributes.get("preset_mode")
        if state.state == "off" or (self.action == "away" and preset == "away"):
            self._skipped = True
            self.deadline = None
            return None
        temperature = state.attributes.get("temperature")
        if (
            state.state != "heat"
            or preset not in ("manual", "auto", "away")
            or not isinstance(temperature, (int, float))
            or not isfinite(temperature)
            or not state.attributes.get("min_temp", -float("inf"))
            <= temperature
            <= state.attributes.get("max_temp", float("inf"))
        ):
            return None
        return Snapshot(state.state, preset, temperature, self.action)

    def reset_attempts(self) -> None:
        """Allow another sequence on a new transition or reconnect."""
        self._attempts = 0
        self._retry_at = None
        self._unconfirmed = False

    def manually_resumed(self, state: State | None) -> bool:
        """Respect a manual restart during Disable, before our first retry."""
        return bool(
            self.saved
            and self.saved.deferred
            and not self._attempts
            and self.open is False
            and state
            and not state.attributes.get("restored")
            and (
                (self.saved.action == "off" and state.state == "heat")
                or (
                    self.saved.action == "away"
                    and (
                        state.state == "off"
                        or (
                            state.state == "heat"
                            and state.attributes.get("preset_mode")
                            in ("manual", "auto")
                        )
                    )
                )
            )
        )

    async def async_finish(self) -> None:
        """Clear an acknowledged or manually superseded intervention."""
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
        self, now: datetime, restore_target: float | None = None
    ) -> None:
        """Save before changing anything. Clear only on a matching state report."""
        if self.open is None or self._skipped:
            return
        if self.deadline and now < self.deadline:
            return
        state = self.hass.states.get(self.climate)
        if (
            not state
            or state.state not in ("heat", "off")
            or state.attributes.get("restored")
        ):
            self.reset_attempts()
            return

        if self.open:
            if not self.saved:
                snapshot = self._capture(state)
                if snapshot is None:
                    return
                deadline = self.deadline
                await self.store.async_save(asdict(snapshot))
                if not self.open or deadline != self.deadline:
                    # A contact changed while the snapshot was being written.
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
        mode_ok = state.state == saved.mode
        preset_ok = state.attributes.get("preset_mode") == saved.preset
        target = saved.temperature if restore_target is None else restore_target
        target_ok = state.attributes.get("temperature") == target
        if mode_ok and preset_ok and target_ok:
            await self.async_finish()
            return
        if not self._start_attempt(now):
            return
        # Z2M uses one converter for mode and preset. Send individual commands.
        # Re-check the deadline between calls in case a contact reopens.
        deadline = self.deadline
        if not mode_ok:
            await self._command("set_hvac_mode", hvac_mode=saved.mode)
        if deadline != self.deadline:
            return
        if not preset_ok or not mode_ok:
            await self._command("set_preset_mode", preset_mode=saved.preset)
        if deadline == self.deadline:
            await self._command("set_temperature", temperature=target)
