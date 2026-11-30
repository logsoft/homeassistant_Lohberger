"""Options flow schemas: connection settings and the datapoint editor."""

from collections.abc import Mapping
from typing import Any, Literal

import probatio

from custom_components.lohberger_stove.const import (
    CONF_AVAILABILITY_TIMEOUT,
    CONF_COMMAND_DELAY,
    CONF_READ_TIMEOUT,
    DEFAULT_AVAILABILITY_TIMEOUT,
    DEFAULT_COMMAND_DELAY,
    DEFAULT_READ_TIMEOUT,
)
from custom_components.lohberger_stove.utils.datapoints import Datapoint, DatapointType
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.number import NumberDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.helpers import selector

COMMON_UNITS = [
    UnitOfTemperature.CELSIUS,
    PERCENTAGE,
    UnitOfPower.KILO_WATT,
    UnitOfPower.WATT,
    REVOLUTIONS_PER_MINUTE,
    UnitOfTime.SECONDS,
    UnitOfTime.MINUTES,
    UnitOfTime.HOURS,
]

# Which detail fields the second datapoint step shows, per type.
DETAIL_FIELDS: dict[DatapointType, tuple[str, ...]] = {
    DatapointType.SENSOR: ("unit", "device_class", "state_class", "scale", "precision"),
    DatapointType.BINARY_SENSOR: ("on_value", "off_value", "device_class"),
    DatapointType.SWITCH: ("on_value", "off_value"),
    DatapointType.NUMBER: ("min_value", "max_value", "step", "scale", "unit", "device_class", "mode"),
    DatapointType.SELECT: ("options",),
    DatapointType.BUTTON: ("press_value",),
}
COMMON_DETAIL_FIELDS = ("entity_category", "enabled_default")


def _number(
    step: float | Literal["any"] = "any", minimum: float | None = None, maximum: float | None = None
) -> selector.Selector:
    config = selector.NumberSelectorConfig(step=step, mode=selector.NumberSelectorMode.BOX)
    if minimum is not None:
        config["min"] = minimum
    if maximum is not None:
        config["max"] = maximum
    return selector.NumberSelector(config)


def _choice(options: list[str], *, translation_key: str | None = None, custom: bool = False) -> selector.Selector:
    config = selector.SelectSelectorConfig(
        options=options,
        mode=selector.SelectSelectorMode.DROPDOWN,
        custom_value=custom,
        sort=custom,
    )
    if translation_key is not None:
        config["translation_key"] = translation_key
    return selector.SelectSelector(config)


def _device_classes(dp_type: DatapointType) -> list[str]:
    if dp_type is DatapointType.BINARY_SENSOR:
        return [str(item) for item in BinarySensorDeviceClass]
    if dp_type is DatapointType.NUMBER:
        return [str(item) for item in NumberDeviceClass]
    return [str(item) for item in SensorDeviceClass]


def _detail_selector(field: str, dp_type: DatapointType) -> selector.Selector:
    if field == "unit":
        return _choice([str(unit) for unit in COMMON_UNITS], custom=True)
    if field == "device_class":
        return _choice(_device_classes(dp_type), custom=True)
    if field == "state_class":
        return _choice([str(item) for item in SensorStateClass], translation_key="state_class")
    if field == "precision":
        return _number(1, 0, 6)
    if field in {"on_value", "off_value", "press_value"}:
        return _number(1)
    if field == "mode":
        return _choice(["auto", "box", "slider"], translation_key="number_mode")
    if field == "options":
        return selector.TextSelector(selector.TextSelectorConfig(multiline=True))
    if field == "entity_category":
        return _choice([str(item) for item in EntityCategory], translation_key="entity_category")
    if field == "enabled_default":
        return selector.BooleanSelector()
    return _number()


def get_settings_schema(defaults: Mapping[str, Any]) -> probatio.Schema:
    """
    Build the connection settings form.

    Returns:
        The probatio schema.

    """
    return probatio.Schema(
        {
            probatio.Required(
                CONF_AVAILABILITY_TIMEOUT,
                default=defaults.get(CONF_AVAILABILITY_TIMEOUT, DEFAULT_AVAILABILITY_TIMEOUT),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=1440, step=1, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX
                ),
            ),
            probatio.Required(
                CONF_READ_TIMEOUT,
                default=defaults.get(CONF_READ_TIMEOUT, DEFAULT_READ_TIMEOUT),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0.5, max=30, step=0.5, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
                ),
            ),
            probatio.Required(
                CONF_COMMAND_DELAY,
                default=defaults.get(CONF_COMMAND_DELAY, DEFAULT_COMMAND_DELAY),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=1000, step=1, unit_of_measurement="ms", mode=selector.NumberSelectorMode.BOX
                ),
            ),
        },
    )


def get_basics_schema(*, include_id: bool) -> probatio.Schema:
    """
    Build the first datapoint step: identity, parameter number and type.

    Args:
        include_id: Whether the ID can be entered; it is fixed once a datapoint exists, because the entity's
            unique ID is derived from it.

    Returns:
        The probatio schema.

    """
    fields: dict[Any, Any] = {}
    if include_id:
        fields[probatio.Required("id")] = selector.TextSelector()
    fields[probatio.Required("name")] = selector.TextSelector()
    fields[probatio.Required("param")] = _number(1, 0, 65535)
    fields[probatio.Required("type", default=str(DatapointType.SENSOR))] = _choice(
        [str(item) for item in DatapointType], translation_key="datapoint_type"
    )
    return probatio.Schema(fields)


def get_details_schema(dp_type: DatapointType) -> probatio.Schema:
    """
    Build the second datapoint step with the fields that matter for `dp_type`.

    Returns:
        The probatio schema.

    """
    fields: dict[Any, Any] = {}
    for field in (*DETAIL_FIELDS[dp_type], *COMMON_DETAIL_FIELDS):
        marker = probatio.Required if field in {"options", "enabled_default"} else probatio.Optional
        fields[marker(field)] = _detail_selector(field, dp_type)
    return probatio.Schema(fields)


def get_pick_schema(datapoints: list[Datapoint], *, multiple: bool) -> probatio.Schema:
    """
    Build a form that picks one datapoint (edit) or several (remove).

    Returns:
        The probatio schema.

    """
    options = [
        selector.SelectOptionDict(value=dp.id, label=f"{dp.name} ({dp.id}, GETPARAM{dp.param}, {dp.type})")
        for dp in datapoints
    ]
    return probatio.Schema(
        {
            probatio.Required("ids" if multiple else "id"): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options,
                    multiple=multiple,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                ),
            ),
        },
    )


def get_confirm_schema() -> probatio.Schema:
    """
    Build a single confirmation checkbox.

    Returns:
        The probatio schema.

    """
    return probatio.Schema({probatio.Required("confirm", default=False): selector.BooleanSelector()})


__all__ = [
    "COMMON_DETAIL_FIELDS",
    "DETAIL_FIELDS",
    "get_basics_schema",
    "get_confirm_schema",
    "get_details_schema",
    "get_pick_schema",
    "get_settings_schema",
]
