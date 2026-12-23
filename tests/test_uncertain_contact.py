"""Loss of contact during the opening delay should not be mistaken for closure."""

import pytest

from tests.test_away_replay import _setpoints
from tests.test_disable import WINDOW
from tests.test_mqtt import _advance, _report
from tests.test_pair_sync import TOPICS
from tests.test_valve_faults import _pair

CONTACTS = ["normal", "still_open", "assumed", "unknown", "unavailable", "restored"]


async def _observe_opening(hass, freezer, contact):
    """Report a brief opening and let the delayed recovery become due."""
    hass.states.async_set(WINDOW, "on")
    await _advance(hass, freezer, 1)
    if contact != "still_open":
        attrs = {"assumed": {"assumed_state": True}, "restored": {"restored": True}}
        state = contact if contact in ("unknown", "unavailable") else "off"
        hass.states.async_set(WINDOW, state, attrs.get(contact, {}))
    await _advance(hass, freezer, 6)


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("contact", CONTACTS)
async def test_uncertain_contact(hass, mqtt_mock, freezer, contact, which):
    async with _pair(hass, mqtt_mock) as entry:
        source, peer = TOPICS[which], TOPICS[1 - which]
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, preset="away", target=5)
        await _advance(hass, freezer, 40)
        mqtt_mock.async_publish.reset_mock()
        for topic in (source, peer):
            await _report(hass, "external", topic=topic, preset="manual", target=5)
        await _observe_opening(hass, freezer, contact)
        before = _setpoints(mqtt_mock)
        phases = [v.windows.phase for v in entry.runtime_data.controllers.values()]
        hass.states.async_set(WINDOW, "off")
        await _advance(hass, freezer, 1)
        after = _setpoints(mqtt_mock)
        expected = sorted([(source, 23.5), (peer, 23.5)])
        assert sorted(after) == expected, (phases, before, after)
        assert sorted(before) == (expected if contact == "normal" else []), (
            phases,
            before,
        )
