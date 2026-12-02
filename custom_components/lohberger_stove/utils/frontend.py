"""Serve the heating schedule card and load it into every dashboard, so it needs no manual resource entry."""

from pathlib import Path

from custom_components.lohberger_stove.const import DOMAIN
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_loaded_integration

CARD_FILE = Path(__file__).parent.parent / "frontend" / "lohberger-schedule-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILE.name}"


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and add it to the frontend, with the version in the URL so an update is not cached."""
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=True)])
    add_extra_js_url(hass, f"{CARD_URL}?v={async_get_loaded_integration(hass, DOMAIN).version}")
