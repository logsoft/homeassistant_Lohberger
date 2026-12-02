"""
Custom integration for Lohberger pellet stoves.

The stove reports to a "cloud" server over TCP. This integration is that server: it listens inside Home Assistant,
reads the configured datapoints whenever the stove connects and sends queued writes back.
"""

from typing import TYPE_CHECKING

from homeassistant.const import Platform
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
import homeassistant.helpers.config_validation as cv
from homeassistant.loader import async_get_loaded_integration

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import LohbergerStoveDataUpdateCoordinator, schedule_times_store, untested_firmware_issue_id
from .data import LohbergerStoveData
from .sensor.diagnostic import DIAGNOSTIC_KEYS
from .sensor.schedule import SCHEDULE_KEYS
from .service_actions import async_setup_services
from .switch.schedule_weekday import SCHEDULE_WEEKDAY_KEYS
from .time.schedule import SCHEDULE_TIME_KEYS
from .utils.frontend import async_register_card

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

    from .data import LohbergerStoveConfigEntry

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions, which exist even while no stove is set up, and the heating schedule card."""
    async_setup_services(hass)
    await async_register_card(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
) -> None:
    """Set up a config entry: start listening for the stove, then forward every platform."""
    coordinator = LohbergerStoveDataUpdateCoordinator(hass, entry)
    # The schedule slots are sub-devices of the stove, so the stove's device must exist before any platform loads.
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer=MANUFACTURER,
        model=MODEL,
    )
    entry.runtime_data = LohbergerStoveData(
        coordinator=coordinator,
        integration=async_get_loaded_integration(hass, entry.domain),
        device_id=device.id,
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
    """Drop the entry's untested-firmware warning and its kept schedule times together with the entry."""
    ir.async_delete_issue(hass, DOMAIN, untested_firmware_issue_id(entry.entry_id))
    await schedule_times_store(hass, entry.entry_id).async_remove()


def _async_remove_stale_entities(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
    coordinator: LohbergerStoveDataUpdateCoordinator,
) -> None:
    """Remove entities whose datapoint was deleted, or whose type changed, in the options."""
    expected = {(dp.type.platform.value, f"{entry.entry_id}_{dp.id}") for dp in coordinator.datapoints}
    expected |= {(Platform.SENSOR.value, f"{entry.entry_id}_{key}") for key in (*DIAGNOSTIC_KEYS, *SCHEDULE_KEYS)}
    expected |= {(Platform.TIME.value, f"{entry.entry_id}_{key}") for key in SCHEDULE_TIME_KEYS}
    expected |= {(Platform.SWITCH.value, f"{entry.entry_id}_{key}") for key in SCHEDULE_WEEKDAY_KEYS}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (entity.domain, entity.unique_id) not in expected:
            registry.async_remove(entity.entity_id)
