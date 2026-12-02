"""Base entity for the controls and the sensor of one heating schedule slot, which form a sub-device of the stove."""

from custom_components.lohberger_stove.const import DOMAIN
from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
from homeassistant.helpers.device_registry import ChildDeviceInfo
from homeassistant.helpers.entity import EntityDescription

from .base import LohbergerStoveEntity


class LohbergerStoveScheduleEntity(LohbergerStoveEntity):
    """
    Entity of one schedule slot, placed on the slot's own sub-device "Schedule slot N".

    The stove device page then lists the six slots instead of 54 controls, and each slot page shows only its own.
    """

    def __init__(
        self,
        coordinator: LohbergerStoveDataUpdateCoordinator,
        entity_description: EntityDescription,
        slot: int,
    ) -> None:
        """Initialize the entity for slot `slot` (0-based; shown 1-based)."""
        super().__init__(coordinator, entity_description)
        entry = coordinator.config_entry
        self._slot = slot
        self._attr_device_info = ChildDeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_schedule_slot_{slot + 1}")},
            parent_device_id=entry.runtime_data.device_id,
            translation_key="schedule_slot",
            translation_placeholders={"slot": str(slot + 1)},
        )
