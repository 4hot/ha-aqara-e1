"""Automatic built-in window detection handoff through real HA MQTT switches."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import issue_registry as ir

from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.window_detection import FIELD, _store
from tests.ha import async_fire_mqtt_message
from tests.test_disable import _disable
from tests.test_mqtt import _advance, _commands, _report, _respond, _setup_e1
from tests.test_pair_sync import TOPICS
from tests.test_recovery_settings import _controller, _discover, _room, _state


def _sent(mqtt_mock):
    return [
        (topic, value)
        for topic, value, *_ in _commands(mqtt_mock)
        if topic.endswith(f"/set/{FIELD}")
    ]


def _issue(hass, key):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"detector_recovery_{key}")


def _answers(hass, mqtt_mock, *, channel=TOPICS[0]):
    _respond(hass, mqtt_mock, channel=channel)
    respond = mqtt_mock.async_publish.side_effect

    async def ack(topic, payload, *args, **kwargs):
        if topic.endswith(f"/set/{FIELD}"):
            async_fire_mqtt_message(hass, topic.replace("/set/", "/"), payload)
        else:
            await respond(topic, payload, *args, **kwargs)

    mqtt_mock.async_publish.side_effect = ack


async def _managed(hass, mqtt_mock, freezer, initial="on", ack=True):
    entry = await _setup_e1(hass, mqtt_mock, "off")
    await _report(hass, "external")
    assert "protection" not in entry.options
    name = await _discover(hass, 0, FIELD, initial)
    await _advance(hass, freezer, 31)
    expected = [(f"{TOPICS[0]}/set/{FIELD}", "off")] if initial == "on" else []
    assert _sent(mqtt_mock) == expected
    if ack and initial == "on":
        await _state(hass, 0, FIELD, "off")
        assert (await _store(hass, entry.entry_id).async_load())[
            "uid"
        ] == entry.unique_id
    return entry, name


@pytest.mark.parametrize(
    "exit_by", ["disable", "remove", "last_contact", "ignore", "protection"]
)
async def test_window_on_exit(hass, mqtt_mock, freezer, exit_by):
    """Old rooms have no protection key. Only the original valve should receive ON."""
    entry, name = await _managed(hass, mqtt_mock, freezer)
    key = entry.entry_id
    _answers(hass, mqtt_mock)
    if exit_by == "disable":
        await _disable(hass, entry)
        await hass.config_entries.async_remove(key)
    elif exit_by == "remove":
        await hass.config_entries.async_remove(key)
    else:
        changes = {
            "last_contact": {"windows": []},
            "ignore": {"protection": {"members": {entry.unique_id: {FIELD: "ignore"}}}},
            "protection": {"protection": {"enabled": False}},
        }
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **changes[exit_by]}
        )
    await _advance(hass, freezer, 65)
    assert _sent(mqtt_mock) == [(f"{TOPICS[0]}/set/{FIELD}", "on")]
    assert hass.states.is_state(name, "on")
    assert not _issue(hass, key)
    assert await _store(hass, key).async_load() is None
    if entry.state is ConfigEntryState.LOADED:
        assert await hass.config_entries.async_unload(key)


@pytest.mark.parametrize(
    "case",
    [
        "initial_off",
        "unconfirmed",
        "manual_off",
        "changed_back",
        "restored",
        "assumed_state",
        "unavailable",
        "explicit_off",
        "replaced",
        "late",
    ],
)
async def test_do_not_guess_original(hass, mqtt_mock, freezer, entity_registry, case):
    entry, name = await _managed(
        hass,
        mqtt_mock,
        freezer,
        "off" if case == "initial_off" else "on",
        case not in ("unconfirmed", "late"),
    )
    if case == "manual_off":
        await hass.services.async_call(
            "switch", "turn_off", target={"entity_id": name}, blocking=True
        )
        await hass.async_block_till_done()
    elif case in ("changed_back", "initial_off"):
        await _state(hass, 0, FIELD, "on")
        await _advance(hass, freezer, 35)
        await _state(hass, 0, FIELD, "off")
    elif case in ("restored", "assumed_state"):
        hass.states.async_set(name, "off", {case: True})
    elif case == "unavailable":
        hass.states.async_set(name, "unavailable")
    elif case == "replaced":
        entity_registry.async_update_entity(name, new_unique_id="replacement")
    elif case == "explicit_off":
        protection = {"members": {entry.unique_id: {FIELD: "off"}}}
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "protection": protection}
        )
    elif case == "late":
        freezer.tick(40)
        await _state(hass, 0, FIELD, "off")
    await hass.async_block_till_done()
    _answers(hass, mqtt_mock)
    await _disable(hass, entry)
    assert not _sent(mqtt_mock)
    assert bool(_issue(hass, entry.entry_id)) == (
        case in ("restored", "assumed_state", "unavailable", "replaced")
    )
    assert await _store(hass, entry.entry_id).async_load() is None


async def test_switch_renamed_then_reload(hass, mqtt_mock, freezer, entity_registry):
    entry, name = await _managed(hass, mqtt_mock, freezer)
    _answers(hass, mqtt_mock)
    entity_registry.async_update_entity(name, new_entity_id="switch.window_renamed")
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert not _sent(mqtt_mock)
    await _disable(hass, entry)
    assert _sent(mqtt_mock) == [(f"{TOPICS[0]}/set/{FIELD}", "on")]
    assert not _issue(hass, entry.entry_id)


async def test_missing_restore_ack_is_not_replayed(hass, mqtt_mock, freezer):
    entry, _ = await _managed(hass, mqtt_mock, freezer)
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    assert not _issue(hass, entry.entry_id)
    await _advance(hass, freezer, 16)
    assert _issue(hass, entry.entry_id).is_persistent
    await hass.config_entries.async_remove(entry.entry_id)
    await _advance(hass, freezer, 65)
    assert _sent(mqtt_mock) == [(f"{TOPICS[0]}/set/{FIELD}", "on")]


async def test_only_the_detached_head_gets_its_detector_back(hass, mqtt_mock, freezer):
    async with _room(hass, mqtt_mock) as entry:
        for i in (0, 1):
            await _discover(hass, i, FIELD, "on")
        await _advance(hass, freezer, 35)
        for i in (0, 1):
            await _state(hass, i, FIELD, "off")
        key = _controller(entry, 1).key
        _answers(hass, mqtt_mock, channel=TOPICS[1])
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "extra_thermostats": []}
        )
        await hass.async_block_till_done()
        assert _sent(mqtt_mock) == [(f"{TOPICS[1]}/set/{FIELD}", "on")]
        assert hass.states.is_state("select.radiator2", "internal")
        assert await _store(hass, key).async_load() is None
        assert (await _store(hass, entry.entry_id).async_load())[
            "uid"
        ] == entry.unique_id


async def test_upgrade_notice_only_after_confirmed_change(hass, mqtt_mock, freezer):
    """Explain a changed default to a pre-protection room once, after the actual ACK."""
    with patch(
        "custom_components.aqara_e1.window_detection.persistent_notification.async_create"
    ) as notify:
        entry, _ = await _managed(hass, mqtt_mock, freezer, ack=False)
        notify.assert_not_called()
        await _state(hass, 0, FIELD, "off")
        notify.assert_called_once()
        assert "climate.radiator" in notify.call_args.args[1]
        assert "Window detection" in notify.call_args.args[1]
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        notify.assert_called_once()
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "case",
    ["restored", "assumed_state", "unavailable", "replaced", "manual_off", "expired"],
)
async def test_late_ack_requires_same_live_detector(
    hass, mqtt_mock, freezer, entity_registry, case
):
    """Late or unrelated state changes cannot silently hide an unresolved repair."""
    entry, name = await _managed(hass, mqtt_mock, freezer)
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    await _advance(hass, freezer, 16)
    warning = _issue(hass, entry.entry_id)
    assert warning and warning.is_persistent
    if case in ("restored", "assumed_state"):
        hass.states.async_set(name, "on", {case: True})
    elif case == "unavailable":
        hass.states.async_set(name, "unavailable")
    else:
        if case == "replaced":
            entity_registry.async_update_entity(name, new_unique_id="replacement")
        elif case == "manual_off":
            await hass.services.async_call(
                "switch", "turn_off", target={"entity_id": name}, blocking=True
            )
        elif case == "expired":
            await _advance(hass, freezer, 60)
        await _state(hass, 0, FIELD, "on")
    await _advance(hass, freezer, 80)
    assert _issue(hass, entry.entry_id) is warning
    assert [value for _, value in _sent(mqtt_mock)].count("on") == 1


@pytest.mark.parametrize("exit_by", ["disable", "remove"])
async def test_late_ack_outlives_room(hass, mqtt_mock, freezer, exit_by):
    """A valid ON can still resolve the warning after the controller is gone."""
    entry, _ = await _managed(hass, mqtt_mock, freezer)
    _respond(hass, mqtt_mock)
    if exit_by == "remove":
        await hass.config_entries.async_remove(entry.entry_id)
    else:
        await _disable(hass, entry)
    await _advance(hass, freezer, 16)
    assert _issue(hass, entry.entry_id)
    await _advance(hass, freezer, 55)
    await _state(hass, 0, FIELD, "on")
    await _advance(hass, freezer, 90)
    assert _issue(hass, entry.entry_id) is None
    assert _sent(mqtt_mock) == [(f"{TOPICS[0]}/set/{FIELD}", "on")]


@pytest.mark.parametrize("change", ["manual_off", "explicit_off", "unrelated"])
async def test_edit_during_detector_return(hass, mqtt_mock, freezer, change):
    """Cancel obsolete returns. An unrelated room edit must not lose the ACK."""
    entry, name = await _managed(hass, mqtt_mock, freezer)
    mqtt_mock.async_publish.reset_mock()

    async def update(**options):
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **options}
        )
        await hass.async_block_till_done()

    await update(protection={"members": {entry.unique_id: {FIELD: "ignore"}}})
    await _advance(hass, freezer, 6)
    if change == "manual_off":
        await hass.services.async_call(
            "switch", "turn_off", target={"entity_id": name}, blocking=True
        )
    elif change == "explicit_off":
        await update(protection={"members": {entry.unique_id: {FIELD: "off"}}})
    else:
        await update(fallback_delay=7)
        await _state(hass, 0, FIELD, "on")
    await _advance(hass, freezer, 85)
    assert not _issue(hass, entry.entry_id)
    assert [value for _, value in _sent(mqtt_mock)].count("on") == 1
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_old_watch_cannot_clear_a_new_repair(hass, mqtt_mock, freezer):
    """A later warning for the same key is independent of the old command."""
    entry, _ = await _managed(hass, mqtt_mock, freezer)
    _respond(hass, mqtt_mock)
    await _disable(hass, entry)
    await _advance(hass, freezer, 16)
    issue = f"detector_recovery_{entry.entry_id}"
    assert _issue(hass, entry.entry_id)
    ir.async_delete_issue(hass, DOMAIN, issue)
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue,
        is_fixable=False,
        is_persistent=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="detector_recovery",
        translation_placeholders={"climate": "climate.replacement"},
    )
    await _state(hass, 0, FIELD, "on")
    assert _issue(hass, entry.entry_id).translation_placeholders == {
        "climate": "climate.replacement"
    }
