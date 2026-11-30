"""
Options flow for lohberger_stove: connection settings and the datapoint editor.

All changes collect in a working copy and are stored, followed by a reload, only when the user picks "Save and
close" in the menu. Closing the dialog any other way discards them.
"""

from typing import TYPE_CHECKING, Any

from custom_components.lohberger_stove.const import (
    CONF_AVAILABILITY_TIMEOUT,
    CONF_COMMAND_DELAY,
    CONF_DATAPOINTS,
    CONF_READ_TIMEOUT,
)
from custom_components.lohberger_stove.utils.datapoints import (
    Datapoint,
    DatapointError,
    DatapointType,
    format_select_options,
    load_datapoints,
)
from custom_components.lohberger_stove.utils.defaults import DEFAULT_DATAPOINTS
from homeassistant import config_entries

from .schemas import (
    COMMON_DETAIL_FIELDS,
    DETAIL_FIELDS,
    get_basics_schema,
    get_confirm_schema,
    get_details_schema,
    get_pick_schema,
    get_settings_schema,
)

SETTINGS_KEYS = (CONF_AVAILABILITY_TIMEOUT, CONF_READ_TIMEOUT, CONF_COMMAND_DELAY)


class LohbergerStoveOptionsFlow(config_entries.OptionsFlowWithReload):
    """Edit the datapoints and connection settings of a stove entry."""

    def __init__(self) -> None:
        """Start without a working copy; it is taken from the entry on the first step."""
        self._datapoints: list[Datapoint] | None = None
        self._settings: dict[str, Any] = {}
        self._draft: dict[str, Any] = {}
        self._editing: str | None = None
        self._changed = False

    @property
    def _working(self) -> list[Datapoint]:
        self._ensure_loaded()
        if TYPE_CHECKING:
            assert self._datapoints is not None
        return self._datapoints

    def _ensure_loaded(self) -> None:
        if self._datapoints is None:
            options = self.config_entry.options
            self._datapoints = load_datapoints(options.get(CONF_DATAPOINTS, []))
            self._settings = {key: options[key] for key in SETTINGS_KEYS if key in options}

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Show the menu.

        Returns:
            The menu.

        """
        menu = ["add_datapoint", "edit_datapoint", "remove_datapoint", "settings", "reset_defaults", "save"]
        if not self._working:
            menu = [item for item in menu if item not in {"edit_datapoint", "remove_datapoint"}]
        return self.async_show_menu(
            step_id="init",
            menu_options=menu,
            description_placeholders={
                "count": str(len(self._working)),
                "unsaved": "yes" if self._changed else "no",
            },
        )

    async def async_step_save(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Store the working copy; Home Assistant then reloads the entry.

        Returns:
            The stored options.

        """
        return self.async_create_entry(
            data={
                **self.config_entry.options,
                **self._settings,
                CONF_DATAPOINTS: [dp.to_dict() for dp in self._working],
            },
        )

    async def async_step_settings(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Edit timeouts and the delay between commands.

        Returns:
            The form, or the menu.

        """
        self._ensure_loaded()
        if user_input is not None:
            self._settings = {
                CONF_AVAILABILITY_TIMEOUT: int(user_input[CONF_AVAILABILITY_TIMEOUT]),
                CONF_READ_TIMEOUT: float(user_input[CONF_READ_TIMEOUT]),
                CONF_COMMAND_DELAY: int(user_input[CONF_COMMAND_DELAY]),
            }
            self._changed = True
            return await self.async_step_init()
        return self.async_show_form(step_id="settings", data_schema=get_settings_schema(self._settings))

    async def async_step_add_datapoint(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Collect ID, name, parameter and type of a new datapoint.

        Returns:
            The form, or the details step.

        """
        errors: dict[str, str] = {}
        if user_input is not None:
            dp_id = str(user_input["id"]).strip()
            if any(dp.id == dp_id for dp in self._working):
                errors["id"] = "duplicate_id"
            else:
                self._editing = None
                self._draft = {**user_input, "id": dp_id}
                errors = self._check_basics(self._draft)
                if not errors:
                    return await self.async_step_datapoint_details()
        return self.async_show_form(
            step_id="add_datapoint",
            data_schema=self.add_suggested_values_to_schema(get_basics_schema(include_id=True), user_input or {}),
            errors=errors,
        )

    async def async_step_edit_datapoint(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Pick the datapoint to edit.

        Returns:
            The form, or the basics step for that datapoint.

        """
        if user_input is not None:
            datapoint = next(dp for dp in self._working if dp.id == user_input["id"])
            self._editing = datapoint.id
            self._draft = datapoint.to_dict()
            if datapoint.options:
                self._draft["options"] = format_select_options(datapoint.options)
            return await self.async_step_datapoint_basics()
        return self.async_show_form(
            step_id="edit_datapoint",
            data_schema=get_pick_schema(self._working, multiple=False),
        )

    async def async_step_datapoint_basics(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Edit name, parameter and type of an existing datapoint; its ID stays fixed.

        Returns:
            The form, or the details step.

        """
        errors: dict[str, str] = {}
        if user_input is not None:
            self._draft.update(user_input)
            errors = self._check_basics(self._draft)
            if not errors:
                return await self.async_step_datapoint_details()
        return self.async_show_form(
            step_id="datapoint_basics",
            data_schema=self.add_suggested_values_to_schema(get_basics_schema(include_id=False), self._draft),
            errors=errors,
            description_placeholders={"id": self._draft.get("id", "")},
        )

    async def async_step_datapoint_details(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Edit the fields that matter for the datapoint's type, then store it in the working copy.

        Returns:
            The form, or the menu.

        """
        dp_type = DatapointType(self._draft["type"])
        errors: dict[str, str] = {}
        if user_input is not None:
            stored = {key: self._draft[key] for key in ("id", "name", "param", "type")}
            stored.update(
                {
                    field: user_input[field]
                    for field in (*DETAIL_FIELDS[dp_type], *COMMON_DETAIL_FIELDS)
                    if field in user_input and user_input[field] not in {None, ""}
                }
            )
            try:
                datapoint = Datapoint.from_dict(stored)
            except DatapointError as err:
                errors["base"] = str(err)
            else:
                self._store(datapoint)
                return await self.async_step_init()
            self._draft.update(user_input)

        suggested = {"enabled_default": True, **self._draft}
        return self.async_show_form(
            step_id="datapoint_details",
            data_schema=self.add_suggested_values_to_schema(get_details_schema(dp_type), suggested),
            errors=errors,
            description_placeholders={"name": str(self._draft.get("name", "")), "type": str(dp_type)},
        )

    async def async_step_remove_datapoint(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Remove one or more datapoints; their entities go away after saving.

        Returns:
            The form, or the menu.

        """
        if user_input is not None:
            remove = set(user_input["ids"])
            self._datapoints = [dp for dp in self._working if dp.id not in remove]
            self._changed = self._changed or bool(remove)
            return await self.async_step_init()
        return self.async_show_form(
            step_id="remove_datapoint",
            data_schema=get_pick_schema(self._working, multiple=True),
        )

    async def async_step_reset_defaults(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """
        Replace every datapoint with the built-in defaults.

        Returns:
            The form, or the menu.

        """
        if user_input is not None:
            if user_input["confirm"]:
                self._datapoints = load_datapoints(DEFAULT_DATAPOINTS)
                self._changed = True
            return await self.async_step_init()
        return self.async_show_form(step_id="reset_defaults", data_schema=get_confirm_schema())

    def _check_basics(self, draft: dict[str, Any]) -> dict[str, str]:
        """
        Validate ID, name and parameter before the details step.

        Returns:
            The errors for the form, empty when everything is fine.

        """
        try:
            Datapoint(
                id=str(draft["id"]),
                name=str(draft["name"]),
                param=int(draft["param"]),
                type=DatapointType(draft["type"]),
                options={0: "-"},
                on_value=1,
                off_value=0,
            ).validate()
        except DatapointError as err:
            field = {"invalid_id": "id", "invalid_param": "param"}.get(str(err), "base")
            return {field: str(err)}
        except KeyError, TypeError, ValueError:
            return {"base": "invalid_datapoint"}
        return {}

    def _store(self, datapoint: Datapoint) -> None:
        working = self._working
        if self._editing is None:
            working.append(datapoint)
        else:
            self._datapoints = [datapoint if dp.id == self._editing else dp for dp in working]
        self._editing = None
        self._draft = {}
        self._changed = True


__all__ = ["LohbergerStoveOptionsFlow"]
