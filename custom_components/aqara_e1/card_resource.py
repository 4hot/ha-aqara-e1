"""Load the bundled thermostat card through Home Assistant's frontend."""

from pathlib import Path

from awesomeversion import AwesomeVersion
from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers.singleton import singleton
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

_CARD_URL = f"/{DOMAIN}_static/card.js"
_STATIC_READY = HassKey[None](f"{DOMAIN}.card_static")


@singleton(_STATIC_READY, async_=True)
async def _async_serve_card(hass: HomeAssistant) -> None:
    """Expose the module alone, including on simultaneous setup of several rooms."""
    path = Path(__file__).parent / "frontend" / "card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(_CARD_URL, str(path), cache_headers=False)]
    )


async def async_register_card(
    hass: HomeAssistant, version: AwesomeVersion | str | None
) -> None:
    """Register one ES module without modifying users' Lovelace resource lists."""
    await _async_serve_card(hass)
    url = f"{_CARD_URL}?v={version}"
    # UrlManager emits an event even when adding a URL it already knows.
    if url not in hass.data[frontend.DATA_EXTRA_MODULE_URL].urls:
        frontend.add_extra_js_url(hass, url)
