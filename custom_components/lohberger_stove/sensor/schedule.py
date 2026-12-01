"""One sensor per slot of the stove's heating schedule (read-only)."""

from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
from custom_components.lohberger_stove.entity import LohbergerStoveEntity
from custom_components.lohberger_stove.utils.schedule import SCHEDULE_SLOTS
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription

SCHEDULE_KEYS = tuple(f"schedule_slot_{slot + 1}" for slot in range(SCHEDULE_SLOTS))
STATE_OFF = "off"


class LohbergerStoveScheduleSensor(SensorEntity, LohbergerStoveEntity):
    """Show one schedule slot as its start and end time, or `off` when the slot is unused."""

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
        slot = self.coordinator.schedule_slot(self._slot)
        if slot is None:
            return None
        return f"{slot.start}–{slot.end}" if slot.active else STATE_OFF

    @property
    def extra_state_attributes(self) -> dict[str, str | int | bool | list[str] | None]:
        """Expose start, end, the weekdays, the days bits, the raw fields and whether a change is still queued."""
        slot = self.coordinator.schedule_slot(self._slot)
        if slot is None:
            return {}
        times = self.coordinator.slot_times(self._slot)
        return {
            "start": None if times is None else times[0].strftime("%H:%M"),
            "end": None if times is None else times[1].strftime("%H:%M"),
            "weekdays": slot.weekdays,
            "days": slot.days,
            "days_mask": slot.days_mask,
            "mode": slot.mode,
            "pending_write": self._slot in self.coordinator.data.pending_schedule,
        }
