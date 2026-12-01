"""
Datapoint model: one value the stove exposes through GETPARAM / SETPARAM.

Datapoints live in the config entry's options as plain dicts, so the user can edit them in the options flow.
"""

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from enum import StrEnum
import re
from typing import Any

from custom_components.lohberger_stove.const import LOGGER, WRITABLE_PARAMS
from homeassistant.const import Platform

ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

type RawValue = int | float | str


class DatapointType(StrEnum):
    """Which kind of entity a datapoint becomes."""

    BINARY_SENSOR = "binary_sensor"
    BUTTON = "button"
    NUMBER = "number"
    SELECT = "select"
    SENSOR = "sensor"
    SWITCH = "switch"

    @property
    def platform(self) -> Platform:
        """Return the Home Assistant platform for this type."""
        return Platform(self.value)

    @property
    def writable(self) -> bool:
        """Return whether entities of this type send SETPARAM commands."""
        return self in {DatapointType.BUTTON, DatapointType.NUMBER, DatapointType.SELECT, DatapointType.SWITCH}

    @property
    def readable(self) -> bool:
        """Return whether the value of this type is read with GETPARAM."""
        return self is not DatapointType.BUTTON


class DatapointError(ValueError):
    """A datapoint definition is invalid; the message is a translation key for the options flow."""


@dataclass(frozen=True, kw_only=True, slots=True)
class Datapoint:
    """One configured datapoint."""

    id: str
    name: str
    param: int
    type: DatapointType = DatapointType.SENSOR
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    entity_category: str | None = None
    enabled_default: bool = True
    # Value shown in HA = raw value / scale, rounded to precision decimals.
    scale: float = 1.0
    precision: int | None = None
    # binary_sensor / switch
    on_value: int = 1
    off_value: int = 0
    # number
    min_value: float = 0.0
    max_value: float = 100.0
    step: float = 1.0
    mode: str = "auto"
    # select: raw value -> label
    options: dict[int, str] = field(default_factory=dict)
    # button
    press_value: int = 1

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Datapoint:
        """
        Build a datapoint from its stored form.

        Returns:
            The datapoint.

        Raises:
            DatapointError: If a field is missing or invalid.

        """
        try:
            dp_type = DatapointType(data.get("type", DatapointType.SENSOR))
            options = data.get("options") or {}
            if isinstance(options, str):
                options = parse_select_options(options)
            datapoint = cls(
                id=str(data["id"]),
                name=str(data.get("name") or data["id"]),
                param=int(data["param"]),
                type=dp_type,
                unit=data.get("unit") or None,
                device_class=data.get("device_class") or None,
                state_class=data.get("state_class") or None,
                entity_category=data.get("entity_category") or None,
                enabled_default=bool(data.get("enabled_default", True)),
                scale=float(data.get("scale", 1.0)),
                precision=None if data.get("precision") is None else int(data["precision"]),
                on_value=int(data.get("on_value", 1)),
                off_value=int(data.get("off_value", 0)),
                min_value=float(data.get("min_value", 0.0)),
                max_value=float(data.get("max_value", 100.0)),
                step=float(data.get("step", 1.0)),
                mode=str(data.get("mode", "auto")),
                options={int(raw): str(label) for raw, label in options.items()},
                press_value=int(data.get("press_value", 1)),
            )
        except (KeyError, TypeError, ValueError) as err:
            if isinstance(err, DatapointError):
                raise
            raise DatapointError("invalid_datapoint") from err
        datapoint.validate()
        return datapoint

    def validate(self) -> None:
        """
        Check the field combination.

        Raises:
            DatapointError: With the translation key of the first problem found.

        """
        self.validate_basics()
        if self.scale == 0:
            raise DatapointError("invalid_scale")
        if self.precision is not None and not 0 <= self.precision <= 6:
            raise DatapointError("invalid_precision")
        if self.type in {DatapointType.BINARY_SENSOR, DatapointType.SWITCH} and self.on_value == self.off_value:
            raise DatapointError("on_equals_off")
        if self.type is DatapointType.NUMBER and (self.min_value >= self.max_value or self.step <= 0):
            raise DatapointError("invalid_range")
        if self.type is DatapointType.SELECT and not self.options:
            raise DatapointError("invalid_options")
        if self.type is DatapointType.NUMBER and self.allowed_number_range() is None:
            raise DatapointError("write_value_not_allowed")
        if not all(is_write_allowed(self.param, value) for value in self.write_values()):
            raise DatapointError("write_value_not_allowed")

    def validate_basics(self) -> None:
        """
        Check ID, parameter and whether the type may write to that parameter.

        Raises:
            DatapointError: With the translation key of the first problem found.

        """
        if not ID_PATTERN.match(self.id):
            raise DatapointError("invalid_id")
        if self.param < 0:
            raise DatapointError("invalid_param")
        if self.type.writable and self.param not in WRITABLE_PARAMS:
            raise DatapointError("param_read_only")

    def write_values(self) -> list[int]:
        """
        Return every raw value this datapoint can send, or the bounds of its range for a number.

        Returns:
            The raw values; empty for read-only types.

        """
        match self.type:
            case DatapointType.SWITCH:
                return [self.on_value, self.off_value]
            case DatapointType.NUMBER:
                bounds = self.allowed_number_range()
                return [] if bounds is None else [self.number_to_raw(bound) for bound in bounds]
            case DatapointType.SELECT:
                return list(self.options)
            case DatapointType.BUTTON:
                return [self.press_value]
            case _:
                return []

    def allowed_number_range(self) -> tuple[float, float] | None:
        """
        Return the part of the configured number range the write allowlist permits, in HA units.

        A stored range wider than the allowlist keeps working and is narrowed to it.

        Returns:
            The lowest and highest value that may be set, or None when no range of values is left.

        """
        limits = WRITABLE_PARAMS.get(self.param)
        if limits is None or self.scale == 0:
            return None
        low, high = sorted(limit / self.scale for limit in limits)
        low, high = max(self.min_value, low), min(self.max_value, high)
        return (low, high) if low < high else None

    def to_dict(self) -> dict[str, Any]:
        """
        Return the stored form, leaving out fields that equal their default.

        Returns:
            A JSON-serialisable dict.

        """
        defaults = _DEFAULTS
        result: dict[str, Any] = {
            name: value
            for name, value in asdict(self).items()
            if name in {"id", "name", "param", "type"} or value != defaults.get(name)
        }
        result["type"] = str(self.type)
        if "options" in result:
            result["options"] = {str(raw): label for raw, label in self.options.items()}
        return result

    def raw_to_number(self, raw: RawValue | None) -> float | int | None:
        """
        Convert a raw stove value to the number shown in HA.

        Returns:
            The scaled value, or None when the raw value is not numeric.

        """
        if raw is None or isinstance(raw, str):
            return None
        value = raw / self.scale if self.scale != 1 else raw
        if self.precision is not None:
            value = round(value, self.precision)
            return int(value) if self.precision == 0 else value
        return value

    def number_to_raw(self, value: float) -> int:
        """
        Convert a value set in HA to the integer sent with SETPARAM.

        Returns:
            The raw value.

        """
        return round(value * self.scale)


def is_write_allowed(param: int, value: int) -> bool:
    """
    Check a write against the fixed allowlist of writable parameters and values.

    Returns:
        Whether `SETPARAM<param>=<value>` may be sent.

    """
    limits = WRITABLE_PARAMS.get(param)
    return limits is not None and limits[0] <= value <= limits[1]


def parse_select_options(text: str) -> dict[int, str]:
    """
    Parse select options written as `raw=Label`, one per line or comma separated.

    Returns:
        The mapping from raw value to label.

    Raises:
        DatapointError: If an entry is malformed or a label repeats.

    """
    result: dict[int, str] = {}
    for chunk in re.split(r"[\n,]", text):
        entry = chunk.strip()
        if not entry:
            continue
        raw, sep, label = entry.partition("=")
        if not sep or not label.strip():
            raise DatapointError("invalid_options")
        try:
            result[int(raw.strip())] = label.strip()
        except ValueError as err:
            raise DatapointError("invalid_options") from err
    if len(set(result.values())) != len(result):
        raise DatapointError("invalid_options")
    return result


def format_select_options(options: Mapping[int, str]) -> str:
    """
    Format select options for the options-flow text field.

    Returns:
        One `raw=Label` per line.

    """
    return "\n".join(f"{raw}={label}" for raw, label in options.items())


def load_datapoints(stored: Iterable[Mapping[str, Any]]) -> list[Datapoint]:
    """
    Turn stored datapoints into objects, dropping invalid ones and duplicate IDs.

    Returns:
        The valid datapoints in stored order.

    """
    result: list[Datapoint] = []
    seen: set[str] = set()
    for item in stored:
        try:
            datapoint = Datapoint.from_dict(item)
        except DatapointError as err:
            LOGGER.warning("Ignoring invalid datapoint %s: %s", item.get("id"), err)
            continue
        if datapoint.id in seen:
            LOGGER.warning("Ignoring duplicate datapoint ID %s", datapoint.id)
            continue
        seen.add(datapoint.id)
        result.append(datapoint)
    return result


def parse_raw_value(reply: str) -> RawValue:
    """
    Convert a stove reply to int, float or, failing both, the stripped text.

    Returns:
        The parsed value.

    """
    text = reply.strip()
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


_DEFAULTS: dict[str, Any] = asdict(Datapoint(id="_", name="_", param=0))
