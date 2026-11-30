"""Diagnostic sensors about the connection to the stove itself, not about a datapoint."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from custom_components.lohberger_stove.coordinator import LohbergerStoveState
from custom_components.lohberger_stove.entity import LohbergerStoveEntity
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import EntityCategory


@dataclass(frozen=True, kw_only=True)
class LohbergerStoveSensorEntityDescription(SensorEntityDescription):
    """Sensor description with the function that reads its value from the coordinator state."""

    value_fn: Callable[[LohbergerStoveState], datetime | int | str | None]


ENTITY_DESCRIPTIONS: tuple[LohbergerStoveSensorEntityDescription, ...] = (
    LohbergerStoveSensorEntityDescription(
        key="last_contact",
        translation_key="last_contact",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.last_seen,
    ),
    LohbergerStoveSensorEntityDescription(
        key="firmware_version",
        translation_key="firmware_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda state: state.version,
    ),
    LohbergerStoveSensorEntityDescription(
        key="session_errors",
        translation_key="session_errors",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda state: state.errors,
    ),
    LohbergerStoveSensorEntityDescription(
        key="pending_writes",
        translation_key="pending_writes",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: len(state.pending),
    ),
)

DIAGNOSTIC_KEYS = frozenset(description.key for description in ENTITY_DESCRIPTIONS)


class LohbergerStoveDiagnosticSensor(SensorEntity, LohbergerStoveEntity):
    """Report on the stove connection; available even while the stove is silent."""

    entity_description: LohbergerStoveSensorEntityDescription

    @property
    def native_value(self) -> datetime | int | str | None:
        """Return the value the description reads from the coordinator state."""
        return self.entity_description.value_fn(self.coordinator.data)
