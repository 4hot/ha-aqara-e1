"""A rounded confirmation must not become a new dial edit in the opposite direction."""

import json

import pytest

from tests import test_mqtt as e1
from tests.test_audit_pair_beta import paired
from tests.test_check_away_fraction import target_writes


@pytest.mark.parametrize(
    "scale,precision", [("metric", 0.5), ("metric", 1), ("us_customary", 1)]
)
@pytest.mark.parametrize("source", [0, 1])
async def test_mixed_precision(
    hass, mqtt_mock, freezer, monkeypatch, source, scale, precision
):
    send = e1.async_fire_mqtt_message

    def configure(hass, topic, blob):
        if topic.startswith("homeassistant/climate/"):
            config = json.loads(blob)
            config["temperature_unit"] = "C"
            config["precision"] = (
                0.1
                if config["default_entity_id"].endswith("2") == bool(source)
                else precision
            )
            blob = json.dumps(config)
        send(hass, topic, blob)

    monkeypatch.setattr(e1, "async_fire_mqtt_message", configure)
    await hass.config.async_update(unit_system=scale)
    entry = await paired(hass, mqtt_mock)
    try:
        topics = [e1.TOPIC, e1.TOPIC + "2"]
        src, dst = topics[source], topics[1 - source]
        await e1._report(hass, "external", target=21.5, topic=src)
        assert target_writes(mqtt_mock) == [
            (dst + "/set/occupied_heating_setpoint", pytest.approx(21.5))
        ]
        mqtt_mock.async_publish.reset_mock()
        await e1._report(hass, "external", target=21.5, topic=dst)
        await e1._advance(hass, freezer, 7)
        assert not target_writes(mqtt_mock)
        # The next half step must reach the peer once even when both
        # commands display as 22. Repeat both reports after the ACK timeout.
        await e1._advance(hass, freezer, 31)
        for _ in range(2):
            await e1._report(hass, "external", target=22, topic=src)
            await e1._report(hass, "external", target=22, topic=dst)
        await e1._advance(hass, freezer, 31)
        assert target_writes(mqtt_mock) == [
            (dst + "/set/occupied_heating_setpoint", pytest.approx(22))
        ]
        mqtt_mock.async_publish.reset_mock()
        # A distinct dial step still travels in the opposite direction.
        await e1._report(hass, "external", target=24, topic=dst)
        assert target_writes(mqtt_mock) == [
            (src + "/set/occupied_heating_setpoint", pytest.approx(24))
        ]
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
