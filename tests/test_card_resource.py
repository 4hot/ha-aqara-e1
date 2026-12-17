"""Verify automatic dashboard module loading from the installation ZIP."""

import asyncio
from pathlib import Path
from unittest.mock import Mock

from homeassistant.components import frontend
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import mock_component

from custom_components.aqara_e1.card_resource import async_register_card
from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.panel import async_setup_panel


async def test_card_registered_once(hass):
    """Setup and room reloads leave existing resources and legacy scripts alone."""
    assert await async_setup_component(hass, "http", {})
    notify = Mock()
    modules = frontend.UrlManager(notify, ["/local/other.js"])
    hass.data[frontend.DATA_EXTRA_MODULE_URL] = modules
    await asyncio.gather(*(async_register_card(hass, "1.2.3") for _ in range(3)))
    await async_register_card(hass, "1.2.3")
    url = f"/{DOMAIN}_static/card.js?v=1.2.3"
    assert modules.urls == {"/local/other.js", url}
    notify.assert_called_once_with("added", url)


async def test_bundled_card_available_on_frontend_setup(hass, hass_client_no_auth):
    """A fresh install exposes only the public module at the registered URL."""
    assert await async_setup_component(hass, "websocket_api", {})
    mock_component(hass, "frontend")
    modules = frontend.UrlManager(lambda *_: None, [])
    hass.data[frontend.DATA_EXTRA_MODULE_URL] = modules
    await async_setup_panel(hass)
    await hass.async_block_till_done()

    version = (await async_get_integration(hass, DOMAIN)).version
    url = f"/{DOMAIN}_static/card.js?v={version}"
    assert url in modules.urls
    client = await hass_client_no_auth()
    response = await client.get(url)
    assert response.status == 200 and "javascript" in response.content_type
    path = Path(__file__).parents[1] / "custom_components" / DOMAIN / "frontend/card.js"
    payload = await response.read()
    assert payload == await hass.async_add_executor_job(path.read_bytes)
    assert b"aqara-e1-thermostat-card" in payload
    assert (await client.get(f"/{DOMAIN}_static/card_resource.py")).status == 404
