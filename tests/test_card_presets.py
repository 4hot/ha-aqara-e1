"""Exercise the card's climate.set_preset_mode call with two MQTT thermostats."""

import pytest

from custom_components.aqara_e1.const import DOMAIN
from tests.test_mqtt import TOPIC, _commands, _report, _setup_room


@pytest.mark.parametrize("sync_mode", [False, True], ids=["independent", "synced"])
@pytest.mark.parametrize("selected", [0, 1], ids=["primary", "secondary"])
async def test_card_preset_targets_one_e1(
    hass, mqtt_mock, entity_registry, selected, sync_mode
):
    """Only a confirmed preset change can reach the peer, once, when enabled."""
    entry = await _setup_room(hass, mqtt_mock, sync_mode=sync_mode)
    options = dict(entry.options)
    climates = ["climate.radiator", "climate.radiator2"]
    topics = [TOPIC, f"{TOPIC}2"]
    targets = [22.5, 19.5]
    presets = ["manual", "auto"]
    peer = 1 - selected

    async def confirm(index, mode):
        await _report(
            hass,
            "external",
            preset=mode,
            target=5 if mode == "away" else targets[index],
            topic=topics[index],
        )
        presets[index] = mode

    # Read the same per-device binding as the dashboard.
    key = entry.runtime_data.controllers[climates[selected]].key
    switch = entity_registry.async_get_entity_id("switch", DOMAIN, f"{key}_schedule")
    climate = hass.states.get(switch).attributes["climate_entity"]
    assert climate == climates[selected]

    # Away differs from both starting presets, so a synced peer must change too.
    for preset in ("away", presets[peer], presets[selected]):
        mqtt_mock.async_publish.reset_mock()
        await hass.services.async_call(
            "climate",
            "set_preset_mode",
            {"preset_mode": preset},
            target={"entity_id": climate},
            blocking=True,
        )
        await hass.async_block_till_done()
        expected = [(f"{topics[selected]}/set/preset", preset, 0, False)]
        assert _commands(mqtt_mock) == expected
        assert hass.states.get(climate).attributes["preset_mode"] == presets[selected]

        await confirm(selected, preset)
        if sync_mode:
            expected.append((f"{topics[peer]}/set/preset", preset, 0, False))
        assert _commands(mqtt_mock) == expected
        assert (
            hass.states.get(climates[peer]).attributes["preset_mode"] == presets[peer]
        )
        if sync_mode:
            await confirm(peer, preset)

        # Exact traffic also rules out feedback, HVAC power and schedule writes.
        assert _commands(mqtt_mock) == expected
        for i, entity_id in enumerate(climates):
            assert hass.states.is_state(entity_id, "heat")
            assert hass.states.get(entity_id).attributes["preset_mode"] == presets[i]
            assert hass.states.is_state(entity_id.replace("climate.", "switch."), "off")
        assert entry.options == options
    assert await hass.config_entries.async_unload(entry.entry_id)
