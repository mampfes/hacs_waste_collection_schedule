"""Native options forms over the shared sensor record and manager."""

from copy import deepcopy
from importlib import import_module

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import OptionsFlow
from homeassistant.helpers.selector import (
    ColorRGBSelector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TimeSelector,
)

from . import const
from .config_flow import get_customize_schema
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
from .waste_collection_schedule.colors import validate_color
from .waste_collection_schedule.source_shell import (
    _load_source_class,
    default_ignore_duplicates,
    source_supports_show_original_label,
)
from .waste_type_overview import KEEP, MODES, apply_modes, overview_rows

RESETTABLE_CUSTOMIZE_FIELDS = (
    "alias",
    "icon",
    "picture",
    "color",
    "dedicated_calendar_title",
    "day_offset",
)


def _customize_color_to_hex(value):
    """Convert a picker RGB value to the unchanged stored HEX format."""
    if isinstance(value, (list, tuple)):
        if len(value) != 3 or any(
            type(channel) is not int or not 0 <= channel <= 255 for channel in value
        ):
            raise ValueError("Invalid RGB color")
        return "#" + "".join(f"{channel:02X}" for channel in value)
    return validate_color(value)


def _customize_color_to_rgb(value):
    """Prefill valid stored or submitted colors, but never invent an override."""
    try:
        color = _customize_color_to_hex(value)
    except ValueError:
        return None
    return [int(color[index : index + 2], 16) for index in (1, 3, 5)]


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

    async def async_step_waste_types(self, user_input=None):
        from waste_collection_schedule.waste_types import ALL_TYPES, display_name

        if user_input is None or not hasattr(self, "_overview_rows"):
            self._options = deepcopy(dict(self._entry.options))
            self._customize_base = deepcopy(self._options.get("customize", {}))
            shell = self.manager.coordinator.shell if self.manager else None
            candidates = shell.type_candidates if shell else {}
            if shell:
                source_cls = type(shell._source)
            else:
                source_cls, _ = await self.hass.async_add_executor_job(
                    _load_source_class, self._entry.data["name"]
                )
            language = shell.display_language if shell else self.hass.config.language
            known = {wt.id: display_name(wt, language) for wt in ALL_TYPES}
            labels = {
                wt.id: display_name(wt, language)
                for wt in (getattr(source_cls, "WASTE_TYPES", None) or [])
            }
            for key, groups in candidates.items():
                if not groups:
                    continue
                first = min(groups)
                labels.setdefault(
                    key, known.get(key, first[1] if len(first) > 1 else key)
                )
            # Retained sensor types also give the offline editor a useful
            # catalogue before the first successful fetch.
            for key, label in self.type_labels.items():
                if key.startswith("legacy_"):
                    raw = key.removeprefix("legacy_").strip()
                    labels.setdefault(raw, raw)
                else:
                    labels.setdefault(key, known.get(key, label))
            rows = overview_rows(labels, candidates, self._customize_base)
            self._overview_rows = {}
            for key, (label, target, default) in rows.items():
                field = label
                if field == "types" or field in self._overview_rows:
                    field = f"{label} ({key})"
                while field in self._overview_rows:
                    field += " "
                self._overview_rows[field] = (label, target, default)

        errors = {}
        if user_input is not None:
            try:
                draft, changed, edits = apply_modes(
                    self._overview_rows, self._customize_base, user_input
                )
            except ValueError:
                errors["base"] = "invalid_waste_type_mode"
            else:
                advanced = user_input.get("types", [])
                if advanced and (changed or edits):
                    errors["base"] = "waste_type_selection_conflict"
                else:
                    self._options["customize"] = draft
                    self._customize_changes = changed
                    self._customize_select = advanced or edits
                    self._customize_select_idx = 0
                    return await self.async_step_customize()

        schema = {}
        for field, (_, target, default) in self._overview_rows.items():
            modes = (KEEP,) if target is None else MODES
            selected = (user_input or {}).get(field, default)
            schema[
                vol.Optional(field, default=selected if selected in modes else default)
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=list(modes),
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key="waste_type_mode",
                )
            )
        schema[vol.Optional("types", default=(user_input or {}).get("types", []))] = (
            choices(
                [
                    {"value": key, "label": key}
                    for key in dict.fromkeys([*self._customize_base, *self.raw_labels])
                ],
                multiple=True,
                custom_value=True,
            )
        )
        return self.async_show_form(
            step_id="waste_types",
            data_schema=vol.Schema(schema),
            errors=errors,
        )

    async def async_step_customize(self, user_input=None):
        if self._customize_select_idx >= len(self._customize_select):
            current = deepcopy(dict(self._entry.options.get("customize", {})))
            for key in dict.fromkeys(
                [*getattr(self, "_customize_changes", []), *self._customize_select]
            ):
                if key in self._options.get("customize", {}):
                    current[key] = _merge_fields(
                        self._customize_base.get(key, {}),
                        self._options["customize"][key],
                        current.get(key, {}),
                    )
                else:
                    current.pop(key, None)
            return self.async_create_entry(
                data={**self._entry.options, "customize": current}
            )
        key = self._customize_select[self._customize_select_idx]
        current = self._options.get("customize", {}).get(key, {})
        errors = {}
        if user_input is not None:
            reset_fields = user_input.get("reset_fields", [])
            # The form submits every filled-in field, so an omitted one was
            # cleared by the user, whether or not a reset is selected as well.
            values = {
                k: v
                for k, v in user_input.items()
                if k not in ("delete", "reset_fields")
            }
            try:
                if not set(reset_fields).issubset(RESETTABLE_CUSTOMIZE_FIELDS):
                    raise ValueError("Invalid customization reset field")
                for field in reset_fields:
                    values.pop(field, None)
                if values.get("color") not in (None, "") and not user_input.get(
                    "delete"
                ):
                    values["color"] = _customize_color_to_hex(values["color"])
                else:
                    values.pop("color", None)
            except ValueError:
                errors["base"] = "invalid_sensor"
            else:
                customizations = self._options.setdefault("customize", {})
                if user_input.get("delete"):
                    customizations.pop(key, None)
                else:
                    customizations[key] = values
                self._customize_select_idx += 1
                return await self.async_step_customize()
        suggested = current if user_input is None else user_input
        rgb = _customize_color_to_rgb(suggested.get("color"))
        # Restrict the picker to the existing options flow. Initial setup and
        # sensor-level color editing keep their existing text input for now.
        schema = {}
        for marker, selector in get_customize_schema(suggested).items():
            if str(marker) == "color":
                marker = vol.Optional(
                    "color",
                    description={"suggested_value": rgb} if rgb is not None else None,
                )
                selector = ColorRGBSelector()
            schema[marker] = selector
        selected_resets = [
            field
            for field in (user_input or {}).get("reset_fields", [])
            if field in RESETTABLE_CUSTOMIZE_FIELDS
        ]
        schema[vol.Optional("reset_fields", default=selected_resets)] = SelectSelector(
            SelectSelectorConfig(
                options=list(RESETTABLE_CUSTOMIZE_FIELDS),
                multiple=True,
                mode=SelectSelectorMode.LIST,
                translation_key="customize_reset_fields",
            )
        )
        schema[vol.Optional("delete", default=False)] = bool
        return self.async_show_form(
            step_id="customize",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={
                "type": key,
                "index": str(self._customize_select_idx + 1),
                "total": str(len(self._customize_select)),
            },
        )
