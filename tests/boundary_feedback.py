"""Feed each observed command back once, including any restoration at 14:01 local time."""

from tests import test_mqtt as e1
from tests.test_check_away_fraction import target_writes


async def settle_after_interval(hass, mqtt_mock, freezer, entry):
    consumed = 0

    async def acknowledge():
        nonlocal consumed
        while consumed < len(writes := target_writes(mqtt_mock)):
            assert consumed < 10, "unexpected feedback loop"
            topic, target = writes[consumed]
            consumed += 1
            await e1._report(
                hass,
                "external",
                target=target,
                topic=topic.removesuffix("/set/occupied_heating_setpoint"),
            )

    await acknowledge()
    freezer.move_to("2026-01-07 13:01:00+00:00")
    await e1._advance(hass, freezer, 1)
    await acknowledge()
    await e1._advance(hass, freezer, 65)
    await acknowledge()
    return [
        hass.states.get(x["entity_id"]).attributes["temperature"]
        for x in entry.runtime_data.schedule_members()
    ]
