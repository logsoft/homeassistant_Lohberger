"""
Custom integration for Lohberger pellet stoves.

The stove reports to a "cloud" server over TCP. This integration is that server: it listens inside Home Assistant,
reads the configured datapoints whenever the stove connects and sends queued writes back.
"""

from typing import TYPE_CHECKING

from homeassistant.const import Platform
from homeassistant.helpers import entity_registry as er, issue_registry as ir
import homeassistant.helpers.config_validation as cv
from homeassistant.loader import async_get_loaded_integration

from .const import DOMAIN
from .coordinator import LohbergerStoveDataUpdateCoordinator, untested_firmware_issue_id
from .data import LohbergerStoveData
from .sensor.diagnostic import DIAGNOSTIC_KEYS
from .sensor.schedule import SCHEDULE_KEYS

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import LohbergerStoveConfigEntry

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
) -> None:
    """Set up a config entry: start listening for the stove, then forward every platform."""
    coordinator = LohbergerStoveDataUpdateCoordinator(hass, entry)
    entry.runtime_data = LohbergerStoveData(
        coordinator=coordinator,
        integration=async_get_loaded_integration(hass, entry.domain),
    )

    _async_remove_stale_entities(hass, entry, coordinator)
    await coordinator.async_start()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
) -> None:
    """Unload a config entry; the server stops through the entry's unload callbacks."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_entry(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
) -> None:
    """Drop the entry's untested-firmware warning together with the entry."""
    ir.async_delete_issue(hass, DOMAIN, untested_firmware_issue_id(entry.entry_id))


def _async_remove_stale_entities(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
    coordinator: LohbergerStoveDataUpdateCoordinator,
) -> None:
    """Remove entities whose datapoint was deleted, or whose type changed, in the options."""
    expected = {(dp.type.platform.value, f"{entry.entry_id}_{dp.id}") for dp in coordinator.datapoints}
    expected |= {(Platform.SENSOR.value, f"{entry.entry_id}_{key}") for key in (*DIAGNOSTIC_KEYS, *SCHEDULE_KEYS)}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (entity.domain, entity.unique_id) not in expected:
            registry.async_remove(entity.entity_id)
