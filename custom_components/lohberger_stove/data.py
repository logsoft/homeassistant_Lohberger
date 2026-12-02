"""
Runtime data types for lohberger_stove.

Access pattern: entry.runtime_data.coordinator (the coordinator owns the stove server).
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.loader import Integration

    from .coordinator import LohbergerStoveDataUpdateCoordinator


type LohbergerStoveConfigEntry = ConfigEntry[LohbergerStoveData]


@dataclass
class LohbergerStoveData:
    """Runtime data stored on the config entry after a successful setup."""

    coordinator: LohbergerStoveDataUpdateCoordinator
    integration: Integration
    device_id: str
