"""Legacy configuration and native HA compatibility regressions."""

from datetime import date

import pytest
from homeassistant.helpers import entity_registry as er
from waste_collection_schedule import Collection
from waste_collection_schedule.waste_types import (
    GENERAL_WASTE,
    ORGANIC,
    PAPER,
    RECYCLABLES,
)

from custom_components.waste_collection_schedule.const import DOMAIN
from custom_components.waste_collection_schedule.sensor_options import SensorOptionsFlow


@pytest.mark.asyncio
@pytest.mark.parametrize("details", ["appointment_types", "generic"])
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "types": [Collection(date=date(2099, 1, 1), t="paper").waste_type],
            "records": [
                {
                    "id": "raw",
                    "name": "Raw paper",
                    "origin": "custom",
                    "types": ["paper"],
                }
            ],
            "options": {"customize": {"paper": {"use_dedicated_calendar": True}}},
        }
    ],
    indirect=True,
)
async def test_raw_label_matching_canonical_id_keeps_calendar_and_detail_output(
    running_entry, ha, details
):
    from custom_components.waste_collection_schedule.calendar import (
        create_calendar_entries,
    )

    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    calendar = next(
        c
        for c in create_calendar_entries([coordinator.shell], coordinator=coordinator)
        if c.unique_id == entry.entry_id + "_paper_calendar"
    )
    assert calendar.event is not None
    assert calendar.event.summary == "paper"
    await coordinator.sensor_manager.async_update("raw", {"details_format": details})
    await ha.async_block_till_done()
    eid = er.async_get(ha).async_get_entity_id(
        "sensor", DOMAIN, entry.entry_id + "_sensor_raw"
    )
    attrs = ha.states.get(eid).attributes
    assert (
        attrs["paper"] == "2099-01-01"
        if details == "appointment_types"
        else attrs["types"] == ["paper"]
    )
    source.types = []
    coordinator._last_fetch_date = None
    await coordinator._fetch_now()
    await ha.async_block_till_done()
    attrs = ha.states.get(eid).attributes
    assert (
        attrs["paper"] == ""
        if details == "appointment_types"
        else attrs["types"] == ["paper"]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry,template_key",
    [
        (
            {
                "records": [
                    {
                        "name": "Broken",
                        "id": "broken",
                        "origin": "custom",
                        "types": ["paper"],
                        key: "{% if %}",
                    },
                    {
                        "name": "Working",
                        "id": "working",
                        "origin": "custom",
                        "types": ["paper"],
                    },
                ]
            },
            key,
        )
        for key in ("value_template", "date_template")
    ],
    indirect=["running_entry"],
)
async def test_invalid_stored_template_isolated_and_recovers(
    running_entry, ha, caplog, template_key
):
    entry, source = running_entry
    manager = ha.data[DOMAIN][entry.entry_id].sensor_manager
    registry = er.async_get(ha)
    broken = registry.async_get_entity_id(
        "sensor", DOMAIN, entry.entry_id + "_sensor_broken"
    )
    working = registry.async_get_entity_id(
        "sensor", DOMAIN, entry.entry_id + "_sensor_working"
    )
    assert ha.states.get(broken).state == "unavailable"
    assert ha.states.get(working).state != "unavailable"
    assert any(
        f"Invalid {template_key}" in r.getMessage() for r in caplog.get_records("setup")
    )
    await manager.async_update(
        "broken",
        {
            "value_template": None,
            "date_template": None,
            template_key: "{{ value.daysTo }}",
        },
    )
    await ha.async_block_till_done()
    assert ha.states.get(broken).state not in ("unknown", "unavailable")
    assert (
        registry.async_get_entity_id(
            "sensor", DOMAIN, entry.entry_id + "_sensor_broken"
        )
        == broken
    )
    assert source.fetch_count == 1


@pytest.mark.asyncio
async def test_legacy_negative_limits_do_not_block_migration(ha, caplog):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    entry = entry_for(
        ha,
        {
            "sensors": [
                {"name": "Old limits", "leadtime": -1, "event_index": -2, "count": 0}
            ]
        },
        version=3,
    )
    assert await async_migrate_entry(ha, entry)
    r = entry.options["sensors"][0]
    assert (r["leadtime"], r["event_index"], r["count"]) == (0, 0, None)
    assert "Old limits" in caplog.text and "negative legacy limits" in caplog.text


@pytest.mark.asyncio
async def test_customize_key_migration_retains_dedicated_calendar_registry_identity(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule.init_ui import async_migrate_entry

    entry = entry_for(
        ha,
        {
            "customize": {
                PAPER.names["en"]: {"alias": "Blue bin", "use_dedicated_calendar": True}
            },
            "sensors": [],
        },
        version=3,
    )
    registry = er.async_get(ha)
    old = registry.async_get_or_create(
        "calendar",
        DOMAIN,
        f"{entry.entry_id}_{PAPER.names['en']}_calendar",
        config_entry=entry,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    registry.async_update_entity(old.entity_id, name="Calendar override")
    assert await async_migrate_entry(ha, entry)
    migrated = registry.async_get(old.entity_id)
    assert migrated.unique_id == entry.entry_id + "_paper_calendar"
    assert migrated.name == "Calendar override"
    assert migrated.disabled_by == er.RegistryEntryDisabler.USER
    assert entry.options["customize"]["paper"]["use_dedicated_calendar"]


@pytest.mark.asyncio
@pytest.mark.parametrize("details", ["appointment_types", "generic"])
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "version": 3,
            "options": {"customize": {"paper": {"alias": "Blue bin"}}},
            "records": [
                {
                    "name": "Old paper",
                    "types": ["Blue bin"],
                    "details_format": "appointment_types",
                }
            ],
        }
    ],
    indirect=True,
)
async def test_type_id_filters_keep_display_labels_in_legacy_details(
    running_entry, ha, details
):
    entry, _ = running_entry
    manager = ha.data[DOMAIN][entry.entry_id].sensor_manager
    record = entry.options["sensors"][0]
    await manager.async_update(record["id"], {"details_format": details})
    await ha.async_block_till_done()
    eid = er.async_get(ha).async_get_entity_id(
        "sensor", DOMAIN, entry.entry_id + "_sensor_" + record["id"]
    )
    attrs = ha.states.get(eid).attributes
    if details == "appointment_types":
        assert attrs["Blue bin"] == "2099-01-01"
        assert "paper" not in attrs
    else:
        assert attrs["types"] == ["Blue bin"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "device_controls": True,
            "records": [
                {
                    "name": "Paper",
                    "id": "paper",
                    "origin": "custom",
                    "types": ["paper"],
                },
                {
                    "name": "Paper bin",
                    "id": "paper_bin",
                    "origin": "custom",
                    "types": ["paper"],
                },
            ],
        }
    ],
    indirect=True,
)
async def test_control_registry_uses_exact_sensor_id_with_shared_prefix(
    running_entry, ha
):
    entry, _ = running_entry
    registry = er.async_get(ha)
    manager = ha.data[DOMAIN][entry.entry_id].sensor_manager
    uid = entry.entry_id + "_control_paper_bin_name"
    eid = registry.async_get_entity_id("text", DOMAIN, uid)
    assert eid is not None
    await manager.async_update("paper", {"name": "Renamed first"})
    await ha.async_block_till_done()
    assert registry.async_get_entity_id("text", DOMAIN, uid) == eid
    assert ha.states.get(eid).state == "Paper bin"


@pytest.mark.asyncio
async def test_omitted_cleared_optional_fields_remove_saved_overrides(
    running_entry, ha
):
    entry, _ = running_entry
    manager = ha.data[DOMAIN][entry.entry_id].sensor_manager
    record = entry.options["sensors"][0]
    await manager.async_update(
        record["id"],
        {
            "color": "#ABCDEF",
            "value_template": "{{ value.daysTo }}",
            "date_template": "{{ value.date }}",
        },
    )
    await ha.async_block_till_done()
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    enabled = [
        r["origin"]
        for r in entry.options["sensors"]
        if r["origin"] != "custom" and r["enabled"]
    ]
    await flow.async_step_sensors({"predefined": enabled, "edit_sensor": record["id"]})
    await flow.async_step_edit_sensor(
        {"name": record["name"], "enabled": True, "advanced": True}
    )
    form = await flow.async_step_sensor_advanced()
    saved = await flow.async_step_sensor_advanced(
        form["data_schema"]({"event_index": 0})
    )
    result = next(r for r in saved["data"]["sensors"] if r["id"] == record["id"])
    assert (result["color"], result["value_template"], result["date_template"]) == (
        None,
        None,
        None,
    )


def test_iso_date_rendering_does_not_load_babel_locale(monkeypatch):
    from custom_components.waste_collection_schedule import sensor_format

    def reject(*args, **kwargs):
        raise AssertionError("ISO should not invoke Babel")

    monkeypatch.setattr(sensor_format, "format_date", reject)
    assert sensor_format.render_date(date(2099, 1, 1), "iso", "de") == "2099-01-01"


@pytest.mark.asyncio
async def test_rich_schedule_uses_recorder_exclusions_without_truncation(
    running_entry, ha
):
    import json
    from datetime import timedelta

    from waste_collection_schedule import Collection

    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]

    def fetch():
        return [
            Collection(date=date(2099, 1, 1) + timedelta(days=n), waste_type=PAPER)
            for n in range(100)
        ]

    source.fetch = fetch
    coordinator._last_fetch_date = None
    await coordinator._fetch_now()
    await ha.async_block_till_done()
    eid = er.async_get(ha).async_get_entity_id(
        "sensor", DOMAIN, entry.entry_id + "_sensor_type_paper"
    )
    state = ha.states.get(eid)
    assert len(state.attributes["upcoming"]) == 100
    assert len(json.dumps(state.attributes["upcoming"])) > 16384
    assert {"upcoming", "collections"} <= state.state_info["unrecorded_attributes"]
    assert state.attributes["date"] == "2099-01-01"


@pytest.mark.asyncio
async def test_locale_data_is_prepared_in_executor_for_native_options(
    running_entry, ha, monkeypatch
):
    import threading

    from custom_components.waste_collection_schedule import sensor_format
    from custom_components.waste_collection_schedule.sensor_model import LANGUAGES

    entry, _ = running_entry
    main_thread = threading.get_ident()
    calls = []
    original = sensor_format.format_date

    def capture(*args, **kwargs):
        calls.append((kwargs["locale"], threading.get_ident()))
        return original(*args, **kwargs)

    sensor_format._prepare_locales.cache_clear()
    monkeypatch.setattr(sensor_format, "format_date", capture)
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_init()
    assert {lang for lang, _ in calls} == set(LANGUAGES) - {"auto"}
    assert all(thread != main_thread for _, thread in calls)


@pytest.mark.asyncio
async def test_source_title_and_customize_overrides_can_be_cleared(running_entry, ha):
    entry, _ = running_entry
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_source_settings()
    title = next(k for k in form["data_schema"].schema if str(k) == "calendar_title")
    assert title.description["suggested_value"] is None
    ha.config_entries.async_update_entry(
        entry,
        options={
            **entry.options,
            "calendar_title": "Old title",
            "customize": {"paper": {"alias": "Old alias", "color": "#123456"}},
        },
    )
    await ha.async_block_till_done()
    form = await flow.async_step_source_settings()
    saved = await flow.async_step_source_settings(form["data_schema"]({}))
    assert "calendar_title" not in saved["data"]
    await flow.async_step_waste_types({"types": ["paper"]})
    form = await flow.async_step_customize()
    saved = await flow.async_step_customize(form["data_schema"]({"show": True}))
    assert "alias" not in saved["data"]["customize"]["paper"]
    assert "color" not in saved["data"]["customize"]["paper"]


def test_generated_common_translations_cover_project_language_contract():
    import json
    from pathlib import Path

    from custom_components.waste_collection_schedule.sensor_model import LANGUAGES
    from sensor_translation_labels import COMMON_LABELS
    from sensor_translations import FIELD_LABELS, MENUS, apply_sensor_translations

    paths = list(
        (
            Path(__file__).parents[1]
            / "custom_components/waste_collection_schedule/translations"
        ).glob("*.json")
    )
    project_languages = {p.stem for p in paths}
    assert set(LANGUAGES) - {"auto"} == project_languages
    for path in paths:
        assert (
            path.stem in FIELD_LABELS
            and path.stem in MENUS
            and path.stem in COMMON_LABELS
        )
        content = json.loads(path.read_text())
        apply_sensor_translations(content, path.stem)
        assert "cs" not in content["selector"]["language"]["options"]
        assert content["entity"]["button"]["create_sensor"]["name"].count("{name}") == 1
        repair = content["issues"]["legacy_sensors"]
        # HA's issue schema makes description and fix_flow mutually exclusive.
        assert "description" not in repair
        confirmation = repair["fix_flow"]["step"]["confirm"]["description"]
        assert confirmation.count("{entities}") == 1
        assert COMMON_LABELS[path.stem]["confirm_description"] in confirmation
        assert content["exceptions"]["type_unavailable"]["message"]
        json.dumps(content)


def test_common_translation_generator_does_not_need_runtime_dependencies():
    import subprocess
    import sys
    from pathlib import Path

    # Mirror hassfest, where neither Home Assistant nor the WCS wheel is
    # installed. -S skips site-packages and -I excludes PYTHONPATH/user site.
    root = Path(__file__).resolve().parents[1]
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            """
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from sensor_translations import apply_sensor_translations
for path in Path("custom_components/waste_collection_schedule/translations").glob("*.json"):
    content = json.loads(path.read_text(encoding="utf-8"))
    apply_sensor_translations(content, path.stem)
    assert content["options"]["step"]["waste_types_modes"]["data"]["paper"]
""",
        ],
        cwd=root,
        check=True,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "records": [],
            "options": {
                "customize": {
                    "paper": {
                        "alias": "Papier",
                        "dedicated_calendar_title": "Papier",
                        "use_dedicated_calendar": True,
                    }
                }
            },
        }
    ],
    indirect=True,
)
async def test_standalone_calendar_retains_registry_and_user_color(running_entry, ha):
    from custom_components.waste_collection_schedule.calendar import (
        WasteCollectionCalendar,
    )

    entry, source = running_entry
    registry = er.async_get(ha)
    uid = entry.entry_id + "_paper_calendar"
    eid = registry.async_get_entity_id("calendar", DOMAIN, uid)
    old = registry.async_get(eid)
    assert old.device_id is not None
    registry.async_update_entity(
        eid, new_entity_id="calendar.legacy_paper", name="My paper"
    )
    eid = "calendar.legacy_paper"
    supports_color = hasattr(WasteCollectionCalendar, "initial_color")
    if supports_color:
        registry.async_update_entity_options(eid, "calendar", {"color": "#ABCDEF"})
    source.STANDALONE_DEDICATED_CALENDARS = True
    source.CALENDAR_COLORS = {"paper": "#2196F3"}
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    saved = registry.async_get(eid)
    assert saved.id == old.id
    assert saved.device_id is None
    assert saved.name == "My paper"
    assert saved.unique_id == uid
    assert ha.states.get(eid).attributes["friendly_name"] == "My paper"
    if supports_color:
        assert saved.options["calendar"]["color"] == "#ABCDEF"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "records": [],
            "source_attributes": {
                "STANDALONE_DEDICATED_CALENDARS": True,
                "CALENDAR_COLORS": {"paper": "#2196F3"},
            },
            "options": {
                "customize": {
                    "paper": {
                        "dedicated_calendar_title": "Papier",
                        "use_dedicated_calendar": True,
                    }
                }
            },
        }
    ],
    indirect=True,
)
async def test_new_standalone_calendar_has_exact_name_and_initial_color(
    running_entry, ha
):
    from custom_components.waste_collection_schedule.calendar import (
        WasteCollectionCalendar,
    )

    entry, _ = running_entry
    registry = er.async_get(ha)
    eid = registry.async_get_entity_id(
        "calendar", DOMAIN, entry.entry_id + "_paper_calendar"
    )
    saved = registry.async_get(eid)
    assert saved.device_id is None
    assert ha.states.get(eid).attributes["friendly_name"] == "Papier"
    if hasattr(WasteCollectionCalendar, "initial_color"):
        assert saved.options["calendar"]["color"] == "#2196F3"


@pytest.mark.asyncio
async def test_declared_waste_types_visibility_and_customizations_are_independent(
    running_entry, ha
):
    from waste_collection_schedule.waste_types import (
        GENERAL_WASTE,
        ORGANIC,
        PAPER,
        RECYCLABLES,
    )

    entry, source = running_entry
    source.SELECT_WASTE_TYPES = True
    source.WASTE_TYPES = [GENERAL_WASTE, PAPER, RECYCLABLES, ORGANIC]
    original = {
        "paper": {
            "alias": "Papier",
            "color": "#123456",
            "use_dedicated_calendar": True,
        },
        "organic": {"show": False, "alias": "Bio"},
    }
    ha.config_entries.async_update_entry(
        entry, options={**entry.options, "customize": original}
    )
    await ha.async_block_till_done()
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    source.TECHNICAL_WASTE_TYPE_LABELS = frozenset({"b", "l", "p", "r"})
    flow.manager.coordinator.shell._raw_labels = ["b", "l", "p", "r"]
    assert (
        not {c["value"] for c in flow._filter_choices()}
        & source.TECHNICAL_WASTE_TYPE_LABELS
    )
    form = await flow.async_step_waste_types()
    assert form["step_id"] == "waste_types_modes"
    submitted = form["data_schema"]({})
    assert submitted == {
        "general_waste": "standard",
        "paper": "individual",
        "recyclables": "standard",
        "organic": "disabled",
    }
    invalid = await flow.async_step_waste_types_modes(
        dict.fromkeys(submitted, "disabled")
    )
    assert invalid["errors"] == {"base": "invalid_waste_selection"}
    saved = await flow.async_step_waste_types_modes(
        {
            "general_waste": "standard",
            "paper": "disabled",
            "recyclables": "disabled",
            "organic": "standard",
        }
    )
    rules = saved["data"]["customize"]
    assert rules["paper"] == {**original["paper"], "show": False}
    assert rules["organic"] == {"show": True, "use_dedicated_calendar": True}
    assert rules["recyclables"] == {"show": False}
    assert saved["data"]["sensors"] == entry.options["sensors"]
    form = await flow.async_step_waste_types_modes(
        {
            "general_waste": "standard",
            "paper": "individual",
            "recyclables": "standard",
            "organic": "disabled",
        }
    )
    assert form["step_id"] == "customize"
    assert "show" not in {str(k) for k in form["data_schema"].schema}
    saved = await flow.async_step_customize({"delete": True})
    assert saved["data"]["customize"]["paper"] == {
        "show": True,
        "use_dedicated_calendar": True,
    }
    assert saved["data"]["customize"]["organic"] == original["organic"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "records": [],
            "types": [PAPER, ORGANIC],
            "source_attributes": {
                "SELECT_WASTE_TYPES": True,
                "WASTE_TYPES": [PAPER, ORGANIC],
            },
        }
    ],
    indirect=True,
)
async def test_individual_waste_type_form_prefills_and_clears_all_overrides(
    running_entry, ha
):
    from homeassistant.helpers.data_entry_flow import FlowManagerResourceView

    entry, _ = running_entry
    original = {
        "show": True,
        "use_dedicated_calendar": True,
        "alias": "Bio-indiv.",
        "dedicated_calendar_title": "Bio calendar",
        "icon": "mdi:leaf",
        "picture": "/local/bio.png",
        "color": "#FF0000",
        "day_offset": 0,
    }
    paper = {"show": True, "use_dedicated_calendar": True, "alias": "Paper-indiv."}

    async def commit(rules):
        ha.config_entries.async_update_entry(
            entry, options={**entry.options, "customize": rules}
        )
        await ha.async_block_till_done()

    async def select(organic_mode, paper_mode="standard"):
        flow = SensorOptionsFlow(entry)
        flow.hass = ha
        form = await flow.async_step_waste_types_modes(
            {"paper": paper_mode, "organic": organic_mode}
        )
        return flow, form

    def frontend_values(form):
        # Use the actual HA HTTP serialization, not only Python schema markers.
        data = FlowManagerResourceView(ha.config_entries.options)._prepare_result_json(
            form
        )["data_schema"]
        return {
            field["name"]: value
            for field in data
            if (
                value := (field.get("description") or {}).get(
                    "suggested_value", field.get("default")
                )
            )
            is not None
            and value != ""
        }

    await commit({"paper": paper, "organic": original})
    # Two consecutive individual dialogs must use each type's own input.
    flow, form = await select("individual", "individual")
    assert frontend_values(form)["alias"] == paper["alias"]
    form = await flow.async_step_customize(form["data_schema"](frontend_values(form)))
    inputs = frontend_values(form)
    assert inputs == {k: v for k, v in original.items() if k != "show"} | {
        "delete": False
    }
    inputs["color"] = "#123456"
    saved = await flow.async_step_customize(form["data_schema"](inputs))
    modified = {**original, "color": "#123456"}
    assert saved["data"]["customize"] == {"paper": paper, "organic": modified}
    await commit(saved["data"]["customize"])

    # Disable and reactivate as individual: all stored values reappear.
    _, saved = await select("disabled")
    assert saved["data"]["customize"]["organic"] == {**modified, "show": False}
    await commit(saved["data"]["customize"])
    flow, form = await select("individual")
    inputs = frontend_values(form)
    assert inputs == {k: v for k, v in modified.items() if k != "show"} | {
        "delete": False
    }
    # HA omits a cleared field; whitespace is likewise not a custom name.
    inputs.pop("alias")
    inputs["dedicated_calendar_title"] = "  "
    saved = await flow.async_step_customize(form["data_schema"](inputs))
    expected = {
        k: v
        for k, v in modified.items()
        if k not in ("alias", "dedicated_calendar_title")
    }
    assert saved["data"]["customize"]["organic"] == expected
    await commit(saved["data"]["customize"])
    flow, form = await select("individual")
    inputs = frontend_values(form)
    assert "alias" not in inputs and "dedicated_calendar_title" not in inputs
    assert inputs["day_offset"] == 0
    # Removing every optional value inherits all defaults again.
    saved = await flow.async_step_customize(form["data_schema"]({}))
    assert saved["data"]["customize"]["organic"] == {
        "show": True,
        "use_dedicated_calendar": True,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "records": [],
            "types": [GENERAL_WASTE, PAPER, RECYCLABLES, ORGANIC],
            "source_attributes": {
                "STANDALONE_DEDICATED_CALENDARS": True,
                "CALENDAR_COLORS": {
                    "general_waste": "#757575",
                    "paper": "#2196F3",
                    "recyclables": "#FBC02D",
                    "organic": "#795548",
                },
            },
            "options": {
                "customize": {
                    wt.id: {"show": True, "use_dedicated_calendar": True}
                    for wt in (GENERAL_WASTE, PAPER, RECYCLABLES, ORGANIC)
                }
            },
        }
    ],
    indirect=True,
)
async def test_standard_mode_produces_four_dedicated_calendars_without_aggregate(
    running_entry, ha
):
    from waste_collection_schedule.waste_types import display_name

    from custom_components.waste_collection_schedule.calendar import (
        WasteCollectionCalendar,
    )

    entry, source = running_entry
    registry = er.async_get(ha)
    shell = ha.data[DOMAIN][entry.entry_id].shell
    for wt in (GENERAL_WASTE, PAPER, RECYCLABLES, ORGANIC):
        entity_id = registry.async_get_entity_id(
            "calendar", DOMAIN, f"{entry.entry_id}_{wt.id}_calendar"
        )
        assert entity_id is not None
        saved = registry.async_get(entity_id)
        assert saved.device_id is None
        assert ha.states.get(entity_id).attributes["friendly_name"] == display_name(
            wt, shell.display_language
        )
        if hasattr(WasteCollectionCalendar, "initial_color"):
            assert saved.options["calendar"]["color"] == source.CALENDAR_COLORS[wt.id]
    assert len(ha.states.async_all("calendar")) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "records": [],
            "types": [PAPER, ORGANIC],
            "source_attributes": {
                "SELECT_WASTE_TYPES": True,
                "WASTE_TYPES": [PAPER, ORGANIC],
                "STANDALONE_DEDICATED_CALENDARS": True,
                "CALENDAR_COLORS": {"paper": "#2196F3", "organic": "#795548"},
            },
            "options": {
                "customize": {
                    "paper": {"show": True, "use_dedicated_calendar": True},
                    "organic": {"show": True, "use_dedicated_calendar": True},
                }
            },
        }
    ],
    indirect=True,
)
async def test_explicit_calendar_color_changes_reset_only_on_confirmed_waste_modes(
    running_entry, ha
):
    from custom_components.waste_collection_schedule.calendar import (
        WasteCollectionCalendar,
    )

    if not hasattr(WasteCollectionCalendar, "initial_color"):
        pytest.skip("HA version lacks native calendar color options")
    entry, _ = running_entry
    registry = er.async_get(ha)
    paper = registry.async_get_entity_id(
        "calendar", DOMAIN, f"{entry.entry_id}_paper_calendar"
    )
    organic = registry.async_get_entity_id(
        "calendar", DOMAIN, f"{entry.entry_id}_organic_calendar"
    )

    def color(eid):
        return registry.async_get(eid).options["calendar"]["color"]

    registry.async_update_entity_options(paper, "calendar", {"color": "#ABCDEF"})
    registry.async_update_entity_options(organic, "calendar", {"color": "#123456"})
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types_modes(
        {"paper": "individual", "organic": "standard"}
    )
    assert form["step_id"] == "customize"
    # Opening the form or aborting before it is saved has no registry side effects.
    assert color(paper) == "#ABCDEF"
    assert color(organic) == "#123456"
    saved = await flow.async_step_customize(
        {"color": "#FF0000", "use_dedicated_calendar": True}
    )
    assert saved["data"]["customize"]["paper"]["color"] == "#FF0000"
    assert color(paper) == "#FF0000"
    assert color(organic) == "#795548"
    original_id = registry.async_get(paper).id
    # Simulate the options manager committing the completed flow.
    ha.config_entries.async_update_entry(entry, options=saved["data"])
    await ha.async_block_till_done()
    assert registry.async_get(paper).id == original_id
    assert color(paper) == "#FF0000"
    registry.async_update_entity_options(paper, "calendar", {"color": "#FEDCBA"})
    # Ordinary reload preserves the native user override.
    assert await ha.config_entries.async_reload(entry.entry_id)
    await ha.async_block_till_done()
    assert color(paper) == "#FEDCBA"
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    await flow.async_step_waste_types_modes(
        {"paper": "standard", "organic": "disabled"}
    )
    assert color(paper) == "#2196F3"
    assert color(organic) == "#795548"
    assert registry.async_get(paper).id == original_id
