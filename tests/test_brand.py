"""Verify serving the installation's artwork with HA's actual branding API."""

from pathlib import Path
from struct import unpack

import pytest
from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.setup import async_setup_component

from custom_components.aqara_e1.const import DOMAIN

# Core added the Marketplace brand endpoint in 2026.11.
VIEWS = ["integration"]
if (MAJOR_VERSION, MINOR_VERSION) >= (2026, 11):
    VIEWS.append("marketplace")


@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize(
    ("name", "width", "height"),
    [("icon", 256, 256), ("logo", 480, 144)],
)
async def test_packaged_logo(hass, hass_client, view, name, width, height):
    """Check the local artwork for all sizes in both light and dark themes."""
    brand = Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN / "brand"
    assert await async_setup_component(hass, "brands", {})
    client = await hass_client()
    for suffix, scale in (("", 1), ("@2x", 2)):
        raw = await hass.async_add_executor_job(
            (brand / f"{name}{suffix}.png").read_bytes
        )
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        assert unpack(">II", raw[16:24]) == (width * scale, height * scale)
        for theme in ("", "dark_"):
            response = await client.get(
                f"/api/brands/{view}/{DOMAIN}/{theme}{name}{suffix}.png?placeholder=no"
            )
            assert response.status == 200
            assert response.content_type == "image/png"
            assert await response.read() == raw
