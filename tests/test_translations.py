"""Check the exact packaged locale files through HA's translation loader."""

import json
from pathlib import Path

import pytest
from homeassistant.helpers.translation import async_get_translations, recursive_flatten

from custom_components.aqara_e1.const import DOMAIN

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN


@pytest.mark.parametrize(
    ("lang", "labels"),
    [
        (
            "ru",
            ["Выбор термостатов", "Температура", "Проветривание", "График отопления"],
        ),
        (
            "uk",
            ["Вибір термостатів", "Температура", "Провітрювання", "Графік опалення"],
        ),
        (
            "en",
            ["Select thermostats", "Temperature", "Ventilation", "Heating schedule"],
        ),
    ],
)
async def test_localized_menu_and_fields(hass, lang, labels):
    """Catch missing fields, untranslated keys and mismatched placeholders."""
    source = json.loads(
        await hass.async_add_executor_job((ROOT / "strings.json").read_text)
    )
    localized = json.loads(
        await hass.async_add_executor_job(
            (ROOT / "translations" / f"{lang}.json").read_text
        )
    )
    if lang == "en":
        assert source == localized
    assert (
        recursive_flatten("", source).keys() == recursive_flatten("", localized).keys()
    )
    for category in ("config", "options", "entity", "selector", "exceptions", "issues"):
        translations = await async_get_translations(hass, lang, category, [DOMAIN])
        expected = recursive_flatten(
            f"component.{DOMAIN}.{category}.", localized[category]
        )
        for key, label in expected.items():
            assert translations[key] == label
            assert label and label != key.rsplit(".", 1)[-1]
            if lang != "en":
                assert (
                    label
                    != recursive_flatten(
                        f"component.{DOMAIN}.{category}.", source[category]
                    )[key]
                )
    options = localized["options"]["step"]
    assert (
        options["sections"]["menu_options"]["protection"]
        == options["protection"]["title"]
    )
    assert "]({url})" in options["sections"]["description"]
    assert "]({url})" in options["protection"]["description"]
    assert "]({url})" in localized["config"]["step"]["user"]["description"]
    for step, label in zip(
        ("thermostats", "temperature", "ventilation", "schedule"), labels, strict=True
    ):
        assert (
            options["sections"]["menu_options"][step] == options[step]["title"] == label
        )
    wizard = localized["config"]["step"]
    assert set(wizard) == {"user", "temperature", "ventilation"}
    assert set(wizard["user"]["data"]) == {"climate", "sync_temperature", "sync_mode"}
    for i, step in enumerate(("user", "temperature", "ventilation"), 1):
        assert wizard[step]["title"] == f"{i}/4 · {labels[i - 1]}"
        if step != "user":
            assert wizard[step]["data"] == options[step]["data"]
    success = localized["config"]["create_entry"]["schedule"]
    assert f"4/4 · {labels[3]}" in success
    assert "]({url})" in success
    assert "]({url})" in options["schedule"]["description"]
    assert options["thermostats"]["data"].keys() == {
        "extra_thermostats",
        "sync_temperature",
        "sync_mode",
    }
    assert options["temperature"]["data"].keys() == {
        "temperature_sensors",
        "temperature_mode",
        "fallback_delay",
    }
    assert "{sensor_order}" in options["temperature"]["description"]
    assert localized["selector"]["temperature_mode"]["options"].keys() == {
        "average",
        "priority",
    }
    assert options["ventilation"]["data"].keys() == {
        "windows",
        "action",
        "open_delay",
        "close_delay",
    }
