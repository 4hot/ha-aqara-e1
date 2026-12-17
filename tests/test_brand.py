"""Verify serving the installation's artwork with HA's actual branding API."""

from pathlib import Path
from struct import unpack

import pytest
from homeassistant.setup import async_setup_component

from custom_components.aqara_e1.const import DOMAIN


@pytest.mark.parametrize("view", ["integration", "marketplace"])
async def test_packaged_logo(hass, hass_client, view):
    """Check the local artwork for all sizes in both light and dark themes."""
    brand = Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN / "brand"
    assert await async_setup_component(hass, "brands", {})
    client = await hass_client()
    for suffix, size in (("", 256), ("@2x", 512)):
        raw = await hass.async_add_executor_job(
            (brand / f"icon{suffix}.png").read_bytes
        )
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        assert unpack(">II", raw[16:24]) == (size, size)
        for name in ("icon", "logo", "dark_icon", "dark_logo"):
            response = await client.get(
                f"/api/brands/{view}/{DOMAIN}/{name}{suffix}.png?placeholder=no"
            )
            assert response.status == 200
            assert response.content_type == "image/png"
            assert await response.read() == raw
