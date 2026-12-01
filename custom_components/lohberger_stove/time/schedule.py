"""The start or end time of one heating schedule slot, settable from Home Assistant."""

from datetime import time
from enum import StrEnum

from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
from custom_components.lohberger_stove.entity import LohbergerStoveEntity
from custom_components.lohberger_stove.utils.schedule import SCHEDULE_SLOTS
from homeassistant.components.time import TimeEntity, TimeEntityDescription


class ScheduleBoundary(StrEnum):
    """Which end of a slot an entity sets."""

    START = "start"
    END = "end"


SCHEDULE_TIME_KEYS = tuple(
    f"schedule_slot_{slot + 1}_{boundary}" for slot in range(SCHEDULE_SLOTS) for boundary in ScheduleBoundary
)


class LohbergerStoveScheduleTime(TimeEntity, LohbergerStoveEntity):
    """
    Set when one schedule slot starts or ends.

    A slot turned off by deselecting its weekdays keeps showing its times, and they can still be changed. A slot that
    never had times, or was cleared, shows none; it is set up with the `set_schedule_slot` action.
    """

    def __init__(self, coordinator: LohbergerStoveDataUpdateCoordinator, slot: int, boundary: ScheduleBoundary) -> None:
        """Initialize the entity for slot `slot` (0-based; shown 1-based)."""
        super().__init__(
            coordinator,
            TimeEntityDescription(
                key=f"schedule_slot_{slot + 1}_{boundary}",
                translation_key=f"schedule_slot_{boundary}",
                translation_placeholders={"slot": str(slot + 1)},
            ),
        )
        self._slot = slot
        self._boundary = boundary

    @property
    def available(self) -> bool:
        """Available while the stove keeps connecting and the slot was read at least once."""
        return self.coordinator.is_connected and self.coordinator.schedule_slot(self._slot) is not None

    @property
    def native_value(self) -> time | None:
        """Return the time, or None when the slot has none."""
        times = self.coordinator.slot_times(self._slot)
        if times is None:
            return None
        return times[0] if self._boundary is ScheduleBoundary.START else times[1]

    @property
    def extra_state_attributes(self) -> dict[str, bool]:
        """Expose whether a change to the slot is still waiting for the stove."""
        return {"pending_write": self._slot in self.coordinator.data.pending_schedule}

    async def async_set_value(self, value: time) -> None:
        """Queue the new time for the next stove session."""
        if self._boundary is ScheduleBoundary.START:
            self.coordinator.async_set_schedule_slot(self._slot, start=value)
        else:
            self.coordinator.async_set_schedule_slot(self._slot, end=value)
