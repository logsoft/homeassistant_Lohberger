"""One sensor per slot of the stove's heating schedule (read-only)."""

from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
from custom_components.lohberger_stove.entity import LohbergerStoveEntity
from custom_components.lohberger_stove.utils.schedule import SCHEDULE_SLOTS
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription

SCHEDULE_KEYS = tuple(f"schedule_slot_{slot + 1}" for slot in range(SCHEDULE_SLOTS))
STATE_OFF = "off"


class LohbergerStoveScheduleSensor(SensorEntity, LohbergerStoveEntity):
    """
    Show one schedule slot as its start and end time, or `off` when the slot is unused.

    Weekdays stay a bit pattern until it is known which bit is which day.
    """

    def __init__(self, coordinator: LohbergerStoveDataUpdateCoordinator, slot: int) -> None:
        """Initialize the sensor for slot `slot` (0-based; shown 1-based)."""
        super().__init__(
            coordinator,
            SensorEntityDescription(
                key=SCHEDULE_KEYS[slot],
                translation_key="schedule_slot",
                translation_placeholders={"slot": str(slot + 1)},
            ),
        )
        self._slot = slot

    @property
    def available(self) -> bool:
        """Available while the stove keeps connecting and the slot was read at least once."""
        return self.coordinator.is_connected and self._slot in self.coordinator.data.schedule

    @property
    def native_value(self) -> str | None:
        """Return the slot's time range, or `off`."""
        slot = self.coordinator.data.schedule.get(self._slot)
        if slot is None:
            return None
        return f"{slot.start}–{slot.end}" if slot.active else STATE_OFF

    @property
    def extra_state_attributes(self) -> dict[str, str | int | None]:
        """Expose start, end, the days bits and the raw fields."""
        slot = self.coordinator.data.schedule.get(self._slot)
        if slot is None:
            return {}
        return {
            "start": slot.start,
            "end": slot.end,
            "days": slot.days,
            "days_mask": slot.days_mask,
            "mode": slot.mode,
        }
