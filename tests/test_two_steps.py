"""Successive room changes must not obscure the same detector's only reply."""

import pytest
from homeassistant.config_entries import ConfigEntryState

from tests.test_disable import _disable
from tests.test_mqtt import _advance, _respond
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _state
from tests.test_window_detection import FIELD, _issue, _managed, _sent


@pytest.mark.parametrize(
    "first,second",
    [
        ("disable", "none"),
        ("remove", "none"),
        ("disable", "remove"),
        ("contact", "none"),
        ("contact", "disable"),
        ("contact", "remove"),
        ("ignore", "none"),
        ("ignore", "disable"),
        ("ignore", "remove"),
    ],
)
@pytest.mark.parametrize("delay", [8, 24])
async def test_two_steps(
    hass, mqtt_mock, freezer, entity_registry, first, second, delay
):
    entry, name = await _managed(hass, mqtt_mock, freezer)
    key = entry.entry_id
    original = entity_registry.async_get(name)
    _respond(hass, mqtt_mock)

    async def act(kind):
        if kind == "disable":
            await _disable(hass, entry)
        elif kind == "remove":
            await hass.config_entries.async_remove(key)
        elif kind in ("contact", "ignore"):
            settings = (
                {"windows": []}
                if kind == "contact"
                else {"protection": {"members": {entry.unique_id: {FIELD: "ignore"}}}}
            )
            hass.config_entries.async_update_entry(
                entry, options={**entry.options, **settings}
            )
        await hass.async_block_till_done()

    expected = [(f"{TOPICS[0]}/set/{FIELD}", "on")]
    await act(first)
    assert _sent(mqtt_mock) == expected
    await _advance(hass, freezer, 3)
    await act(second)
    await _advance(hass, freezer, delay - 3)
    # A late reply must clear an existing warning. An early one avoids it.
    assert bool(_issue(hass, key)) == (delay > 15)
    await _state(hass, 0, FIELD, "on")
    assert not _issue(hass, key)
    await _advance(hass, freezer, 10)
    await _advance(hass, freezer, 70)
    after = entity_registry.async_get(name)
    assert (after.id, after.device_id, after.unique_id) == (
        original.id,
        original.device_id,
        original.unique_id,
    )
    assert hass.states.is_state(name, "on")
    assert _sent(mqtt_mock) == expected
    if entry.state is ConfigEntryState.LOADED:
        assert await hass.config_entries.async_unload(key)
    assert not _issue(hass, key)
