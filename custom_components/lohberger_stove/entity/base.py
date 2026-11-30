"""Base entity classes for lohberger_stove."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.const import MANUFACTURER, MODEL
from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from custom_components.lohberger_stove.utils.datapoints import Datapoint, RawValue


class LohbergerStoveEntity(CoordinatorEntity[LohbergerStoveDataUpdateCoordinator]):
    """
    Base entity providing device info and the unique ID.

    The unique ID is `{entry_id}_{key}`: the stove reports no serial number over this protocol, so the config entry
    is the identifier of last resort.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: LohbergerStoveDataUpdateCoordinator,
        entity_description: EntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = entity_description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{entity_description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(entry.domain, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
            sw_version=coordinator.data.version,
        )


class LohbergerStoveDatapointEntity(LohbergerStoveEntity):
    """
    Entity backed by one user-configured datapoint.

    Its name is the one the user gave the datapoint in the options flow, so it cannot come from translations.
    Each platform sets `_description_class` to its own description type, which the platform base class reads.
    """

    _description_class: type[EntityDescription] = EntityDescription

    def __init__(
        self,
        coordinator: LohbergerStoveDataUpdateCoordinator,
        datapoint: Datapoint,
    ) -> None:
        """Initialize the entity from its datapoint."""
        super().__init__(
            coordinator,
            self._description_class(
                key=datapoint.id,
                entity_category=EntityCategory(datapoint.entity_category) if datapoint.entity_category else None,
                entity_registry_enabled_default=datapoint.enabled_default,
            ),
        )
        self.datapoint = datapoint
        self._attr_name = datapoint.name

    @property
    def available(self) -> bool:
        """Available while the stove keeps connecting and the value was read at least once."""
        return self.coordinator.is_connected and (
            not self.datapoint.type.readable or self.datapoint.param in self.coordinator.data.values
        )

    @property
    def raw_value(self) -> RawValue | None:
        """The raw value, or a queued write to it, which shows the requested state until the stove takes it."""
        data = self.coordinator.data
        if self.datapoint.param in data.pending:
            return data.pending[self.datapoint.param]
        return data.values.get(self.datapoint.param)

    @property
    def extra_state_attributes(self) -> dict[str, int | bool]:
        """Expose the parameter number and whether a write is still waiting for the stove."""
        attributes: dict[str, int | bool] = {"parameter": self.datapoint.param}
        if self.datapoint.type.writable:
            attributes["pending_write"] = self.datapoint.param in self.coordinator.data.pending
        return attributes

    def _queue_write(self, value: int) -> None:
        """Queue `SETPARAM` for the next stove session."""
        self.coordinator.async_queue_write(self.datapoint.param, value)
