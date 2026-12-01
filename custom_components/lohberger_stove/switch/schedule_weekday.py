"""One weekday of one heating schedule slot, switchable from Home Assistant."""

from typing import Any

from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
from custom_components.lohberger_stove.entity import LohbergerStoveEntity
from custom_components.lohberger_stove.utils.schedule import SCHEDULE_SLOTS, WEEKDAYS
from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription

SCHEDULE_WEEKDAY_KEYS = tuple(f"schedule_slot_{slot + 1}_{day}" for slot in range(SCHEDULE_SLOTS) for day in WEEKDAYS)


class LohbergerStoveScheduleWeekday(SwitchEntity, LohbergerStoveEntity):
    """
    Whether one schedule slot applies on one weekday.

    Turning off the last weekday turns the slot off and keeps its times, so turning a weekday on again brings it back.
    A slot without times cannot get a weekday; set its start and end first.
    """

    def __init__(self, coordinator: LohbergerStoveDataUpdateCoordinator, slot: int, day: str) -> None:
        """Initialize the entity for slot `slot` (0-based; shown 1-based) and weekday `day` (`mon` to `sun`)."""
        super().__init__(
            coordinator,
            SwitchEntityDescription(
                key=f"schedule_slot_{slot + 1}_{day}",
                translation_key=f"schedule_slot_{day}",
                translation_placeholders={"slot": str(slot + 1)},
            ),
        )
        self._slot = slot
        self._day = day

    @property
    def available(self) -> bool:
        """Available while the stove keeps connecting and the slot was read at least once."""
        return self.coordinator.is_connected and self.coordinator.schedule_slot(self._slot) is not None

    @property
    def is_on(self) -> bool | None:
        """Return whether the slot, or the change queued for it, includes this weekday."""
        schedule_slot = self.coordinator.schedule_slot(self._slot)
        return None if schedule_slot is None else self._day in schedule_slot.weekdays

    @property
    def extra_state_attributes(self) -> dict[str, bool]:
        """Expose whether a change to the slot is still waiting for the stove."""
        return {"pending_write": self._slot in self.coordinator.data.pending_schedule}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Queue the slot with this weekday added."""
        self._set_weekday(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Queue the slot with this weekday removed."""
        self._set_weekday(on=False)

    def _set_weekday(self, *, on: bool) -> None:
        schedule_slot = self.coordinator.schedule_slot(self._slot)
        current = set() if schedule_slot is None else set(schedule_slot.weekdays)
        wanted = current | {self._day} if on else current - {self._day}
        self.coordinator.async_set_schedule_slot(self._slot, weekdays=[day for day in WEEKDAYS if day in wanted])
