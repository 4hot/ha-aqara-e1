"""Mirror both ways when cached capabilities and HA display units disagree."""

from unittest.mock import patch

import pytest

from tests import test_mqtt as e1
from tests.test_mqtt import TOPIC, _advance, _commands, _report, _setup_room


def units(mode):
    """The refresh cases replay a peer's previous payload after switching."""
    before = (
        "us_customary" if mode.startswith("f_") or mode == "constant_f" else "metric"
    )
    after = (
        "us_customary" if mode.startswith("c_") or mode == "constant_f" else "metric"
    )
    return before, after


async def paired(hass, mqtt_mock):
    """Ignore conversion noise in setup's 20.500000000000004 °C feed only."""

    def canonical(mock):
        return [
            (k, str(round(float(v), 5)), q, r)
            if k.endswith("/external_temperature_input")
            else (k, v, q, r)
            for k, v, q, r in _commands(mock)
        ]

    with patch.object(e1, "_commands", canonical):
        return await _setup_room(
            hass, mqtt_mock, sync_temperature=True, sync_mode=True, initial_target=20
        )


@pytest.mark.parametrize("precision", [None, 0.5, 0.1])
@pytest.mark.parametrize(
    "mode",
    [
        "constant_f",
        "constant_c",
        "f_to_c",
        "c_to_f",
        "f_to_c_refresh",
        "c_to_f_refresh",
    ],
)
@pytest.mark.parametrize("src", [0, 1])
async def test_mirror(hass, mqtt_mock, freezer, climate_celsius, precision, mode, src):
    climate_celsius(precision)
    begin, end = units(mode)
    await hass.config.async_update(unit_system=begin)
    entry = await paired(hass, mqtt_mock)
    try:
        topics = [TOPIC, TOPIC + "2"]
        await hass.config.async_update(unit_system=end)
        if mode.endswith("_refresh"):
            await _report(hass, "external", target=20, topic=topics[1 - src])
        await _report(hass, "external", target=21, topic=topics[src])
        await _advance(hass, freezer, 10)
        actual = [
            (k, float(v))
            for k, v, *_ in _commands(mqtt_mock)
            if k.endswith("/occupied_heating_setpoint")
        ]
        assert [x[0] for x in actual] == [
            topics[1 - src] + "/set/occupied_heating_setpoint"
        ]
        assert [x[1] for x in actual] == pytest.approx([21.0])

        # An independent edit can precede the peer's rounded acknowledgement.
        # The delayed report must never undo that newer dial setting.
        await _report(hass, "external", target=23, topic=topics[src])
        mqtt_mock.async_publish.reset_mock()
        await _report(hass, "external", target=21, topic=topics[1 - src])
        assert not [
            k
            for k, *_ in _commands(mqtt_mock)
            if k.endswith("/occupied_heating_setpoint")
        ]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
