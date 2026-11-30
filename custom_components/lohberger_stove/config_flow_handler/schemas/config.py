"""Config flow schemas for the user and reconfigure steps."""

from collections.abc import Mapping
from typing import Any

import probatio

from custom_components.lohberger_stove.const import DEFAULT_HOST, DEFAULT_PORT
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers import selector


def get_listen_schema(defaults: Mapping[str, Any] | None = None) -> probatio.Schema:
    """
    Build the schema for the address the stove connects to.

    Args:
        defaults: Previously submitted values, used to pre-fill the form.

    Returns:
        The probatio schema.

    """
    defaults = defaults or {}
    return probatio.Schema(
        {
            probatio.Required(CONF_HOST, default=defaults.get(CONF_HOST, DEFAULT_HOST)): selector.TextSelector(),
            probatio.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=65535, step=1, mode=selector.NumberSelectorMode.BOX),
            ),
        },
    )


__all__ = ["get_listen_schema"]
