"""Turn the strings stored for a datapoint into Home Assistant enums, ignoring values HA does not know."""

from enum import StrEnum

from custom_components.lohberger_stove.const import LOGGER


def to_enum[E: StrEnum](enum: type[E], value: str | None) -> E | None:
    """
    Convert a stored string to a member of `enum`.

    Returns:
        The member, or None when the value is empty or unknown (logged once per entity setup).

    """
    if not value:
        return None
    try:
        return enum(value)
    except ValueError:
        LOGGER.warning("Ignoring unknown %s %r", enum.__name__, value)
        return None
