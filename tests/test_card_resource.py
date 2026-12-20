"""Verify automatic dashboard module loading from the installation ZIP."""

import asyncio
from pathlib import Path
from unittest.mock import Mock

import pytest
from homeassistant.components import frontend
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_setup_component

from custom_components.aqara_e1.card_resource import async_register_card
from custom_components.aqara_e1.const import DOMAIN
from custom_components.aqara_e1.panel import async_setup_panel
from tests.ha import mock_component


@pytest.fixture
def register_module(monkeypatch):
    """Test the public frontend API without installing the browser UI."""
    register = Mock(spec=frontend.add_extra_js_url)
    monkeypatch.setattr(frontend, "add_extra_js_url", register)
    return register


async def test_card_registered_once(hass, register_module):
    """Concurrent setup and room reloads register a single ES module."""
    assert await async_setup_component(hass, "http", {})
    await asyncio.gather(*(async_register_card(hass, "1.2.3") for _ in range(3)))
    await async_register_card(hass, "1.2.3")
    url = f"/{DOMAIN}_static/card.js?v=1.2.3"
    register_module.assert_called_once_with(hass, url)


async def test_failed_registration_can_retry(hass, register_module):
    """Do not record an unsuccessful public API call as a loaded card."""
    assert await async_setup_component(hass, "http", {})
    register_module.side_effect = [RuntimeError("Frontend unavailable"), None]
    with pytest.raises(RuntimeError, match="Frontend unavailable"):
        await async_register_card(hass, "1.2.3")
    await async_register_card(hass, "1.2.3")
    await async_register_card(hass, "1.2.3")
    assert register_module.call_count == 2


async def test_bundled_card_available_on_frontend_setup(
    hass, hass_client_no_auth, register_module
):
    """A fresh install exposes only the public module at the registered URL."""
    assert await async_setup_component(hass, "websocket_api", {})
    mock_component(hass, "frontend")
    await async_setup_panel(hass)
    await hass.async_block_till_done()

    version = (await async_get_integration(hass, DOMAIN)).version
    url = f"/{DOMAIN}_static/card.js?v={version}"
    register_module.assert_called_once_with(hass, url)
    client = await hass_client_no_auth()
    response = await client.get(url)
    assert response.status == 200 and "javascript" in response.content_type
    path = Path(__file__).parents[1] / "custom_components" / DOMAIN / "frontend/card.js"
    payload = await response.read()
    assert payload == await hass.async_add_executor_job(path.read_bytes)
    assert b"aqara-e1-thermostat-card" in payload
    assert (await client.get(f"/{DOMAIN}_static/card_resource.py")).status == 404
