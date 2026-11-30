"""Config flow for lohberger_stove — user setup and reconfigure."""

from typing import Any

from custom_components.lohberger_stove.const import (
    CONF_AVAILABILITY_TIMEOUT,
    CONF_COMMAND_DELAY,
    CONF_DATAPOINTS,
    CONF_READ_TIMEOUT,
    DEFAULT_AVAILABILITY_TIMEOUT,
    DEFAULT_COMMAND_DELAY,
    DEFAULT_READ_TIMEOUT,
    DOMAIN,
    LOGGER,
)
from custom_components.lohberger_stove.utils.defaults import DEFAULT_DATAPOINTS
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT

from .options_flow import LohbergerStoveOptionsFlow
from .schemas import get_listen_schema
from .validators import validate_listen_address

DEFAULT_TITLE = "Lohberger Pellet Stove"


class LohbergerStoveConfigFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """
    Handle the config flow for lohberger_stove.

    The stove reports no serial number over its protocol, so entries have no unique ID; the listening port is what
    keeps two entries apart.
    """

    VERSION = 1

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> LohbergerStoveOptionsFlow:
        """
        Return the options flow for this handler.

        Returns:
            The options flow instance.

        """
        return LohbergerStoveOptionsFlow()

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Ask where to listen for the stove.

        Returns:
            The form, or the created config entry.

        """
        errors: dict[str, str] = {}

        if user_input is not None:
            data = _normalise(user_input)
            self._async_abort_entries_match({CONF_PORT: data[CONF_PORT]})
            errors = await self._async_validate(data)
            if not errors:
                return self.async_create_entry(
                    title=DEFAULT_TITLE,
                    data=data,
                    options={
                        CONF_DATAPOINTS: DEFAULT_DATAPOINTS,
                        CONF_AVAILABILITY_TIMEOUT: DEFAULT_AVAILABILITY_TIMEOUT,
                        CONF_READ_TIMEOUT: DEFAULT_READ_TIMEOUT,
                        CONF_COMMAND_DELAY: DEFAULT_COMMAND_DELAY,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=get_listen_schema(user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Change the listening address of an existing entry.

        Returns:
            The form, or the abort that follows the entry update.

        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            data = _normalise(user_input)
            changed = data[CONF_HOST] != entry.data[CONF_HOST] or data[CONF_PORT] != entry.data[CONF_PORT]
            if data[CONF_PORT] != entry.data[CONF_PORT]:
                self._async_abort_entries_match({CONF_PORT: data[CONF_PORT]})
            # The entry's own server still holds its current port, so only a new address can be test-bound.
            if changed:
                errors = await self._async_validate(data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=data)

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(get_listen_schema(entry.data), entry.data),
            errors=errors,
        )

    async def _async_validate(self, data: dict[str, Any]) -> dict[str, str]:
        """
        Check that the address can be bound.

        Returns:
            An empty dict when it can, otherwise the errors for the form.

        """
        try:
            await validate_listen_address(data[CONF_HOST], data[CONF_PORT])
        except OSError as err:
            LOGGER.debug("Cannot listen on %s:%s: %s", data[CONF_HOST], data[CONF_PORT], err)
            return {"base": "cannot_listen"}
        except Exception:  # noqa: BLE001 - Anything unexpected still has to reach the form.
            LOGGER.exception("Unexpected exception")
            return {"base": "unknown"}
        return {}


def _normalise(user_input: dict[str, Any]) -> dict[str, Any]:
    return {CONF_HOST: str(user_input[CONF_HOST]).strip(), CONF_PORT: int(user_input[CONF_PORT])}


__all__ = ["LohbergerStoveConfigFlowHandler"]
