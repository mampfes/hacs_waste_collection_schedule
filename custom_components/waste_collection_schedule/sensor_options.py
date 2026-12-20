"""Native options forms over the shared sensor record and manager."""

from copy import deepcopy
from importlib import import_module

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import OptionsFlow
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TimeSelector,
)

from . import const
from .config_flow import (
    get_customize_schema,
    normalize_customize_input,
    waste_type_mode_fields,
)
from .const import DOMAIN
from .default_sensors import catalogue
from .sensor_model import (
    DATE_FORMATS,
    DETAILS_FORMATS,
    KINDS,
    LANGUAGES,
    STATE_FORMATS,
    SensorConfig,
)
from .waste_collection_schedule.source_shell import (
    default_ignore_duplicates,
    source_supports_show_original_label,
)
from .waste_collection_schedule.waste_type_modes import (
    STANDARD,
    apply_waste_type_modes,
    waste_type_mode,
)


def choices(values, *, multiple=False, custom_value=False):
    sets = {
        "state_format": STATE_FORMATS,
        "date_format": DATE_FORMATS,
        "details_format": DETAILS_FORMATS,
        "language": LANGUAGES,
        "kind": KINDS,
    }
    translation_key = next(
        (key for key, options in sets.items() if tuple(values) == options), "action"
    )
    return SelectSelector(
        SelectSelectorConfig(
            options=list(values),
            mode=SelectSelectorMode.LIST
            if multiple and not custom_value
            else SelectSelectorMode.DROPDOWN,
            multiple=multiple,
            custom_value=custom_value,
            translation_key=translation_key,
        )
    )


def _merge_fields(before, draft, current):
    """Keep newer fields unless this form changed or cleared them."""
    result = dict(current)
    missing = object()
    for key in before.keys() | draft.keys():
        if before.get(key, missing) == draft.get(key, missing):
            continue
        if key in draft:
            result[key] = draft[key]
        else:
            result.pop(key, None)
    return result


class SensorOptionsFlow(OptionsFlow):
    def __init__(self, entry):
        self._entry = entry
        self._base_options = deepcopy(dict(entry.options))

    def _finish_sensor_options(self):
        """Apply this form's delta to current records, preserving newer edits."""
        before = {r["id"]: r for r in self._base_options.get("sensors", [])}
        draft = {r["id"]: r for r in self._records}
        current = {r["id"]: dict(r) for r in self._entry.options.get("sensors", [])}
        editing = getattr(self, "_editing", {})
        if editing.get("id") in before and editing["id"] not in current:
            return self.async_abort(reason="sensor_removed")
        for sensor_id in before.keys() - draft.keys():
            current.pop(sensor_id, None)
        for sensor_id, record in draft.items():
            if sensor_id not in before:
                current.setdefault(sensor_id, record)
            elif sensor_id in current:
                current[sensor_id].update(
                    {
                        key: value
                        for key, value in record.items()
                        if value != before[sensor_id].get(key)
                        or (
                            sensor_id == getattr(self, "_reset_id", None)
                            and key != "enabled"
                        )
                    }
                )
        options = {**self._entry.options, "sensors": list(current.values())}
        for key in ("device_controls", "auto_add_types"):
            value = self._pending_options[key]
            if value != self._base_options.get(key, False):
                options[key] = value
        return self.async_create_entry(data=options)

    @property
    def manager(self):
        coordinator = self.hass.data.get(DOMAIN, {}).get(self._entry.entry_id)
        return getattr(coordinator, "sensor_manager", None)

    @property
    def type_labels(self):
        if self.manager:
            return self.manager.type_labels
        from waste_collection_schedule.waste_types import ALL_TYPES, display_name

        known = {wt.id: display_name(wt, self.hass.config.language) for wt in ALL_TYPES}
        customizations = self._entry.options.get("customize", {})
        return {
            key: customizations.get(key, {}).get("alias") or known.get(key, key)
            for record in self._entry.options.get("sensors", [])
            for key in record["types"]
        }

    @property
    def raw_labels(self):
        return self.manager.coordinator.shell.raw_labels if self.manager else []

    @property
    def catalogue(self):
        return self.manager.catalogue if self.manager else catalogue(self.type_labels)

    async def async_step_init(self, user_input=None):
        from homeassistant.helpers.translation import async_get_translations

        formats = await self.hass.async_add_executor_job(
            import_module, f"{__package__}.sensor_format"
        )
        await formats.async_prepare_formats(self.hass)
        self._translations = await async_get_translations(
            self.hass, self.hass.config.language, "selector", {DOMAIN}
        )
        return self.async_show_menu(
            step_id="init", menu_options=["source_settings", "sensors", "waste_types"]
        )

    def _label(self, selector, key, fallback):
        return getattr(self, "_translations", {}).get(
            f"component.{DOMAIN}.selector.{selector}.options.{key}", fallback
        )

    async def async_step_source_settings(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                cv.time(user_input["fetch_time"])
                cv.time(user_input["day_switch_time"])
                options = {**self._entry.options, **user_input}
                if not user_input.get("calendar_title"):
                    options.pop("calendar_title", None)
                return self.async_create_entry(data=options)
            except vol.Invalid:
                errors["base"] = "time_format"
        options = self._entry.options
        source_name = self._entry.data["name"]
        schema = {
            vol.Optional(
                "calendar_title",
                description={"suggested_value": options.get("calendar_title")},
            ): str,
            vol.Required(
                "separator",
                default=options.get("separator", const.CONF_SEPARATOR_DEFAULT),
            ): str,
            vol.Required(
                "fetch_time",
                default=options.get("fetch_time", const.CONF_FETCH_TIME_DEFAULT),
            ): TimeSelector(),
            vol.Required(
                "day_switch_time",
                default=options.get(
                    "day_switch_time", const.CONF_DAY_SWITCH_TIME_DEFAULT
                ),
            ): TimeSelector(),
            vol.Required(
                "fetch_interval_days",
                default=options.get(
                    "fetch_interval_days", const.CONF_FETCH_INTERVAL_DAYS_DEFAULT
                ),
            ): vol.All(int, vol.Range(min=1)),
            vol.Required(
                "random_fetch_time_offset",
                default=options.get(
                    "random_fetch_time_offset",
                    const.CONF_RANDOM_FETCH_TIME_OFFSET_DEFAULT,
                ),
            ): vol.All(int, vol.Range(min=0)),
            vol.Required(
                "day_offset",
                default=options.get("day_offset", const.CONF_DAY_OFFSET_DEFAULT),
            ): int,
            vol.Required(
                "ignore_duplicates",
                default=options.get(
                    "ignore_duplicates", default_ignore_duplicates(source_name)
                ),
            ): bool,
        }
        if source_supports_show_original_label(source_name):
            schema[
                vol.Required(
                    "show_original_label",
                    default=options.get(
                        "show_original_label", const.CONF_SHOW_ORIGINAL_LABEL_DEFAULT
                    ),
                )
            ] = bool
        return self.async_show_form(
            step_id="source_settings", data_schema=vol.Schema(schema), errors=errors
        )

    async def async_step_sensors(self, user_input=None):
        self._records = deepcopy(self._base_options.get("sensors", []))
        offered = self.catalogue
        for record in self._records:
            if record["origin"] != "custom":
                offered.setdefault(record["origin"], record)
        if user_input is not None:
            enabled = set(user_input.get("predefined", []))
            for record in self._records:
                if record["origin"] != "custom":
                    record["enabled"] = record["origin"] in enabled
            present = {r["origin"] for r in self._records}
            self._records.extend(deepcopy(offered[key]) for key in enabled - present)
            self._pending_options = {
                **self._entry.options,
                "sensors": self._records,
                "device_controls": user_input.get("device_controls", False),
                "auto_add_types": user_input.get("auto_add_types", False),
            }
            selection = user_input.get("edit_sensor")
            if selection:
                self._editing = next(
                    (r for r in self._records if r["id"] == selection), None
                )
                if self._editing is None:
                    self._editing = SensorConfig(
                        name="", state_format="relative", language="auto"
                    ).__dict__.copy()
                return await self.async_step_edit_sensor()
            return self._finish_sensor_options()
        schema = {
            vol.Optional(
                "predefined",
                default=[
                    r["origin"]
                    for r in self._records
                    if r["origin"] != "custom" and r["enabled"]
                ],
            ): choices(
                [{"value": key, "label": r["name"]} for key, r in offered.items()],
                multiple=True,
            ),
            vol.Optional("edit_sensor"): choices(
                [{"value": r["id"], "label": r["name"]} for r in self._records]
                + [
                    {
                        "value": "add_custom",
                        "label": self._label(
                            "action", "add_custom", "Add custom sensor"
                        ),
                    }
                ]
            ),
            vol.Optional(
                "device_controls",
                default=self._entry.options.get("device_controls", False),
            ): bool,
            vol.Optional(
                "auto_add_types",
                default=self._entry.options.get("auto_add_types", False),
            ): bool,
        }
        return self.async_show_form(step_id="sensors", data_schema=vol.Schema(schema))

    def _filter_choices(self):
        labels = {key: f"{label} ({key})" for key, label in self.type_labels.items()}
        labels.update({label: label for label in self.raw_labels})
        for record in self._entry.options.get("sensors", []):
            for label in (*record["types"], *record["exclude_types"]):
                labels.setdefault(label, label)
        return [{"value": key, "label": label} for key, label in labels.items()]

    def _format_choices(self, record, *, date_only=False):
        from datetime import timedelta
        from types import SimpleNamespace

        from homeassistant.util import dt as dt_util

        from .sensor_format import language_for, render_date, render_state

        language = language_for(record["language"], self.hass.config.language)
        labels = [self.type_labels.get(t, t) for t in record["types"]] or list(
            self.type_labels.values()
        )
        example = SimpleNamespace(
            date=dt_util.now().date() + timedelta(days=3), daysTo=3, types=labels[:2]
        )
        if date_only:
            options = [
                {"value": style, "label": render_date(example.date, style, language)}
                for style in DATE_FORMATS
            ]
        else:
            options = [
                {
                    "value": style,
                    "label": self._label("state_format", "custom", "Custom template")
                    if style == "custom"
                    else str(
                        render_state(
                            example,
                            style,
                            record["date_format"],
                            language,
                            self._entry.options.get("separator", ", "),
                        )
                    ),
                }
                for style in STATE_FORMATS
            ]
        return SelectSelector(
            SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
        )

    async def async_step_edit_sensor(self, user_input=None):
        record = self._editing
        custom = record["origin"] == "custom"
        errors = {}
        if user_input is not None:
            user_input = dict(user_input)
            action = user_input.pop("action", "save")
            advanced = user_input.pop("advanced", False)
            if action == "delete" and custom:
                self._records[:] = [r for r in self._records if r["id"] != record["id"]]
                return self._finish_sensor_options()
            if action == "duplicate":
                duplicate = {
                    **record,
                    "id": SensorConfig(name=record["name"]).id,
                    "origin": "custom",
                    "name": record["name"] + " copy",
                }
                self._editing = duplicate
                return self._save_sensor()
            if action == "reset" and not custom:
                default = self.catalogue.get(record["origin"])
                if default:
                    self._reset_id = record["id"]
                    self._editing = {**default, "enabled": record["enabled"]}
                    return self._save_sensor()
            try:
                if not custom:
                    user_input.pop("types", None)
                    user_input.pop("kind", None)
                if record["kind"] != "last_update":
                    for key in ("count", "leadtime"):
                        user_input[key] = user_input.get(key)
                if (
                    user_input.get("state_format", "custom") != "custom"
                    and user_input.get("state_format") != record["state_format"]
                ):
                    user_input["value_template"] = None
                if (
                    user_input.get("date_format", record["date_format"])
                    != record["date_format"]
                ):
                    user_input["date_template"] = None
                self._editing = SensorConfig.from_dict(
                    {**record, **user_input}
                ).as_dict()
                if advanced or (
                    self._editing["state_format"] == "custom"
                    and not self._editing["value_template"]
                ):
                    return await self.async_step_sensor_advanced()
                return self._save_sensor()
            except vol.Invalid:
                errors["base"] = "invalid_sensor"
        schema = {
            vol.Required("name", default=record["name"]): cv.string,
            vol.Required("enabled", default=record["enabled"]): bool,
            vol.Required(
                "state_format", default=record["state_format"]
            ): self._format_choices(record),
            vol.Required("language", default=record["language"]): choices(LANGUAGES),
            vol.Required(
                "date_format", default=record["date_format"]
            ): self._format_choices(record, date_only=True),
            vol.Required("details_format", default=record["details_format"]): choices(
                DETAILS_FORMATS
            ),
            vol.Optional(
                "count", description={"suggested_value": record["count"]}
            ): vol.All(int, vol.Range(min=1)),
            vol.Optional(
                "leadtime", description={"suggested_value": record["leadtime"]}
            ): vol.All(int, vol.Range(min=0)),
            vol.Required("unique_types", default=record["unique_types"]): bool,
            vol.Optional(
                "exclude_types", default=record["exclude_types"]
            ): SelectSelector(
                SelectSelectorConfig(
                    options=self._filter_choices(),
                    multiple=True,
                    custom_value=True,
                )
            ),
            vol.Optional("advanced", default=False): bool,
            vol.Optional("action", default="save"): choices(
                ["save", "delete"] if custom else ["save", "reset", "duplicate"]
            ),
        }
        if custom:
            schema[vol.Optional("types", default=record["types"])] = SelectSelector(
                SelectSelectorConfig(
                    options=self._filter_choices(),
                    multiple=True,
                    custom_value=True,
                )
            )
            schema[vol.Required("kind", default=record["kind"])] = choices(KINDS)
        if record["kind"] == "last_update":
            schema = {
                key: value
                for key, value in schema.items()
                if str(key) in ("name", "enabled", "kind", "action")
            }
        elif record["kind"] == "days_to":
            schema = {
                key: value
                for key, value in schema.items()
                if str(key) != "state_format"
            }
        return self.async_show_form(
            step_id="edit_sensor", data_schema=vol.Schema(schema), errors=errors
        )

    async def async_step_sensor_advanced(self, user_input=None):
        from .waste_collection_schedule.colors import validate_color

        record = self._editing
        errors = {}
        if user_input is not None:
            try:
                patch = dict(user_input)
                for key in ("value_template", "date_template"):
                    patch[key] = patch.get(key) or None
                    if patch[key]:
                        cv.template(patch[key])
                patch["color"] = (
                    validate_color(patch["color"]) if patch.get("color") else None
                )
                if patch["value_template"]:
                    patch["state_format"] = "custom"
                elif record["state_format"] == "custom":
                    patch["state_format"] = "types_in_days"
                self._editing = SensorConfig.from_dict({**record, **patch}).as_dict()
                return self._save_sensor()
            except (vol.Invalid, ValueError):
                errors["base"] = "invalid_sensor"
        return self.async_show_form(
            step_id="sensor_advanced",
            data_schema=vol.Schema(
                {
                    vol.Required("event_index", default=record["event_index"]): vol.All(
                        int, vol.Range(min=0)
                    ),
                    vol.Optional(
                        "value_template",
                        description={"suggested_value": record["value_template"] or ""},
                    ): str,
                    vol.Optional(
                        "date_template",
                        description={"suggested_value": record["date_template"] or ""},
                    ): str,
                    vol.Optional(
                        "color", description={"suggested_value": record["color"] or ""}
                    ): str,
                }
            ),
            errors=errors,
        )

    def _save_sensor(self):
        record = self._editing
        self._records[:] = [
            record if r["id"] == record["id"] else r for r in self._records
        ]
        if not any(r["id"] == record["id"] for r in self._records):
            self._records.append(record)
        return self._finish_sensor_options()

    async def _declared_waste_types(self):
        from .waste_collection_schedule.waste_types import display_name

        if self.manager:
            shell = self.manager.coordinator.shell
            types = shell.selectable_waste_types
            self._calendar_palette = shell.calendar_colors
        else:
            module = await self.hass.async_add_executor_job(
                import_module,
                f"waste_collection_schedule.source.{self._entry.data['name']}",
            )
            palette = getattr(module.Source, "CALENDAR_COLORS", {})
            self._calendar_palette = dict(palette) if isinstance(palette, dict) else {}
            types = (
                getattr(module.Source, "WASTE_TYPES", ())
                if getattr(module.Source, "SELECT_WASTE_TYPES", False)
                else ()
            )
        return {
            wt.id: self._entry.options.get("customize", {}).get(wt.id, {}).get("alias")
            or display_name(wt, self.hass.config.language)
            for wt in types
        }

    async def async_step_waste_types(self, user_input=None):
        selectable = await self._declared_waste_types()
        current = self._entry.options.get("customize", {})
        if selectable:
            schema = vol.Schema(waste_type_mode_fields(selectable, current))
            if user_input is None:
                return self.async_show_form(
                    step_id="waste_types_modes", data_schema=schema
                )
            try:
                draft, edits = apply_waste_type_modes(selectable, current, user_input)
            except ValueError:
                return self.async_show_form(
                    step_id="waste_types_modes",
                    data_schema=self.add_suggested_values_to_schema(schema, user_input),
                    errors={"base": "invalid_waste_selection"},
                )
            self._options = deepcopy(dict(self._entry.options))
            self._options["customize"] = draft
            self._customize_base = deepcopy(current)
            self._customize_select = edits
            self._customize_select_idx = 0
            self._visibility_keys = set(selectable)
            self._visibility_changes = [
                key for key in selectable if draft.get(key) != current.get(key)
            ]
            self._mode_labels = selectable
            # Confirming this dedicated options dialog explicitly applies standard
            # calendar colors. Disabled types and ordinary reloads never do so.
            self._calendar_color_requests = {
                key
                for key in selectable
                if user_input.get(key, waste_type_mode(current.get(key, {})))
                == STANDARD
            }
            return await self.async_step_customize()
        labels = {**self.type_labels}
        labels.update({label: label for label in self.raw_labels})
        for key in current:
            labels.setdefault(key, key)
        if user_input is not None:
            self._options = deepcopy(dict(self._entry.options))
            self._customize_base = deepcopy(current)
            self._customize_select = list(dict.fromkeys(user_input.get("types", [])))
            self._customize_select_idx = 0
            self._visibility_keys = set()
            self._visibility_changes = []
            self._calendar_color_requests = set()
            return await self.async_step_customize()
        return self.async_show_form(
            step_id="waste_types",
            data_schema=vol.Schema(
                {
                    vol.Optional("types"): choices(
                        [{"value": k, "label": v} for k, v in labels.items()],
                        multiple=True,
                        custom_value=True,
                    ),
                }
            ),
        )

    async def async_step_waste_types_modes(self, user_input=None):
        return await self.async_step_waste_types(user_input)

    def _apply_calendar_color_requests(self, rules):
        """Apply explicit edits only once the entire options flow is confirmed."""
        from homeassistant.helpers import entity_registry as er

        from .calendar import WasteCollectionCalendar, calc_unique_calendar_id

        if not hasattr(WasteCollectionCalendar, "initial_color"):
            return  # HA minimum versions have no native calendar color options.
        palette = getattr(self, "_calendar_palette", {})
        registry = er.async_get(self.hass)
        for key in getattr(self, "_calendar_color_requests", set()):
            rule = rules.get(key, {})
            default = palette.get(key)
            if (
                not default
                or not rule.get("show", True)
                or not rule.get("use_dedicated_calendar", False)
            ):
                continue
            unique_id = calc_unique_calendar_id(None, key, base_id=self._entry.entry_id)
            entity_id = registry.async_get_entity_id("calendar", DOMAIN, unique_id)
            if entity_id is None:
                continue  # First registration uses the same initial color.
            entity = registry.async_get(entity_id)
            if entity is None or entity.config_entry_id != self._entry.entry_id:
                continue
            color = rule.get("color") or default
            options = dict(entity.options.get("calendar", {}))
            if options.get("color") != color:
                registry.async_update_entity_options(
                    entity_id, "calendar", {**options, "color": color}
                )

    async def async_step_customize(self, user_input=None):
        from .waste_collection_schedule.colors import validate_color

        if self._customize_select_idx >= len(self._customize_select):
            current = deepcopy(dict(self._entry.options.get("customize", {})))
            for key in dict.fromkeys(
                [*self._customize_select, *getattr(self, "_visibility_changes", [])]
            ):
                if key in self._options.get("customize", {}):
                    current[key] = _merge_fields(
                        self._customize_base.get(key, {}),
                        self._options["customize"][key],
                        current.get(key, {}),
                    )
                elif key in self._customize_select and key in self._customize_base:
                    current.pop(key, None)
            result = self.async_create_entry(
                data={**self._entry.options, "customize": current}
            )
            if getattr(self, "_calendar_color_requests", set()):
                self._apply_calendar_color_requests(current)
            return result
        key = self._customize_select[self._customize_select_idx]
        current = self._options.get("customize", {}).get(key, {})
        errors = {}
        if user_input is not None:
            values = normalize_customize_input(
                {k: v for k, v in user_input.items() if k != "delete"}
            )
            try:
                if values.get("color") and not user_input.get("delete"):
                    values["color"] = validate_color(values["color"])
                else:
                    values.pop("color", None)
            except ValueError:
                errors["base"] = "invalid_sensor"
            else:
                if (
                    key in getattr(self, "_visibility_keys", set())
                    and not user_input.get("delete")
                    and values.get("dedicated_calendar_title")
                    and not values.get(
                        "use_dedicated_calendar",
                        current.get("use_dedicated_calendar", True),
                    )
                ):
                    errors["dedicated_calendar_title"] = (
                        "dedicated_calendar_title_without_use_dedicated_calendar"
                    )
            if not errors:
                customizations = self._options.setdefault("customize", {})
                if key in getattr(self, "_visibility_keys", set()):
                    # Visibility belongs to the mode screen, even on reset.
                    values.pop("show", None)
                    if user_input.get("delete"):
                        values = {"use_dedicated_calendar": True}
                    else:
                        values.setdefault(
                            "use_dedicated_calendar",
                            current.get("use_dedicated_calendar", True),
                        )
                    if "show" in current:
                        values["show"] = current["show"]
                    # Confirming a nonempty explicit color (even the same saved
                    # value), clearing one, or resetting a type is a color edit.
                    if (
                        values.get("color")
                        or current.get("color")
                        or user_input.get("delete")
                    ):
                        self._calendar_color_requests.add(key)
                    customizations[key] = values
                elif user_input.get("delete"):
                    customizations.pop(key, None)
                else:
                    customizations[key] = values
                self._customize_select_idx += 1
                return await self.async_step_customize()
        schema = get_customize_schema(current if user_input is None else user_input)
        if key in getattr(self, "_visibility_keys", set()):
            schema.pop(vol.Optional("show"), None)
        schema[vol.Optional("delete", default=False)] = bool
        return self.async_show_form(
            step_id="customize",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={
                "type": getattr(self, "_mode_labels", {}).get(key, key),
                "index": str(self._customize_select_idx + 1),
                "total": str(len(self._customize_select)),
            },
        )
