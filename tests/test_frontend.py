"""The heating schedule card is served and loaded into every dashboard."""

from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.core import HomeAssistant

CARD_PATH = "/lohberger_stove/lohberger-schedule-card.js"


async def test_card_is_served_and_loaded(
    hass: HomeAssistant, init_integration: MockConfigEntry, hass_client: ClientSessionGenerator
) -> None:
    """The card's script is reachable and added to the frontend with the version in its URL."""
    client = await hass_client()
    response = await client.get(CARD_PATH)

    assert response.status == 200
    assert "lohberger-schedule-card" in await response.text()
    assert any(url.startswith(f"{CARD_PATH}?v=") for url in hass.data[DATA_EXTRA_MODULE_URL].urls)
