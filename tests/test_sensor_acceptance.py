"""Compatibility and seasonal actions through the shared real-HA boundaries."""

import json
from datetime import date

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from waste_collection_schedule import Collection, Icons
from waste_collection_schedule.collection_aggregator import CollectionAggregator
from waste_collection_schedule.source_shell import Customize, SourceShell
from waste_collection_schedule.transformers import JsonTransformer
from waste_collection_schedule.waste_types import (
    GLASS,
    PAPER,
    RECYCLABLES,
)

from custom_components.waste_collection_schedule import calendar as calendar_platform
from custom_components.waste_collection_schedule.calendar import (
    _NATIVE_CALENDAR_COLORS,
    _calendar_color_should_update,
    _dedicated_calendar_color,
)
from custom_components.waste_collection_schedule.config_flow import (
    WasteCollectionConfigFlow,
    _customize_color_to_hex,
    _customize_color_to_rgb,
)
from custom_components.waste_collection_schedule.const import DOMAIN
from custom_components.waste_collection_schedule.default_sensors import (
    LEGACY_VALUE_TEMPLATE,
)
from custom_components.waste_collection_schedule.sensor_migration import migrate_records
from custom_components.waste_collection_schedule.sensor_options import SensorOptionsFlow
from custom_components.waste_collection_schedule.waste_type_overview import (
    KEEP,
    apply_modes,
    overview_rows,
)


def test_overview_preserves_exact_and_variant_keys():
    rules = {
        "Paper": {"alias": "Blue", "use_dedicated_calendar": True},
        "Small": {"show": False},
        "Large": {"color": "#123456"},
        "Glass*": {"show": False},
    }
    labels = {"paper": "Paper", "recyclables": "Recyclables", "glass": "Glass"}
    candidates = {
        "paper": {("paper", "Paper", "p")},
        "recyclables": {
            ("recyclables", "Recyclables", "Small"),
            ("recyclables", "Recyclables", "Large"),
        },
        "glass": {("glass", "Glass", "Glass bin")},
    }
    rows = overview_rows(labels, candidates, rules)
    assert rows["paper"] == ("Paper", "Paper", "individual")
    assert rows["recyclables"] == ("Recyclables", None, KEEP)
    assert rows["glass"] == ("Glass", None, KEEP)
    assert "p" not in rows
    assert "Small" in rows and "Large" in rows and "Glass*" in rows
    draft, changed, edits = apply_modes(rows, rules, {"paper": "disabled"})
    assert changed == ["Paper"]
    assert draft["Paper"] == {**rules["Paper"], "show": False}
    assert draft["Small"] == rules["Small"]
    assert draft["Glass*"] == rules["Glass*"]
    assert "paper" not in draft
    assert "Paper" not in edits
    assert "show" not in rules["Paper"]


def test_overview_keeps_hidden_variant_separate_from_general_icon():
    rules = {
        "general_waste": {"icon": "mdi:delete"},
        "Restmüll Container": {"show": False},
    }
    candidates = {
        "general_waste": {
            ("Restmüll", "general_waste"),
            ("Restmüll Container", "general_waste", "Restmüll"),
        }
    }
    rows = overview_rows({"general_waste": "Restmüll"}, candidates, rules)
    assert rows["general_waste"] == ("Restmüll", None, KEEP)
    assert rows["Restmüll Container"][2] == "disabled"
    assert ("general_waste", "general_waste", "individual") in rows.values()
    assert apply_modes(rows, rules, {}) == (rules, [], [])


def test_overview_shared_rule_is_not_rewritten_or_duplicated():
    rules = {"Mixed": {"alias": "My bin"}}
    labels = {"paper": "Paper", "glass": "Glass"}
    candidates = {
        "paper": {("paper", "Paper", "Mixed")},
        "glass": {("glass", "Glass", "Mixed")},
    }
    rows = overview_rows(labels, candidates, rules)
    assert rows["paper"][2] == rows["glass"][2] == KEEP
    draft, changed, edits = apply_modes(rows, rules, {})
    assert draft == rules
    assert changed == []
    assert edits == []


def test_overview_only_edits_changed_individual_modes():
    rules = {
        "paper": {"alias": "Blue"},
        "glass": {"show": False, "alias": "Glass bin"},
    }
    labels = {"paper": "Paper", "glass": "Glass", "recyclables": "Recyclables"}
    rows = overview_rows(labels, {}, rules)
    draft, changed, edits = apply_modes(rows, rules, {})
    assert (draft, changed, edits) == (rules, [], [])
    draft, changed, edits = apply_modes(
        rows, rules, {"glass": "individual", "recyclables": "individual"}
    )
    assert changed == ["glass", "recyclables"]
    assert edits == changed
    assert draft["paper"] == rules["paper"]
    assert draft["glass"] == {"show": True, "alias": "Glass bin"}


def test_overview_legacy_keys_remain_literal():
    labels = {"Papier": "Papier"}
    rows = overview_rows(labels, {"Papier": {("Papier",)}}, {})
    draft, changed, edits = apply_modes(rows, {}, {"Papier": "disabled"})
    assert draft == {"Papier": {"show": False}}
    assert changed == ["Papier"]
    assert edits == []


def _setup_flow(ha, source_cls, collections):
    flow = WasteCollectionConfigFlow()
    flow.hass = ha
    flow._title = "Setup acceptance"
    flow._args_data = {"name": "fixture", "args": {}}
    for collection in collections:
        collection.set_display_language("de")
    flow._prepare_waste_type_overview(source_cls, collections, "de")
    return flow


@pytest.mark.asyncio
async def test_setup_overview_modes_sensor_selection_and_picker(ha):
    source_cls = type(
        "DeclaredSource", (), {"WASTE_TYPES": [PAPER, GLASS, RECYCLABLES]}
    )
    paper = Collection(date=date(2099, 1, 1), waste_type=PAPER)
    paper.set_description_from_raw_label("PAPER_CODE")
    glass = Collection(date=date(2099, 1, 2), waste_type=GLASS)
    flow = _setup_flow(ha, source_cls, [paper, glass])
    form = await flow.async_step_flow_type(
        {"show_customize_config": True, "default_sensors": ["legacy"]}
    )
    assert form["step_id"] == "waste_types"
    assert form["data_schema"]({}) == {
        PAPER.names["de"]: "standard",
        GLASS.names["de"]: "standard",
        RECYCLABLES.names["de"]: "standard",
        "types": [],
    }
    error = await flow.async_step_waste_types({PAPER.names["de"]: "bogus"})
    assert error["errors"] == {"base": "invalid_waste_type_mode"}
    error = await flow.async_step_waste_types(
        {PAPER.names["de"]: "disabled", "types": ["paper*"]}
    )
    assert error["errors"] == {"base": "waste_type_selection_conflict"}
    assert error["data_schema"]({})[PAPER.names["de"]] == "disabled"
    assert flow._options.get("customize", {}) == {}
    edit = await flow.async_step_waste_types(
        {PAPER.names["de"]: "individual", GLASS.names["de"]: "disabled"}
    )
    assert edit["step_id"] == "customize"
    assert edit["description_placeholders"]["type"] == PAPER.names["de"]
    invalid = await flow.async_step_customize(
        {"color": [255, 0, 0], "dedicated_calendar_title": "Paper"}
    )
    assert "dedicated_calendar_title" in invalid["errors"]
    marker = next(k for k in invalid["data_schema"].schema if str(k) == "color")
    assert marker.description["suggested_value"] == [255, 0, 0]
    result = await flow.async_step_customize(
        edit["data_schema"](
            {
                "alias": "My paper",
                "color": [0, 0, 0],
                "use_dedicated_calendar": True,
                "day_offset": 0,
            }
        )
    )
    options = result["options"]
    assert options["customize"] == {
        "paper": {
            "alias": "My paper",
            "color": "#000000",
            "use_dedicated_calendar": True,
            "show": True,
            "day_offset": 0,
        },
        "glass": {"show": False},
    }
    assert [(s["types"], s["name"]) for s in options["sensors"]] == [
        (["paper"], "My paper")
    ]


@pytest.mark.asyncio
async def test_setup_discovered_legacy_types_and_advanced_variant_rules(ha):
    paper = Collection(date=date(2099, 1, 1), waste_type=PAPER)
    paper.set_description_from_raw_label("PAPER_A")
    second = Collection(date=date(2099, 1, 2), waste_type=PAPER)
    second.set_description_from_raw_label("PAPER_B")
    legacy = Collection(date(2099, 1, 3), "Legacy bins")
    flow = _setup_flow(ha, object, [paper, second, legacy])
    form = await flow.async_step_flow_type(
        {"show_customize_config": True, "default_sensors": ["legacy"]}
    )
    assert set(form["data_schema"]({})) == {PAPER.names["de"], "Legacy bins", "types"}
    selector = next(
        v for k, v in form["data_schema"].schema.items() if str(k) == "types"
    )
    assert {"value": "PAPER_A", "label": "PAPER_A"} in selector.config["options"]
    edit = await flow.async_step_waste_types({"types": ["PAPER_A", "Legacy bins"]})
    assert edit["step_id"] == "customize"
    edit = await flow.async_step_customize({"show": False})
    assert edit["description_placeholders"]["type"] == "Legacy bins"
    result = await flow.async_step_customize(
        {"show": False, "color": [255, 0, 0], "reset_fields": ["color"]}
    )
    assert result["options"]["customize"] == {
        "PAPER_A": {"show": False},
        "Legacy bins": {"show": False},
    }
    assert [s["types"] for s in result["options"]["sensors"]] == [["paper"]]


@pytest.mark.asyncio
async def test_setup_default_path_and_unset_color(ha):
    collection = Collection(date=date(2099, 1, 1), waste_type=PAPER)
    flow = _setup_flow(ha, object, [collection])
    result = await flow.async_step_flow_type({"default_sensors": []})
    assert result["options"]["customize"] == {}
    assert result["options"]["sensors"] == []
    flow = _setup_flow(ha, object, [collection])
    await flow.async_step_flow_type({"show_customize_config": True})
    form = await flow.async_step_waste_types({PAPER.names["de"]: "individual"})
    result = await flow.async_step_customize(
        form["data_schema"]({"use_dedicated_calendar": True})
    )
    assert result["options"]["customize"]["paper"] == {
        "show": True,
        "use_dedicated_calendar": True,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "options": {
                "customize": {
                    "paper": {"alias": "Blue", "use_dedicated_calendar": True}
                }
            }
        }
    ],
    indirect=True,
)
async def test_overview_disable_and_reset(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    field = next(
        field for field, row in flow._overview_rows.items() if row[1] == "paper"
    )
    assert form["data_schema"]({})[field] == "individual"
    saved = await flow.async_step_waste_types(form["data_schema"]({field: "disabled"}))
    assert saved["data"]["customize"]["paper"] == {
        "alias": "Blue",
        "use_dedicated_calendar": True,
        "show": False,
    }
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    saved = await flow.async_step_waste_types(form["data_schema"]({field: "standard"}))
    assert "paper" not in saved["data"]["customize"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"alias": "Blue", "show": False}}}}],
    indirect=True,
)
async def test_overview_reactivate_prefills_existing_rule(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    field = next(
        field for field, row in flow._overview_rows.items() if row[1] == "paper"
    )
    assert form["data_schema"]({})[field] == "disabled"
    edit = await flow.async_step_waste_types(form["data_schema"]({field: "individual"}))
    assert edit["step_id"] == "customize"
    marker = next(key for key in edit["data_schema"].schema if str(key) == "alias")
    assert marker.description["suggested_value"] == "Blue"
    assert edit["data_schema"]({})["show"] is True
    saved = await flow.async_step_customize({"alias": "Blue", "show": True})
    assert saved["data"]["customize"]["paper"]["alias"] == "Blue"
    assert saved["data"]["customize"]["paper"]["show"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"alias": "Blue"}}}}],
    indirect=True,
)
async def test_overview_unchanged_rules_skip_editors(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    saved = await flow.async_step_waste_types(form["data_schema"]({}))
    assert saved["data"]["customize"] == entry.options["customize"]

    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    edit = await flow.async_step_waste_types(form["data_schema"]({"types": ["paper"]}))
    assert edit["step_id"] == "customize"
    assert flow._customize_select == ["paper"]


@pytest.mark.asyncio
async def test_overview_rejects_mixed_selection_and_preserves_input(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    field = next(
        field for field, row in flow._overview_rows.items() if row[1] == "paper"
    )
    submitted = form["data_schema"]({field: "disabled", "types": ["paper*"]})
    error = await flow.async_step_waste_types(submitted)
    assert error["step_id"] == "waste_types"
    assert error["errors"] == {"base": "waste_type_selection_conflict"}
    assert error["data_schema"]({})[field] == "disabled"
    assert error["data_schema"]({})["types"] == ["paper*"]
    assert "paper" not in entry.options.get("customize", {})
    saved = await flow.async_step_waste_types(error["data_schema"]({"types": []}))
    assert saved["data"]["customize"]["paper"] == {"show": False}


@pytest.mark.asyncio
async def test_overview_invalid_mode_returns_form_error(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types()
    field = next(
        field for field, row in flow._overview_rows.items() if row[1] == "paper"
    )
    error = await flow.async_step_waste_types({field: "invalid"})
    assert error["step_id"] == "waste_types"
    assert error["errors"] == {"base": "invalid_waste_type_mode"}
    assert error["data_schema"]({})[field] == "standard"


@pytest.mark.asyncio
async def test_overview_uses_source_display_language_and_native_selector(
    running_entry, ha
):
    entry, _ = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    coordinator.shell.set_display_language("de")
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    field = next(
        field for field, row in flow._overview_rows.items() if row[1] == "paper"
    )
    assert field == PAPER.names["de"]
    selector = next(
        value
        for marker, value in form["data_schema"].schema.items()
        if str(marker) == field
    )
    assert selector.config["translation_key"] == "waste_type_mode"
    assert selector.config["options"] == ["disabled", "standard", "individual"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"alias": "Blue"}}}}],
    indirect=True,
)
async def test_overview_advanced_selection_offers_provider_labels(running_entry, ha):
    """Per-variant rules stay discoverable without extra overview rows (#7444)."""
    entry, _ = running_entry
    ha.data[DOMAIN][entry.entry_id].shell._raw_labels = ["Small bin", "paper"]
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    assert "Small bin" not in flow._overview_rows
    selector = next(
        value
        for marker, value in form["data_schema"].schema.items()
        if str(marker) == "types"
    )
    assert [option["value"] for option in selector.config["options"]] == [
        "paper",
        "Small bin",
    ]


@pytest.mark.asyncio
async def test_overview_strips_legacy_labels(running_entry, ha):
    """A padded legacy label must not add a second row that matches nothing."""
    entry, _ = running_entry
    shell = ha.data[DOMAIN][entry.entry_id].shell
    legacy = Collection(date=date(2099, 1, 1), t=" Papier ")
    shell._process_entries([legacy])
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types()
    assert "Papier" in flow._overview_rows
    assert " Papier " not in flow._overview_rows


@pytest.mark.asyncio
async def test_overview_new_rules_use_canonical_key(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    field = next(
        field for field, row in flow._overview_rows.items() if row[1] == "paper"
    )
    assert form["data_schema"]({})[field] == "standard"
    saved = await flow.async_step_waste_types(form["data_schema"]({field: "disabled"}))
    assert saved["data"]["customize"]["paper"] == {"show": False}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("running_entry", "key"),
    [
        (
            {
                "options": {
                    "customize": {
                        key: {
                            "alias": "Blue",
                            "icon": "mdi:trash-can",
                            "picture": "/local/bin.png",
                            "color": "#ABCDEF",
                            "day_offset": 0,
                            "show": False,
                            "use_dedicated_calendar": True,
                            "dedicated_calendar_title": "Blue calendar",
                        },
                        "glass": {"alias": "Glass"},
                    }
                }
            },
            key,
        )
        for key in ("Paper", "paper*")
    ],
    indirect=["running_entry"],
)
@pytest.mark.parametrize(
    "fields",
    [
        ["color"],
        ["alias", "icon", "picture"],
        ["day_offset"],
        ["dedicated_calendar_title"],
    ],
)
async def test_customize_explicit_field_reset_preserves_rule(
    running_entry, ha, key, fields
):
    entry, _ = running_entry
    rule = dict(entry.options["customize"][key])
    other = dict(entry.options["customize"]["glass"])
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    editor = await flow.async_step_waste_types(form["data_schema"]({"types": [key]}))
    assert editor["step_id"] == "customize"
    # Reset wins even when the previous suggested value was submitted again.
    saved = await flow.async_step_customize({**rule, "reset_fields": fields})
    assert saved["data"]["customize"] == {
        key: {k: v for k, v in rule.items() if k not in fields},
        "glass": other,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"alias": "Blue", "color": "#ABCDEF"}}}}],
    indirect=True,
)
async def test_customize_reset_still_applies_cleared_fields(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types({"types": ["paper"]})
    # The frontend omits a cleared field: the alias was emptied by the user.
    error = await flow.async_step_customize(
        {"show": True, "color": "bad", "reset_fields": ["icon"]}
    )
    alias = next(k for k in error["data_schema"].schema if k == "alias")
    assert not alias.description
    saved = await flow.async_step_customize(
        {"show": True, "color": "#ABCDEF", "reset_fields": ["color"]}
    )
    assert saved["data"]["customize"]["paper"] == {"show": True}


@pytest.mark.asyncio
async def test_customize_reset_preserves_selection_on_validation_error(
    running_entry, ha
):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types({"types": ["paper"]})
    error = await flow.async_step_customize({"reset_fields": ["alias"], "color": "bad"})
    assert error["errors"] == {"base": "invalid_sensor"}
    assert error["data_schema"]({})["reset_fields"] == ["alias"]
    saved = await flow.async_step_customize(
        {"reset_fields": ["alias", "color"], "color": "bad", "day_offset": 0}
    )
    assert saved["data"]["customize"]["paper"] == {"day_offset": 0}


@pytest.mark.asyncio
async def test_options_customize_rejects_dedicated_calendar_title_without_flag(
    running_entry, ha
):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types({"types": ["paper"]})
    invalid = await flow.async_step_customize(
        {"color": [255, 0, 0], "dedicated_calendar_title": "Paper Bin"}
    )
    assert invalid["errors"] == {
        "dedicated_calendar_title": "dedicated_calendar_title_without_use_dedicated_calendar"
    }
    color = next(k for k in invalid["data_schema"].schema if str(k) == "color")
    assert color.description["suggested_value"] == [255, 0, 0]
    saved = await flow.async_step_customize(
        {
            "color": [255, 0, 0],
            "use_dedicated_calendar": True,
            "dedicated_calendar_title": "Paper Bin",
        }
    )
    assert saved["data"]["customize"]["paper"] == {
        "color": "#FF0000",
        "use_dedicated_calendar": True,
        "dedicated_calendar_title": "Paper Bin",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "options": {
                "customize": {
                    "Small bin": {
                        "alias": "Small",
                        "picture": "/local/small.png",
                    },
                }
            }
        }
    ],
    indirect=True,
)
async def test_options_customize_clears_blank_fields(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types({"types": ["Small bin"]})
    saved = await flow.async_step_customize(
        {
            "alias": "   ",
            "icon": "",
            "picture": "",
            "dedicated_calendar_title": "  ",
            "show": True,
        }
    )
    assert saved["data"]["customize"]["Small bin"] == {"show": True}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "options": {
                "customize": {
                    "paper": {
                        "dedicated_calendar_title": "Paper Bin",
                        "show": True,
                    }
                }
            }
        }
    ],
    indirect=True,
)
async def test_options_customize_delete_skips_dedicated_calendar_title_validation(
    running_entry, ha
):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types({"types": ["paper"]})
    saved = await flow.async_step_customize(
        {
            "delete": True,
            "dedicated_calendar_title": "Paper Bin",
            "color": "bad",
        }
    )
    assert "paper" not in saved["data"]["customize"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "version": 3,
            "records": [
                {
                    "name": "Legacy paper",
                    "types": [PAPER.names["en"]],
                    "value_template": LEGACY_VALUE_TEMPLATE,
                    "details_format": "upcoming",
                }
            ],
        }
    ],
    indirect=True,
)
async def test_migrated_default_preserves_state_and_iso_detail_keys(running_entry, ha):
    entry, _ = running_entry
    entity_id = er.async_get(ha).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_sensor_type_paper"
    )
    state = ha.states.get(entity_id)
    assert state.state == "on Thu, 01.01.2099"
    assert state.attributes["2099-01-01"] == PAPER.names["en"]


def test_old_ui_alias_migrates_to_id_and_survives_alias_and_language_changes():
    options = {
        "customize": {PAPER.names["en"]: {"alias": "Blue bin"}},
        "sensors": [
            {
                "name": "My paper",
                "types": ["Blue bin"],
                "value_template": LEGACY_VALUE_TEMPLATE,
            }
        ],
    }
    migrated = migrate_records(options, {"paper"})
    record = migrated["sensors"][0]
    assert record["types"] == ["paper"]
    assert record["origin"] == "type:paper"
    assert migrated["customize"] == {"paper": {"alias": "Blue bin"}}

    class Source:
        def fetch(self):
            return [Collection(date=date(2099, 1, 1), waste_type=PAPER)]

    shell = SourceShell(
        source=Source(),
        customize={"paper": Customize("paper", alias="New bin name")},
        title="Fixture",
        description="Paper",
        url=None,
        calendar_title=None,
        unique_id="fixture",
        day_offset=0,
        display_language="de",
    )
    shell.fetch()
    selected = CollectionAggregator([shell]).get_upcoming(include_types=record["types"])
    assert len(selected) == 1
    assert selected[0].type == "New bin name"


@pytest.mark.parametrize("hidden", [False, True])
def test_raw_bin_color_preserves_category_hiding_alias_and_icon(hidden):
    class Source:
        def fetch(self):
            return [
                JsonTransformer(
                    date_key="date",
                    type_key="bin",
                    type_value_map={"Small": RECYCLABLES},
                    carry_raw_label=True,
                )({"date": "2099-01-01", "bin": "Small"})
            ]

    shell = SourceShell(
        source=Source(),
        customize={
            "recyclables": Customize(
                "recyclables",
                alias="Sorted bins",
                icon=Icons.RECYCLING,
                show=not hidden,
            ),
            "Small": Customize("Small", color="#123456"),
        },
        title="Fixture",
        description="Bins",
        url=None,
        calendar_title=None,
        unique_id="fixture",
        day_offset=0,
    )
    shell.fetch()
    if hidden:
        assert shell._entries == []
    else:
        assert shell._entries[0].type == "Sorted bins"
        assert shell._entries[0].icon == Icons.RECYCLING
        assert shell._entries[0].color == "#123456"


@pytest.mark.asyncio
async def test_options_accept_new_glob_customization_keys(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    submitted = form["data_schema"]({"types": ["Sonderabfall *"]})
    await flow.async_step_waste_types(submitted)
    saved = await flow.async_step_customize({"show": False})
    assert saved["data"]["customize"]["Sonderabfall *"]["show"] is False


@pytest.mark.asyncio
async def test_reset_retained_seasonal_sensor_restores_defaults(running_entry, ha):
    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    manager = coordinator.sensor_manager
    paper = next(r for r in entry.options["sensors"] if r["origin"] == "type:paper")
    await manager.async_update(
        paper["id"],
        {
            "name": "Renamed bin",
            "color": "#123456",
            "state_format": "days",
            "enabled": False,
        },
    )
    await ha.async_block_till_done()
    source.types = [GLASS]
    coordinator._last_fetch_date = None
    await coordinator._fetch_now()
    await ha.async_block_till_done()
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    enabled = [
        r["origin"]
        for r in entry.options["sensors"]
        if r["origin"] != "custom" and r["enabled"]
    ]
    await flow.async_step_sensors({"predefined": enabled, "edit_sensor": paper["id"]})
    saved = await flow.async_step_edit_sensor({"action": "reset"})
    reset = next(r for r in saved["data"]["sensors"] if r["id"] == paper["id"])
    assert reset["state_format"] == "relative"
    assert reset["color"] is None
    assert reset["name"] == PAPER.names["en"]
    assert reset["enabled"] is False
    assert source.fetch_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("running_entry", [{"device_controls": True}], indirect=True)
async def test_unmaterialized_seasonal_create_button_becomes_unavailable(
    running_entry, ha
):
    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    registry = er.async_get(ha)
    source.types = [PAPER, GLASS]
    coordinator._last_fetch_date = None
    await coordinator._fetch_now()
    await ha.async_block_till_done()
    button_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_create_type_glass"
    )
    assert ha.states.get(button_id).state != "unavailable"
    assert not any(r["origin"] == "type:glass" for r in entry.options["sensors"])
    source.types = [PAPER]
    coordinator._last_fetch_date = None
    await coordinator._fetch_now()
    await ha.async_block_till_done()
    assert ha.states.get(button_id).state == "unavailable"
    assert not any(r["origin"] == "type:glass" for r in entry.options["sensors"])
    with pytest.raises(HomeAssistantError) as raised:
        await coordinator.sensor_manager.async_add_from_catalogue("type:glass")
    assert raised.value.translation_key == "type_unavailable"


@pytest.mark.parametrize("same_day", [False, True])
@pytest.mark.parametrize("aliased", [False, True])
def test_noncarried_provider_labels_remain_filterable_with_type_based_uniqueness(
    same_day,
    aliased,
):
    from waste_collection_schedule.source.ecoharmonogram_pl import (
        TYPE_VALUE_MAP,
        _strip_frequency_suffix,
    )
    from waste_collection_schedule.transformers import JsonTransformer

    # Ecoharmonogram's own map and suffix stripping, without carry_raw_label
    # (the source itself carries its labels), so the label is not a description.
    transform = JsonTransformer(
        date_key="date",
        type_key="type",
        type_value_map=TYPE_VALUE_MAP,
        clean=_strip_frequency_suffix,
    )
    labels = ["ODPADY ZMIESZANE", "ODPADY ZMIESZANE (2 x miesiąc)"]

    class Source:
        def fetch(self):
            return [
                transform(
                    {"date": f"2099-01-0{1 if same_day else index}", "type": label}
                )
                for index, label in enumerate(labels, 1)
            ]

    shell = SourceShell(
        source=Source(),
        customize={
            label: Customize(label, alias=f"Bin {index}", color=color)
            for index, (label, color) in enumerate(
                zip(labels, ("#123456", "#654321"), strict=True), 1
            )
        }
        if aliased
        else {},
        title="Fixture",
        description="Bins",
        url=None,
        calendar_title=None,
        unique_id="fixture",
        day_offset=0,
        ignore_duplicates=True,
    )
    shell.fetch()
    aggregator = CollectionAggregator([shell])
    selected = aggregator.get_upcoming(include_types=[labels[1]])
    assert [event.date for event in selected] == [date(2099, 1, 1 if same_day else 2)]
    assert selected[0].original_label == labels[1]
    assert selected[0].description is None
    expected = 1 if same_day and not aliased else 2
    assert len(shell._entries) == expected
    assert len(aggregator.get_upcoming(preserve_bins=True)) == expected
    grouped = aggregator.get_upcoming_group_by_day()
    assert sum(len(day.as_dict()["collections"]) for day in grouped) == expected
    if aliased:
        assert {
            event.type for event in aggregator.get_upcoming(preserve_bins=True)
        } == {"Bin 1", "Bin 2"}
    assert [event.date for event in aggregator.get_upcoming(unique_types=True)] == [
        date(2099, 1, 1)
    ]


@pytest.mark.asyncio
async def test_renamed_source_migration_uses_replacement_catalogue(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    entry = entry_for(
        ha,
        {
            "sensors": [
                {
                    "name": "Old paper",
                    "types": [PAPER.names["en"]],
                    "value_template": LEGACY_VALUE_TEMPLATE,
                }
            ]
        },
        version=2,
    )
    ha.config_entries.async_update_entry(
        entry,
        data={
            "name": "alw_wf_de",
            "args": {"ort": "Wolfenbüttel", "strasse": "Teststraße"},
        },
    )
    assert await async_migrate_entry(ha, entry)
    assert entry.data["name"] == "jumomind_de"
    assert entry.options["sensors"][0]["types"] == ["paper"]
    assert entry.options["sensors"][0]["origin"] == "type:paper"


@pytest.mark.asyncio
async def test_migration_collision_requires_confirmation_before_removing_legacy(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry
    from custom_components.waste_collection_schedule.repairs import (
        LegacySensorsRepairFlow,
    )

    entry = entry_for(
        ha,
        {
            "sensors": [
                {
                    "name": "Paper",
                    "types": [PAPER.names["en"]],
                    "value_template": LEGACY_VALUE_TEMPLATE,
                }
            ]
        },
        version=3,
    )
    registry = er.async_get(ha)
    legacy = registry.async_get_or_create(
        "sensor", DOMAIN, f"{entry.entry_id}_ui_sensor_Paper", config_entry=entry
    )
    target = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_sensor_type_paper",
        config_entry=entry,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    assert await async_migrate_entry(ha, entry)
    assert registry.async_get(legacy.entity_id) is not None
    assert (
        registry.async_get(target.entity_id).disabled_by
        == er.RegistryEntryDisabler.USER
    )
    assert entry.options["sensors"][0]["enabled"] is False
    repair = LegacySensorsRepairFlow(entry.entry_id)
    repair.hass = ha
    prompt = await repair.async_step_init(
        {"issue_id": "legacy_sensors_" + entry.entry_id}
    )
    assert prompt["type"] == "form"
    assert registry.async_get(legacy.entity_id) is not None
    result = await repair.async_step_confirm({})
    assert result["type"] == "create_entry"
    assert registry.async_get(legacy.entity_id) is None
    assert registry.async_get(target.entity_id) is not None


@pytest.mark.asyncio
async def test_options_catalogue_uses_current_ha_display_language(running_entry, ha):
    from sensor_fixtures import entry_for

    entry, _ = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    # the running entry follows its shell's language (set from the HA UI
    # language on setup/reload)
    coordinator.shell.set_display_language("de")
    assert coordinator.sensor_manager.type_labels["paper"] == PAPER.names["de"]
    # an entry that is not running uses the current HA UI language directly
    ha.config.language = "de"
    offline = entry_for(ha, {"sensors": entry.options["sensors"]})
    flow = SensorOptionsFlow(offline)
    flow.hass = ha
    assert flow.type_labels["paper"] == PAPER.names["de"]


@pytest.mark.asyncio
async def test_reload_picks_up_a_changed_ha_display_language(running_entry, ha):
    """Setup hands hass.config.language to the entry's shell (#7025); there is
    no process-wide language, so a reload is what applies a changed one."""
    entry, _ = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    assert coordinator.shell.display_language == "en"
    assert {e.type for e in coordinator.shell._entries} == {PAPER.names["en"]}
    ha.config.language = "de-DE"
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    coordinator = ha.data[DOMAIN][entry.entry_id]
    assert coordinator.shell.display_language == "de"
    assert {e.type for e in coordinator.shell._entries} == {PAPER.names["de"]}
    assert coordinator.sensor_manager.type_labels["paper"] == PAPER.names["de"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "language,countdown",
    [("pl", "za {} dni"), ("sk", "o {} dní"), ("hr", "za {} dana")],
)
async def test_default_sensors_and_editor_preview_render_in_ha_language(
    running_entry, ha, language, countdown
):
    entry, _ = running_entry
    ha.config.language = language
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    registry = er.async_get(ha)
    states = {}
    for record_id in ("type_paper", "next_collection", "days_until"):
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.entry_id}_sensor_{record_id}"
        )
        states[record_id] = ha.states.get(entity_id)
    days = states["type_paper"].attributes.get("daysTo")
    assert {record_id: state.state for record_id, state in states.items()} == {
        "type_paper": countdown.format(days),
        "next_collection": PAPER.names[language],
        "days_until": str(days),
    }

    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    record = next(r for r in entry.options["sensors"] if r["id"] == "type_paper")
    choices = flow._format_choices(record).config["options"]
    assert {"value": "relative", "label": countdown.format(3)} in choices


@pytest.mark.asyncio
@pytest.mark.parametrize("surface", ["setup", "options"])
async def test_customization_form_serializes_and_validates_color(
    running_entry, ha, surface
):
    from homeassistant.helpers.data_entry_flow import FlowManagerIndexView

    from custom_components.waste_collection_schedule.config_flow import (
        WasteCollectionConfigFlow,
    )

    entry, _ = running_entry
    if surface == "options":
        flow = SensorOptionsFlow(entry)
        flow.hass = ha
        await flow.async_step_waste_types({"types": ["paper"]})
    else:
        flow = WasteCollectionConfigFlow()
        flow.hass = ha
        flow._customize_types = ["paper"]
        flow._options = {}
        flow._args_data = {"name": "ecoharmonogram_pl", "args": {}}
        flow._title = "Acceptance"
    form = await flow.async_step_customize()
    serialized = FlowManagerIndexView(None)._prepare_result_json(form)
    field = next(x for x in serialized["data_schema"] if x["name"] == "color")
    assert field["optional"]
    assert "color_rgb" in field["selector"]
    invalid = await flow.async_step_customize({"color": "not-a-color"})
    assert invalid["type"] == "form"
    assert invalid["errors"]["base"] == "invalid_sensor"
    color = [171, 205, 239]
    saved = await flow.async_step_customize({"color": color})
    options = saved["data"] if surface == "options" else saved["options"]
    assert options["customize"]["paper"]["color"] == "#ABCDEF"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"alias": "Old", "icon": "mdi:newspaper"}}}}],
    indirect=True,
)
@pytest.mark.parametrize("reset_fields", [[], ["picture"]])
async def test_options_keep_cleared_customization_empty_after_an_error(
    running_entry, ha, reset_fields
):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types({"types": ["paper"]})

    def suggested(form):
        return {
            str(marker): (marker.description or {}).get("suggested_value")
            for marker in form["data_schema"].schema
        }

    assert suggested(form)["alias"] == "Old"
    assert suggested(form)["icon"] == "mdi:newspaper"

    # The frontend leaves the cleared alias and icon out of the submission.
    # The selector normally rejects malformed RGB before invoking the handler.
    # Exercise the handler's defensive error path directly.
    form = await flow.async_step_customize(
        {"show": True, "color": [256, 0, 0], "reset_fields": reset_fields}
    )

    assert form["errors"] == {"base": "invalid_sensor"}
    assert form["data_schema"]({})["reset_fields"] == reset_fields
    assert suggested(form)["color"] is None
    assert suggested(form)["alias"] is None
    assert suggested(form)["icon"] is None


@pytest.mark.parametrize(
    "rgb,hex_color",
    [
        ([0, 0, 0], "#000000"),
        ([255, 255, 255], "#FFFFFF"),
        ([255, 0, 128], "#FF0080"),
        ("#abcdef", "#ABCDEF"),
    ],
)
def test_customize_color_roundtrip(rgb, hex_color):
    assert _customize_color_to_hex(rgb) == hex_color
    assert _customize_color_to_rgb(hex_color) == [
        int(hex_color[i : i + 2], 16) for i in (1, 3, 5)
    ]


@pytest.mark.parametrize(
    "value",
    [
        None,
        "invalid",
        [],
        [1, 2],
        [1, 2, 3, 4],
        [-1, 0, 0],
        [256, 0, 0],
        [True, 0, 0],
        [1.5, 0, 0],
    ],
)
def test_customize_color_rejects_malformed_values(value):
    with pytest.raises(ValueError):
        _customize_color_to_hex(value)
    assert _customize_color_to_rgb(value) is None


def test_native_calendar_color_preserves_manual_registry_choice():
    default = {"color": PAPER.color, "override": None}
    custom = {"color": "#FF0000", "override": "#FF0000"}
    assert _calendar_color_should_update(None, None, default)
    assert not _calendar_color_should_update("#ABCDEF", None, default)
    assert not _calendar_color_should_update("#ABCDEF", default, default)
    assert not _calendar_color_should_update(None, default, default)
    assert _calendar_color_should_update("#ABCDEF", default, custom)
    assert _calendar_color_should_update("#ABCDEF", custom, default)
    new_default = {"color": "#123456", "override": None}
    assert _calendar_color_should_update(PAPER.color, default, new_default)
    assert not _calendar_color_should_update("#ABCDEF", default, new_default)

    # Metadata from K4 did not record the effective override from other rules.
    legacy = {"color": "#FF0000", "override": None}
    upgraded = {
        **legacy,
        "effective_override": "#FF0000",
        "color_rules": [["Paper bin", "#FF0000"]],
        "effective_rule_keys": ["Paper bin"],
    }
    assert not _calendar_color_should_update("#ABCDEF", legacy, upgraded)
    changed = {
        **upgraded,
        "color": "#00FF00",
        "effective_override": "#00FF00",
        "color_rules": [["Paper bin", "#00FF00"]],
    }
    assert _calendar_color_should_update("#ABCDEF", upgraded, changed)
    # Neither K4 nor the original K7 metadata proves a shared rule was edited.
    assert not _calendar_color_should_update("#ABCDEF", legacy, changed)
    assert not _calendar_color_should_update(
        "#ABCDEF", {**legacy, "effective_override": "#FF0000"}, changed
    )
    assert _calendar_color_should_update("#FF0000", legacy, changed)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "types": [PAPER, GLASS],
            "options": {"customize": {"paper": {"use_dedicated_calendar": True}}},
        }
    ],
    indirect=True,
)
async def test_native_calendar_color_registry_lifecycle(running_entry, ha):
    entry, _ = running_entry
    registry = er.async_get(ha)
    uid = f"{entry.entry_id}_paper_calendar"
    entity_id = registry.async_get_entity_id("calendar", DOMAIN, uid)
    main_id = registry.async_get_entity_id(
        "calendar", DOMAIN, f"{entry.entry_id}_calendar"
    )
    assert entity_id and main_id

    def options():
        return registry.async_get(entity_id).options

    assert "calendar_color" not in registry.async_get(main_id).options.get(DOMAIN, {})
    if not _NATIVE_CALENDAR_COLORS:
        assert "calendar_color" not in options().get(DOMAIN, {})
        assert "color" not in options().get("calendar", {})
        return

    assert options()["calendar"]["color"] == PAPER.color
    registry.async_update_entity_options(
        entity_id, "calendar", {"color": "#ABCDEF", "other": True}
    )
    registry.async_update_entity_options(entity_id, DOMAIN, None)
    # An existing manually colored calendar is preserved on first K4 observation.
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    assert options()["calendar"]["color"] == "#ABCDEF"
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    assert options()["calendar"]["color"] == "#ABCDEF"

    async def edit(color):
        # The offline fixture returns the same shell on every reload, so update
        # its rule as a real SourceShell.create would do from entry.options.
        shell = ha.data[DOMAIN][entry.entry_id].shell
        rule = {"use_dedicated_calendar": True}
        if color is not None:
            rule["color"] = color
        shell._customize["paper"] = Customize(waste_type="paper", **rule)
        assert shell.fetch()
        ha.config_entries.async_update_entry(
            entry, options={**entry.options, "customize": {"paper": rule}}
        )
        await ha.async_block_till_done()
        assert registry.async_get_entity_id("calendar", DOMAIN, uid) == entity_id
        assert options()["calendar"]["other"] is True

    await edit("#FF0000")
    assert options()["calendar"]["color"] == "#FF0000"
    await edit(None)
    assert options()["calendar"]["color"] == PAPER.color


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"use_dedicated_calendar": True}}}}],
    indirect=True,
)
async def test_dedicated_calendar_uses_only_unambiguous_effective_color(
    running_entry, ha
):
    entry, _ = running_entry
    shell = ha.data[DOMAIN][entry.entry_id].shell
    assert _dedicated_calendar_color(shell, "paper", []) == {
        "color": PAPER.color,
        "override": None,
        "effective_override": None,
        "color_rules": [],
        "effective_rule_keys": [],
    }
    a = Collection(date=date(2099, 1, 1), waste_type=PAPER)
    b = Collection(date=date(2099, 1, 2), waste_type=PAPER)
    a.set_source_color("#123456")
    b.set_source_color("#123456")
    assert _dedicated_calendar_color(shell, "paper", [a, b])["color"] == "#123456"
    b.set_source_color("#654321")
    assert _dedicated_calendar_color(shell, "paper", [a, b]) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("manual", [None, "#ABCDEF"])
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"use_dedicated_calendar": True}}}}],
    indirect=True,
)
async def test_native_calendar_color_retained_during_empty_schedule(
    running_entry, ha, monkeypatch, manual
):
    """An empty fetch (and reload) cannot replace a known provider color."""
    # Exercise registry synchronization on both CI HA versions. The actual
    # version gate is covered by test_native_calendar_color_registry_lifecycle.
    monkeypatch.setattr(calendar_platform, "_NATIVE_CALENDAR_COLORS", True)
    entry, source = running_entry
    registry = er.async_get(ha)
    uid = f"{entry.entry_id}_paper_calendar"
    entity_id = registry.async_get_entity_id("calendar", DOMAIN, uid)
    assert entity_id
    colors = ["#123456"]

    def fetch():
        return [
            Collection(date=date(2099, 1, 1), waste_type=PAPER, color=c) for c in colors
        ]

    monkeypatch.setattr(source, "fetch", fetch)

    def refresh():
        coordinator = ha.data[DOMAIN][entry.entry_id]
        assert coordinator.shell.fetch()
        coordinator.async_set_updated_data({})

    def options():
        return registry.async_get(entity_id).options

    refresh()
    assert options()["calendar"]["color"] == "#123456"
    if manual:
        registry.async_update_entity_options(entity_id, "calendar", {"color": manual})
    before = options()[DOMAIN]["calendar_color"]
    colors.clear()
    # An empty fetch is only accepted once the known collections have passed.
    ha.data[DOMAIN][entry.entry_id].shell._sensor_entries = []
    refresh()
    assert options()["calendar"]["color"] == (manual or "#123456")
    assert options()[DOMAIN]["calendar_color"] == before
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    assert registry.async_get_entity_id("calendar", DOMAIN, uid) == entity_id
    assert options()["calendar"]["color"] == (manual or "#123456")
    assert options()[DOMAIN]["calendar_color"] == before
    colors.append("#654321")
    refresh()
    assert options()["calendar"]["color"] == (manual or "#654321")


@pytest.mark.asyncio
@pytest.mark.parametrize("manual_after_edit", [None, "#ABCDEF"])
@pytest.mark.parametrize("rule_key", ["paper", "Pap*", "Paper bin"])
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"use_dedicated_calendar": True}}}}],
    indirect=True,
)
async def test_native_calendar_color_from_matching_rule_and_conflicting_reset(
    running_entry, ha, monkeypatch, manual_after_edit, rule_key
):
    """Match the actual color rule, clear only WCS colors on conflicting reset."""
    monkeypatch.setattr(calendar_platform, "_NATIVE_CALENDAR_COLORS", True)
    entry, source = running_entry
    registry = er.async_get(ha)
    uid = f"{entry.entry_id}_paper_calendar"
    entity_id = registry.async_get_entity_id("calendar", DOMAIN, uid)
    assert entity_id
    colors = ["#123456", "#654321"]

    def fetch():
        records = [
            Collection(date=date(2099, 1, day), waste_type=PAPER, color=color)
            for day, color in enumerate(colors, 1)
        ]
        for record in records:
            record.set_original_label("Paper bin")
        return records

    monkeypatch.setattr(source, "fetch", fetch)
    coordinator = ha.data[DOMAIN][entry.entry_id]
    shell = coordinator.shell

    def refresh():
        assert shell.fetch()
        coordinator.async_set_updated_data({})

    def options():
        return registry.async_get(entity_id).options

    def set_override(color):
        shell._customize[rule_key] = Customize(
            waste_type=rule_key, color=color, use_dedicated_calendar=rule_key == "paper"
        )

    set_override("#FF0000")
    refresh()
    assert options()["calendar"]["color"] == "#FF0000"
    assert options()[DOMAIN]["calendar_color"]["effective_override"] == "#FF0000"
    registry.async_update_entity_options(
        entity_id, "calendar", {"color": "#ABCDEF", "other": True}
    )
    refresh()
    assert options()["calendar"]["color"] == "#ABCDEF"
    set_override("#00FF00")
    refresh()
    assert options()["calendar"]["color"] == "#00FF00"
    if manual_after_edit:
        registry.async_update_entity_options(
            entity_id, "calendar", {"color": manual_after_edit, "other": True}
        )
    set_override(None)
    refresh()
    assert options()["calendar"].get("color") == manual_after_edit
    assert options()["calendar"]["other"] is True
    assert options()[DOMAIN]["calendar_color"]["color"] is None
    # After an unambiguous default returns, follow it only if no manual HA
    # color was retained; a later refresh must not resurrect the old override.
    colors[:] = ["#123456"]
    refresh()
    assert options()["calendar"]["color"] == (manual_after_edit or "#123456")
    assert registry.async_get_entity_id("calendar", DOMAIN, uid) == entity_id


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_key", ["Paper bin", "Paper b*"])
@pytest.mark.parametrize("provider_color", ["#123456", "#FF0000"])
@pytest.mark.parametrize("manual", [None, "#ABCDEF"])
@pytest.mark.parametrize("unrelated_edit", [False, True])
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"use_dedicated_calendar": True}}}}],
    indirect=True,
)
async def test_native_calendar_color_label_changes_are_not_edits(
    running_entry, ha, monkeypatch, rule_key, provider_color, manual, unrelated_edit
):
    """Changing provider labels must not overwrite a manual calendar color."""
    monkeypatch.setattr(calendar_platform, "_NATIVE_CALENDAR_COLORS", True)
    entry, source = running_entry
    registry = er.async_get(ha)
    entity_id = registry.async_get_entity_id(
        "calendar", DOMAIN, f"{entry.entry_id}_paper_calendar"
    )
    assert entity_id
    coordinator = ha.data[DOMAIN][entry.entry_id]
    shell = coordinator.shell
    shell._customize[rule_key] = Customize(waste_type=rule_key, color="#FF0000")
    records = [("Paper bin", "#123456")]

    def fetch():
        result = []
        for day, (label, color) in enumerate(records, 1):
            record = Collection(date=date(2099, 1, day), waste_type=PAPER, color=color)
            record.set_original_label(label)
            result.append(record)
        return result

    monkeypatch.setattr(source, "fetch", fetch)

    def refresh():
        assert shell.fetch()
        coordinator.async_set_updated_data({})

    def color():
        return registry.async_get(entity_id).options["calendar"].get("color")

    refresh()
    assert color() == "#FF0000"
    if manual:
        registry.async_update_entity_options(entity_id, "calendar", {"color": manual})
    refresh()
    assert color() == (manual or "#FF0000")
    if unrelated_edit:
        shell._customize["glass"] = Customize(waste_type="glass", color="#00FF00")
    records[:] = [("Paper sack", provider_color)]
    refresh()
    assert color() == (manual or provider_color)
    # When a previously matched label returns, it is still a data change.
    records[:] = [("Paper bin", "#123456")]
    refresh()
    assert color() == (manual or "#FF0000")
    # A data-only conflict must not clear the last WCS color either.
    records[:] = [("Paper sack", provider_color), ("Paper bag", "#654321")]
    refresh()
    assert color() == (manual or "#FF0000")
    records[:] = [("Paper bin", "#123456")]
    refresh()
    assert color() == (manual or "#FF0000")
    shell._customize[rule_key] = Customize(waste_type=rule_key, color="#00FF00")
    refresh()
    assert color() == "#00FF00"


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_key", ["Paper bin", "Paper b*"])
@pytest.mark.parametrize("conflicting", [False, True])
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"use_dedicated_calendar": True}}}}],
    indirect=True,
)
async def test_native_calendar_color_rule_removal_after_cache_restore(
    running_entry, ha, monkeypatch, rule_key, conflicting
):
    """The serialized schedule must retain the color rule's provenance."""
    monkeypatch.setattr(calendar_platform, "_NATIVE_CALENDAR_COLORS", True)
    entry, source = running_entry
    registry = er.async_get(ha)
    entity_id = registry.async_get_entity_id(
        "calendar", DOMAIN, f"{entry.entry_id}_paper_calendar"
    )
    assert entity_id
    coordinator = ha.data[DOMAIN][entry.entry_id]
    shell = coordinator.shell
    shell._customize[rule_key] = Customize(waste_type=rule_key, color="#FF0000")

    def fetch():
        colors = ["#123456", "#654321"] if conflicting else ["#123456"]
        records = []
        for day, color in enumerate(colors, 1):
            record = Collection(date=date(2099, 1, day), waste_type=PAPER, color=color)
            record.set_original_label("Paper bin")
            records.append(record)
        return records

    monkeypatch.setattr(source, "fetch", fetch)
    coordinator._last_fetch_date = None
    assert await coordinator._fetch_now()
    coordinator.async_set_updated_data({})

    def options():
        return registry.async_get(entity_id).options

    assert options()["calendar"]["color"] == "#FF0000"
    if not conflicting:
        registry.async_update_entity_options(
            entity_id, "calendar", {"color": "#ABCDEF"}
        )
    # Drop both in-memory schedules and restore from the real HA Store, as on
    # a restart. No fetch is involved before the calendar synchronizes again.
    shell._entries = []
    shell._sensor_entries = []
    assert await coordinator.async_restore_cache()
    coordinator.async_set_updated_data({})
    assert options()[DOMAIN]["calendar_color"]["effective_rule_keys"] == [rule_key]
    assert options()["calendar"]["color"] == ("#FF0000" if conflicting else "#ABCDEF")

    del shell._customize[rule_key]
    assert shell.fetch()
    coordinator.async_set_updated_data({})
    assert options()["calendar"].get("color") == (None if conflicting else "#123456")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [{"options": {"customize": {"paper": {"use_dedicated_calendar": True}}}}],
    indirect=True,
)
async def test_native_calendar_color_reordered_exact_rules_are_not_edits(
    running_entry, ha, monkeypatch
):
    """HA can reorder exact keys while the provider changes its labels."""
    monkeypatch.setattr(calendar_platform, "_NATIVE_CALENDAR_COLORS", True)
    entry, source = running_entry
    registry = er.async_get(ha)
    entity_id = registry.async_get_entity_id(
        "calendar", DOMAIN, f"{entry.entry_id}_paper_calendar"
    )
    assert entity_id
    coordinator = ha.data[DOMAIN][entry.entry_id]
    shell = coordinator.shell
    shell._customize.update(
        {
            "Paper bin": Customize(waste_type="Paper bin", color="#FF0000"),
            "Paper sack": Customize(waste_type="Paper sack", color="#00FF00"),
        }
    )
    label = "Paper bin"

    def fetch():
        record = Collection(date=date(2099, 1, 1), waste_type=PAPER)
        record.set_original_label(label)
        return [record]

    monkeypatch.setattr(source, "fetch", fetch)

    def refresh():
        assert shell.fetch()
        coordinator.async_set_updated_data({})

    def color():
        return registry.async_get(entity_id).options["calendar"]["color"]

    refresh()
    assert color() == "#FF0000"
    registry.async_update_entity_options(entity_id, "calendar", {"color": "#ABCDEF"})
    shell._customize = dict(reversed(shell._customize.items()))
    label = "Paper sack"
    refresh()
    assert color() == "#ABCDEF"
    shell._customize["Paper sack"] = Customize(waste_type="Paper sack", color="#654321")
    refresh()
    assert color() == "#654321"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "options": {
                "customize": {
                    "paper": {"color": "#ABCDEF", "alias": "Blue", "day_offset": 0}
                }
            }
        }
    ],
    indirect=True,
)
async def test_customize_color_picker_prefills_and_resets_existing_hex(
    running_entry, ha
):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types({"types": ["paper"]})
    marker = next(key for key in form["data_schema"].schema if str(key) == "color")
    assert marker.description["suggested_value"] == [171, 205, 239]
    submitted = form["data_schema"](
        {
            "color": [171, 205, 239],
            "reset_fields": ["color"],
            "alias": "Blue",
            "day_offset": 0,
        }
    )
    saved = await flow.async_step_customize(submitted)
    rule = saved["data"]["customize"]["paper"]
    assert "color" not in rule
    assert rule["alias"] == "Blue"
    assert rule["day_offset"] == 0


@pytest.mark.asyncio
async def test_customize_color_picker_without_override_does_not_store_color(
    running_entry, ha
):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types({"types": ["paper"]})
    marker = next(key for key in form["data_schema"].schema if str(key) == "color")
    assert not (marker.description or {}).get("suggested_value")
    submitted = form["data_schema"]({"alias": "Blue"})
    assert "color" not in submitted
    saved = await flow.async_step_customize(submitted)
    assert "color" not in saved["data"]["customize"]["paper"]


@pytest.mark.asyncio
@pytest.mark.parametrize("surface", ["setup", "options"])
async def test_customization_form_stores_per_type_day_offset(
    running_entry, ha, surface
):
    """#7968: the per-type day_offset is optional (empty = unset), accepts
    negative values and is stored with the type's other customisation."""
    from homeassistant.helpers.data_entry_flow import FlowManagerIndexView

    from custom_components.waste_collection_schedule.config_flow import (
        WasteCollectionConfigFlow,
    )

    entry, _ = running_entry

    def start():
        if surface == "options":
            flow = SensorOptionsFlow(entry)
        else:
            flow = WasteCollectionConfigFlow()
            flow._customize_types = ["paper"]
            flow._options = {}
            flow._args_data = {"name": "ecoharmonogram_pl", "args": {}}
            flow._title = "Acceptance"
        flow.hass = ha
        return flow

    flow = start()
    if surface == "options":
        await flow.async_step_waste_types({"types": ["paper"]})
    form = await flow.async_step_customize()
    serialized = FlowManagerIndexView(None)._prepare_result_json(form)
    field = next(x for x in serialized["data_schema"] if x["name"] == "day_offset")
    assert field["optional"] is True
    assert "default" not in field
    # Left empty: nothing is stored, so the source-level offset applies.
    saved = await flow.async_step_customize(form["data_schema"]({"show": True}))
    options = saved["data"] if surface == "options" else saved["options"]
    assert "day_offset" not in options["customize"]["paper"]

    flow = start()
    if surface == "options":
        await flow.async_step_waste_types({"types": ["paper"]})
    form = await flow.async_step_customize()
    saved = await flow.async_step_customize(form["data_schema"]({"day_offset": -1}))
    options = saved["data"] if surface == "options" else saved["options"]
    assert options["customize"]["paper"]["day_offset"] == -1


@pytest.mark.asyncio
async def test_options_flow_reads_back_and_clears_per_type_day_offset(
    running_entry, ha
):
    entry, _ = running_entry
    ha.config_entries.async_update_entry(
        entry,
        options={
            **entry.options,
            "customize": {"paper": {"alias": "Blue bin", "day_offset": -1}},
        },
    )
    await ha.async_block_till_done()
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types({"types": ["paper"]})
    form = await flow.async_step_customize()
    marker = next(k for k in form["data_schema"].schema if str(k) == "day_offset")
    assert marker.description["suggested_value"] == -1
    # Submitting the form with the field cleared removes the stored value.
    saved = await flow.async_step_customize(
        form["data_schema"]({"alias": "Blue bin", "show": True})
    )
    stored = saved["data"]["customize"]["paper"]
    assert stored["alias"] == "Blue bin"
    assert "day_offset" not in stored


@pytest.mark.asyncio
async def test_ui_setup_passes_per_type_day_offset_to_customize(ha):
    from unittest.mock import patch

    from sensor_fixtures import FixtureSource, entry_for

    shell = SourceShell(
        source=FixtureSource(),
        customize={},
        title="Synthetic provider",
        description="Offline fixture",
        url=None,
        calendar_title=None,
        unique_id="fixture",
        day_offset=0,
    )
    entry = entry_for(
        ha,
        {
            "sensors": [],
            "day_offset": 2,
            "customize": {"paper": {"day_offset": -1}, "glass": {"alias": "G"}},
        },
    )
    with patch(
        "custom_components.waste_collection_schedule.init_ui.SourceShell.create",
        return_value=shell,
    ) as create:
        assert await ha.config_entries.async_setup(entry.entry_id)
        await ha.async_block_till_done()
    try:
        customize = create.call_args.args[1]
        assert customize["paper"].day_offset == -1
        assert customize["glass"].day_offset is None
        assert create.call_args.args[4] == 2  # source-level offset unchanged
    finally:
        await ha.config_entries.async_unload(entry.entry_id)
        await ha.async_block_till_done()


def test_yaml_customize_schema_accepts_per_type_day_offset():
    import voluptuous as vol

    from custom_components.waste_collection_schedule.init_yaml import (
        CUSTOMIZE_CONFIG,
        SOURCE_CONFIG,
    )

    assert CUSTOMIZE_CONFIG({"type": "Restmüll", "day_offset": -1})["day_offset"] == -1
    assert "day_offset" not in CUSTOMIZE_CONFIG({"type": "Restmüll"})
    with pytest.raises(vol.Invalid):
        CUSTOMIZE_CONFIG({"type": "Restmüll", "day_offset": "tomorrow"})
    source = SOURCE_CONFIG(
        {
            "name": "ics",
            "args": {},
            "day_offset": 1,
            "customize": [{"type": "Restmüll", "day_offset": -1}],
        }
    )
    assert source["day_offset"] == 1
    assert source["customize"][0]["day_offset"] == -1


@pytest.mark.asyncio
async def test_legacy_sensor_repair_remains_fixable_after_version4_reload(
    running_entry, ha
):
    from homeassistant.helpers import issue_registry as ir

    from custom_components.waste_collection_schedule.repairs import (
        LegacySensorsRepairFlow,
    )

    entry, _ = running_entry
    registry = er.async_get(ha)
    orphan = registry.async_get_or_create(
        "sensor", DOMAIN, entry.entry_id + "_ui_sensor_Earlier name", config_entry=entry
    )
    issue_id = "legacy_sensors_" + entry.entry_id
    ir.async_create_issue(
        ha,
        DOMAIN,
        issue_id,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="legacy_sensors",
    )
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    issue = ir.async_get(ha).async_get_issue(DOMAIN, issue_id)
    assert issue.is_fixable
    flow = LegacySensorsRepairFlow(entry.entry_id)
    flow.hass = ha
    confirmation = await flow.async_step_init()
    assert confirmation["description_placeholders"] == {"entities": orphan.entity_id}
    assert registry.async_get(orphan.entity_id) is not None
    await flow.async_step_confirm({})
    assert registry.async_get(orphan.entity_id) is None
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    assert ir.async_get(ha).async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.asyncio
async def test_remove_entry_clears_only_its_legacy_repair(running_entry, ha):
    from homeassistant.helpers import issue_registry as ir

    entry, _ = running_entry
    issue_id = "legacy_sensors_" + entry.entry_id
    for key in (issue_id, "legacy_sensors_other_entry"):
        ir.async_create_issue(
            ha,
            DOMAIN,
            key,
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="legacy_sensors",
        )
    assert await ha.config_entries.async_remove(entry.entry_id)
    await ha.async_block_till_done()
    assert ir.async_get(ha).async_get_issue(DOMAIN, issue_id) is None
    assert (
        ir.async_get(ha).async_get_issue(DOMAIN, "legacy_sensors_other_entry")
        is not None
    )
    assert entry.entry_id not in ha.data[DOMAIN]


@pytest.mark.asyncio
@pytest.mark.parametrize("old_source", ["awb_mainz_bingen_de", "kaw_mainz_bingen_de"])
async def test_mainz_bingen_entry_migrates_to_muellmax(ha, old_source):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.const import (
        CONFIG_MINOR_VERSION,
        CONFIG_VERSION,
    )
    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    options = {"sensors": [{"name": "Paper", "types": ["paper"]}]}
    entry = entry_for(ha, options)
    ha.config_entries.async_update_entry(
        entry,
        data={
            "name": old_source,
            "args": {
                "bezirk": "Stadt Ingelheim",
                "ort": " Ingelheim Süd ",
                "strasse": "Bahnhofstraße",
            },
        },
    )
    entry_id = entry.entry_id
    assert await async_migrate_entry(ha, entry)
    assert entry.data == {
        "name": "muellmax_de",
        "args": {"service": "Mzb", "mm_frm_ort_sel": "Ingelheim Süd"},
    }
    assert (entry.version, entry.minor_version) == (
        CONFIG_VERSION,
        CONFIG_MINOR_VERSION,
    )
    # Same entry, so every entity keeps its id; sensor records are untouched.
    assert entry.entry_id == entry_id
    assert entry.options == options
    # The unique_id matches what the config flow builds for a new muellmax_de
    # entry, so adding the same town again is caught as a duplicate.
    assert entry.unique_id == "muellmax_de" + json.dumps(
        {"service": "Mzb", "mm_frm_ort_sel": "Ingelheim Süd"}
    )


@pytest.mark.asyncio
async def test_mainz_bingen_migration_keeps_unique_id_on_collision(ha, caplog):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    target = "muellmax_de" + json.dumps(
        {"service": "Mzb", "mm_frm_ort_sel": "Ingelheim Süd"}
    )
    existing = entry_for(ha, {"sensors": []})
    ha.config_entries.async_update_entry(
        existing,
        unique_id=target,
        data={
            "name": "muellmax_de",
            "args": {"service": "Mzb", "mm_frm_ort_sel": "Ingelheim Süd"},
        },
        minor_version=1,
    )
    entry = entry_for(ha, {"sensors": []})
    ha.config_entries.async_update_entry(
        entry,
        unique_id="kaw_mainz_bingen_de-old",
        data={"name": "kaw_mainz_bingen_de", "args": {"ort": "Ingelheim Süd"}},
    )
    assert await async_migrate_entry(ha, entry)
    assert entry.data["name"] == "muellmax_de"
    assert entry.unique_id == "kaw_mainz_bingen_de-old"
    assert existing.unique_id == target
    assert existing.entry_id in caplog.text


@pytest.mark.asyncio
async def test_mainz_bingen_v2_entry_migrates_to_muellmax_with_sensor_catalogue(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    entry = entry_for(
        ha,
        {
            "sensors": [
                {
                    "name": "Old paper",
                    "types": [PAPER.names["en"]],
                    "value_template": LEGACY_VALUE_TEMPLATE,
                }
            ]
        },
        version=2,
    )
    ha.config_entries.async_update_entry(
        entry,
        data={
            "name": "kaw_mainz_bingen_de",
            "args": {"bezirk": "Verbandsgemeinde Rhein-Selz", "ort": "mOmMenHeiM"},
        },
    )
    assert await async_migrate_entry(ha, entry)
    assert entry.data == {
        "name": "muellmax_de",
        "args": {"service": "Mzb", "mm_frm_ort_sel": "mOmMenHeiM"},
    }
    assert entry.options["sensors"][0]["types"] == ["paper"]


@pytest.mark.asyncio
async def test_mainz_bingen_entry_without_town_stays_on_deprecated_source(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.const import CONFIG_MINOR_VERSION
    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    entry = entry_for(ha, {"sensors": []})
    data = {"name": "awb_mainz_bingen_de", "args": {"bezirk": "Stadt Bingen"}}
    ha.config_entries.async_update_entry(entry, data=data)
    assert await async_migrate_entry(ha, entry)
    assert entry.data == data
    assert entry.minor_version == CONFIG_MINOR_VERSION
    assert entry.unique_id == "fixture"


@pytest.mark.asyncio
async def test_minor_version_migration_leaves_other_sources_alone(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    entry = entry_for(ha, {"sensors": []})
    data = {"name": "muellmax_de", "args": {"service": "Awm", "mm_frm_str_sel": "X"}}
    ha.config_entries.async_update_entry(entry, data=data)
    assert await async_migrate_entry(ha, entry)
    assert entry.data == data
