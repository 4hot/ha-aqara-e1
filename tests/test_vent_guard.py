"""The last closed window does not override valve diagnostics at handoff."""

import pytest

from tests.test_mqtt import _advance, _report, _setup_e1
from tests.test_release_guard import _check_handoff
from tests.test_removal import WINDOW
from tests.test_valve_faults import FAULTS


@pytest.mark.parametrize("action", ["disable", "remove"])
@pytest.mark.parametrize("field", ["normal", *FAULTS])
async def test_vent_guard(hass, mqtt_mock, freezer, entity_registry, field, action):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external", target=22.5)
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 181)
    await _report(hass, "external", mode="off", target=22.5)
    hass.states.async_set(WINDOW, "off")
    await _check_handoff(
        hass,
        mqtt_mock,
        freezer,
        entity_registry,
        entry,
        field,
        action,
        ventilating=True,
    )
