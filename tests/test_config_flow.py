import asyncio
import calendar  # noqa: F401 — must import stdlib calendar FIRST
import importlib
import json
import os
import re
import sys
import types

# Ensure the inner library package is importable.
# IMPORTANT: stdlib calendar must be imported ABOVE before this path is added,
# because HA's calendar.py in this path shadows the stdlib calendar module.
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__),
        "../custom_components/waste_collection_schedule",
    ),
)
sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

from typing import Any, cast
from unittest.mock import AsyncMock, Mock

from collections.abc import Mapping  # isort:skip

# Home Assistant selects its validation implementation during startup. Import it
# before voluptuous so current HA and the minimum supported version share types.
from homeassistant.const import CONF_NAME  # isort:skip
import pytest  # isort:skip
import voluptuous as vol  # isort:skip
from homeassistant.helpers.selector import (  # isort:skip
    BooleanSelector,
    LocationSelector,
    SelectSelector,
)

from waste_collection_schedule.config_params import (  # isort:skip
    alternatives,
    boolean,
    coords,
    dropdown,
    integer,
    location,
    text_field,
    uprn,
)
from waste_collection_schedule.exceptions import (  # isort:skip
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.source_shell import SourceShell  # isort:skip
from custom_components.waste_collection_schedule.config_flow import (  # isort:skip
    _SOURCES,
    WasteCollectionConfigFlow,
    _build_schema_from_params,
    _is_new_style_source,
)
from custom_components.waste_collection_schedule.const import (  # isort:skip
    CONF_COUNTRY_NAME,
    CONF_SENSORS,
    CONF_SOURCE_CALENDAR_TITLE,
    CONF_SOURCE_NAME,
    DOMAIN,
)
from custom_components.waste_collection_schedule.default_sensors import (  # isort:skip
    KIND_LEGACY,
    KIND_NEW,
    NEW_SENSOR_NAMES,
    build_default_sensors,
)


def _marker_and_validator(schema: vol.Schema, field_name: str):
    for marker, validator in schema.schema.items():
        if getattr(marker, "schema", marker) == field_name:
            return marker, validator
    raise KeyError(field_name)


def test_legnica_provider_prefills_an_app_accepted_by_the_gui():
    from waste_collection_schedule.source.ecoharmonogram_pl import Source

    provider = next(region for region in Source.REGIONS() if region.title == "Legnica")
    schema = _build_schema_from_params(
        Source.PARAMS,
        pre_filled=provider.params,
        args_input=None,
        include_title=False,
    )
    _, selector = _marker_and_validator(schema, "app")
    assert selector("legnica") == "legnica"
    assert provider.params["app"] == "legnica"


def test_location_param_is_localized_for_every_supported_language():
    from waste_collection_schedule.waste_types import SUPPORTED_LANGUAGES

    param = location(field="collection_point")

    assert set(param.labels) == set(SUPPORTED_LANGUAGES)
    assert set(param.descriptions) == set(SUPPORTED_LANGUAGES)
    assert all(
        param.labels[language]["collection_point"]
        and param.descriptions[language]["collection_point"]
        for language in SUPPORTED_LANGUAGES
    )


def test_toulouse_initial_form_uses_a_map_point_and_garden_plan_dropdown():
    from pathlib import Path

    from waste_collection_schedule.source.toulouse_metropole_fr import Source

    schema = _build_schema_from_params(
        Source.PARAMS, pre_filled={}, args_input=None, include_title=False
    )
    _, selector = _marker_and_validator(schema, "location")
    assert isinstance(selector, LocationSelector)
    _, plan_selector = _marker_and_validator(schema, "garden_waste_plan")
    assert isinstance(plan_selector, SelectSelector)
    assert not plan_selector.config["custom_value"]
    assert Source.PARAMS[1].labels["fr"]["garden_waste_plan"] == (
        "Collecte des déchets végétaux"
    )
    values = [option["value"] for option in plan_selector.config["options"]]
    key = plan_selector.config["translation_key"]
    assert key == "collection_plan"
    translations = (
        Path(__file__).resolve().parent.parent
        / "custom_components/waste_collection_schedule/translations"
    )
    for language, labels in {
        "en": ["No collection", "Free collection", "Paid collection"],
        "fr": ["Pas de collecte", "Collecte gratuite", "Collecte payante"],
    }.items():
        strings = json.loads((translations / f"{language}.json").read_text("utf-8"))
        translated_options = strings["selector"][key]["options"]
        assert [translated_options[value] for value in values] == labels

    point = {"latitude": 43.6137, "longitude": 1.436}
    assert schema({"location": point}) == {
        "location": point,
        "garden_waste_plan": "free",
    }
    assert schema({"street_name": "Rue de la Paix"}) == {
        "street_name": "Rue de la Paix",
        "garden_waste_plan": "free",
    }


def test_integer_selector_coerces_submitted_value() -> None:
    schema = _build_schema_from_params(
        [integer("count")],
        pre_filled={},
        args_input=None,
        include_title=False,
    )

    result = cast(dict[str, Any], schema({"count": 5.0}))

    assert result["count"] == 5
    assert isinstance(result["count"], int)


def test_alternatives_group_members_render_their_widgets() -> None:
    # #6940: fields inside an alternatives() group fell through to a free-text
    # box, losing their dropdown/boolean/... selector. Each member must render
    # with its proper selector instead.
    schema = _build_schema_from_params(
        [
            alternatives(
                [uprn()],
                [dropdown("region", ["A", "B"]), boolean("flag")],
            )
        ],
        pre_filled={},
        args_input=None,
        include_title=False,
    )

    _, region_validator = _marker_and_validator(schema, "region")
    _, flag_validator = _marker_and_validator(schema, "flag")

    assert isinstance(region_validator, SelectSelector)
    assert isinstance(flag_validator, BooleanSelector)

    # Every member of an alternatives group is optional in the form (validate()
    # enforces that exactly one group is fully provided).
    #
    # Assert that through behaviour rather than `isinstance(marker, vol.Optional)`.
    # HA 2026.9 replaced voluptuous with probatio, whose
    # `probatio.compat.install_as_voluptuous()` re-points sys.modules["voluptuous"]
    # at a shim when `homeassistant` is first imported. This module binds `vol`
    # before importing homeassistant, so `vol.Optional` here stays the real
    # voluptuous class while config_flow builds `probatio.markers.Optional`
    # markers: an isinstance() check then compares two unrelated classes and
    # fails even though the markers are correct (and probatio markers repr as a
    # bare string, which made the failure read as if the key were un-wrapped).
    # Submitting subsets pins the same contract without caring which library
    # owns the marker type.
    assert schema({}) == {}
    assert schema({"region": "A"}) == {"region": "A"}
    assert schema({"flag": True}) == {"flag": True}


# --- #7142: a zero-argument pipeline source must render an empty form ---------
#
# koppl_at is one of the 20 pipeline sources that take no arguments at all, so
# each declares PARAMS = (). That is falsy, and the config flow decided "is this
# a pipeline source?" by testing PARAMS truthiness, so all 20 fell through to
# the legacy __init__-introspection path. A pipeline source has no __init__ of
# its own, so introspection found BaseSource.__init__(self, **kwargs) and the
# form offered a single text box literally named "kwargs".


class _StubHass:
    """The slice of HomeAssistant that __get_arg_schema actually touches."""

    class config:
        language = "en"

    @staticmethod
    async def async_add_executor_job(func, *args):
        return func(*args)


def _arg_schema(source: str, include_title: bool = True) -> vol.Schema:
    """Build the real config-flow argument schema for ``source``."""
    flow = WasteCollectionConfigFlow()
    flow.hass = cast(Any, _StubHass())
    schema, _module = asyncio.run(
        # Name-mangled private method: this is the code path the form is built
        # from, and the branch under test lives inside it.
        flow._WasteCollectionConfigFlow__get_arg_schema(  # type: ignore[attr-defined]
            source, {}, None, include_title
        )
    )
    return schema


def _field_names(schema: vol.Schema) -> set[str]:
    return {str(getattr(marker, "schema", marker)) for marker in schema.schema}


def test_a_zero_argument_pipeline_source_is_recognised_as_new_style() -> None:
    module = importlib.import_module("waste_collection_schedule.source.koppl_at")

    assert module.Source.PARAMS == ()  # falsy, which is what caused #7142
    assert _is_new_style_source(module.Source)


def test_a_legacy_source_is_not_recognised_as_new_style() -> None:
    module = importlib.import_module("waste_collection_schedule.source.static")

    assert not _is_new_style_source(module.Source)


def test_a_zero_argument_pipeline_source_renders_no_argument_fields() -> None:
    schema = _arg_schema("koppl_at")

    # The calendar title is the only thing to fill in; there are no arguments.
    assert _field_names(schema) == {CONF_SOURCE_CALENDAR_TITLE}


def test_a_zero_argument_pipeline_source_accepts_the_empty_form() -> None:
    schema = _arg_schema("koppl_at", include_title=False)

    assert _field_names(schema) == set()
    assert schema({}) == {}

    # ...and the flow builds the source from that empty submission.
    module = importlib.import_module("waste_collection_schedule.source.koppl_at")
    instance = WasteCollectionConfigFlow()._get_source_instance(module, {})

    assert instance.params == {}


def test_an_entry_stored_before_the_fix_still_loads() -> None:
    # Anyone who added one of these sources through the broken form has
    # {"kwargs": ...} sitting in their entry's source args. validate() only
    # checks the fields a source declares and ignores the rest, so the stray
    # value is inert: the entry still constructs and no migration is needed.
    shell = SourceShell.create("koppl_at", {}, {"kwargs": ""})

    assert shell is not None


# --- the argument form shown again after a validation error -------------------


def _reject(monkeypatch: pytest.MonkeyPatch, source: str, error: Exception) -> None:
    """Let ``source`` answer every fetch with ``error``."""
    module = importlib.import_module(f"waste_collection_schedule.source.{source}")

    def fetch(self):
        raise error

    monkeypatch.setattr(module.Source, "fetch", fetch)


async def _open_setup_form(ha, country: str, title: str):
    """Walk the setup dialog up to the argument form of the named provider."""
    flows = ha.config_entries.flow
    form = await flows.async_init(DOMAIN, context={"source": "user"})
    form = await flows.async_configure(form["flow_id"], {CONF_COUNTRY_NAME: country})
    _, selector = _marker_and_validator(form["data_schema"], CONF_SOURCE_NAME)
    (value,) = [
        option["value"]
        for option in selector.config["options"]
        if option["label"] == title
    ]
    return await flows.async_configure(form["flow_id"], {CONF_SOURCE_NAME: value})


async def _open_reconfigure_form(ha, source: str, args: dict):
    """Open the reconfigure dialog of an entry saved with ``args``."""
    from sensor_fixtures import entry_for

    entry = entry_for(ha, {})
    ha.config_entries.async_update_entry(entry, data={"name": source, "args": args})
    return await ha.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )


def _suggested_value(form: Mapping, field_name: str):
    marker, _ = _marker_and_validator(form["data_schema"], field_name)
    return (marker.description or {}).get("suggested_value")


def _dropdown_values(form: Mapping, field_name: str) -> list[str]:
    _, validator = _marker_and_validator(form["data_schema"], field_name)
    # An integer field wraps its dropdown to convert the choice to a number.
    for part in getattr(validator, "validators", [validator]):
        if isinstance(part, SelectSelector):
            return [option["value"] for option in part.config["options"]]
    raise AssertionError(f"{field_name} is not a dropdown")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "args",
    [
        {},
        {
            "location": {"latitude": 43.6137, "longitude": 1.436},
            "street_name": "Rue de la Paix",
        },
    ],
    ids=["neither", "both"],
)
async def test_toulouse_setup_requires_exactly_one_location_input(
    ha, monkeypatch, args
) -> None:
    from waste_collection_schedule.source.toulouse_metropole_fr import Source

    fetch = Mock(return_value=[])
    monkeypatch.setattr(Source, "fetch", fetch)
    form = await _open_setup_form(ha, "France", Source.TITLE)
    form = await ha.config_entries.flow.async_configure(form["flow_id"], args)

    assert form["errors"] == {
        "location": "invalid_arg",
        "street_name": "invalid_arg",
    }
    fetch.assert_not_called()


@pytest.mark.asyncio
async def test_setup_keeps_the_calendar_title_after_an_error(ha, monkeypatch) -> None:
    _reject(monkeypatch, "ritl_ca", SourceArgumentNotFound("municipality", "Nowhere"))
    form = await _open_setup_form(ha, "Canada", "RITL")

    form = await ha.config_entries.flow.async_configure(
        form["flow_id"],
        {CONF_SOURCE_CALENDAR_TITLE: "My bins", "municipality": "Nowhere"},
    )

    assert form["errors"] == {"municipality": "invalid_arg"}
    assert _suggested_value(form, CONF_SOURCE_CALENDAR_TITLE) == "My bins"


@pytest.mark.asyncio
async def test_numeric_suggestions_are_offered_and_submitted_as_numbers(
    ha, monkeypatch
) -> None:
    _reject(
        monkeypatch,
        "easthants_gov_uk",
        SourceArgumentNotFoundWithSuggestions("calendar_number", 99, [7, 8]),
    )
    form = await _open_setup_form(
        ha, "United Kingdom", "East Hampshire District Council"
    )

    form = await ha.config_entries.flow.async_configure(
        form["flow_id"], {"calendar_number": 99}
    )

    assert form["errors"] == {"calendar_number": "invalid_arg"}
    assert _dropdown_values(form, "calendar_number") == ["7", "8"]
    # Both picking a suggestion and leaving the field alone have to be accepted.
    assert _suggested_value(form, "calendar_number") == "99"
    for choice, number in (("8", 8), ("99", 99)):
        submitted = form["data_schema"]({"calendar_number": choice})
        assert submitted["calendar_number"] == number


@pytest.mark.asyncio
async def test_numeric_suggestions_are_offered_by_a_legacy_source(
    ha, monkeypatch
) -> None:
    _reject(
        monkeypatch,
        "mustankorkea_fi",
        SourceArgumentNotFoundWithSuggestions("contract_id", "1", [7, 8]),
    )
    form = await _open_setup_form(ha, "Finland", "Mustankorkea")

    form = await ha.config_entries.flow.async_configure(
        form["flow_id"], {"username": "u", "password": "p", "contract_id": "1"}
    )

    assert form["errors"] == {"contract_id": "invalid_arg"}
    assert _dropdown_values(form, "contract_id") == ["7", "8"]


@pytest.mark.asyncio
async def test_reconfigure_offers_the_suggestions_of_the_first_error(
    ha, monkeypatch
) -> None:
    _reject(
        monkeypatch,
        "ritl_ca",
        SourceArgumentNotFoundWithSuggestions("municipality", "Lantie", ["Lantier"]),
    )
    form = await _open_reconfigure_form(ha, "ritl_ca", {"municipality": "Val-des-Lacs"})

    form = await ha.config_entries.flow.async_configure(
        form["flow_id"], {"municipality": "Lantie"}
    )

    assert form["errors"] == {"municipality": "invalid_arg"}
    assert _dropdown_values(form, "municipality") == ["Lantier"]
    assert _suggested_value(form, "municipality") == "Lantie"


@pytest.mark.asyncio
async def test_reconfigure_keeps_a_cleared_field_empty_after_an_error(
    ha, monkeypatch
) -> None:
    _reject(monkeypatch, "ritl_ca", SourceArgumentNotFound("municipality", "Nowhere"))
    form = await _open_reconfigure_form(
        ha, "ritl_ca", {"municipality": "Mont-Blanc", "sector": "Secteur Est"}
    )
    assert _suggested_value(form, "sector") == "Secteur Est"

    # The frontend leaves a cleared field out of the submission.
    form = await ha.config_entries.flow.async_configure(
        form["flow_id"], {"municipality": "Nowhere"}
    )

    assert form["errors"] == {"municipality": "invalid_arg"}
    assert _suggested_value(form, "sector") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["setup", "reconfigure"])
async def test_an_error_for_a_field_not_on_the_form_is_shown_above_it(
    ha, monkeypatch, step: str
) -> None:
    # The service this source shares with others blames "municipal", which the
    # source itself calls "region".
    source = "baden_umweltverbaende_at"
    _reject(
        monkeypatch,
        source,
        SourceArgumentNotFoundWithSuggestions("municipal", "Allan", ["Alland"]),
    )
    if step == "setup":
        form = await _open_setup_form(ha, "Austria", f"GVA Baden ({source})")
    else:
        form = await _open_reconfigure_form(ha, source, {"region": "Alland"})

    form = await ha.config_entries.flow.async_configure(
        form["flow_id"], {"region": "Allan"}
    )

    assert form["errors"] == {"base": "invalid_arg"}
    # There is no field to offer the suggestions, so the message lists them.
    message = form["description_placeholders"]["invalid_arg_message"]
    assert "'Allan'" in message
    assert "'Alland'" in message


def test_pipeline_sources_supply_the_url_placeholders_their_form_uses() -> None:
    # The generated translations rewrite a URL in a PARAMS description (e.g.
    # field_terms' UPRN help) to a {url_*} placeholder. Home Assistant's
    # frontend fails to render the field if the flow doesn't supply a value.
    translations = os.path.join(
        os.path.dirname(__file__),
        "..",
        "custom_components",
        "waste_collection_schedule",
        "translations",
        "en.json",
    )
    with open(translations, encoding="utf-8") as f:
        steps = json.load(f)["config"]["step"]

    flow = WasteCollectionConfigFlow()
    checked = 0
    missing = {}
    for step, strings in steps.items():
        if not step.startswith("args_"):
            continue
        needed = set(re.findall(r"\{(url_\w+)\}", json.dumps(strings)))
        if not needed:
            continue
        source = step.removeprefix("args_")
        try:
            module = importlib.import_module(
                f"waste_collection_schedule.source.{source}"
            )
        except ImportError:
            continue
        if not _is_new_style_source(module.Source):
            continue
        checked += 1
        unsupplied = needed - set(flow._get_description_placeholders(source))
        if unsupplied:
            missing[source] = sorted(unsupplied)

    assert checked, "no pipeline source uses a {url_*} placeholder any more"
    assert not missing


# --- selecting a region pre-fills that region's own arguments -----------------


def _open_source_step(country: str) -> tuple[WasteCollectionConfigFlow, list[dict]]:
    """Pick ``country`` and return the flow plus the source dropdown's options."""
    flow = WasteCollectionConfigFlow()
    flow.flow_id = "test"
    flow.handler = DOMAIN
    flow.hass = cast(Any, _StubHass())
    asyncio.run(flow.async_step_user())
    form = cast(Any, asyncio.run(flow.async_step_user({CONF_COUNTRY_NAME: country})))
    (selector,) = form["data_schema"].schema.values()
    # The first option is the empty one shown before anything is selected.
    return flow, selector.config["options"][1:]


def test_provider_picker_submits_the_displayed_name() -> None:
    _, options = _open_source_step("United States of America")
    assert {
        "label": "Prince George's County, MD",
        "value": "Prince George's County, MD",
    } in options


@pytest.mark.parametrize(
    ("country", "title", "labels"),
    [
        # Same module and ID: the differing default parameter tells them apart.
        (
            "Germany",
            "Kall",
            {
                "Kall (app_abfallplus_de: de.k4systems.abfallinfoapp)",
                "Kall (app_abfallplus_de: de.k4systems.muellalarm)",
            },
        ),
        # Same module, different catalog IDs, plus an unrelated module.
        (
            "Netherlands",
            "Gemeente Venray",
            {
                "Gemeente Venray (ics: ics_afvalkalender_venray_nl)",
                "Gemeente Venray (ics: ics_venray_nl)",
                "Gemeente Venray (hvcgroep_nl)",
            },
        ),
        # The provider's own entry has nothing to show; its region does.
        (
            "Switzerland",
            "Köniz",
            {"Köniz (koeniz_ch)", "Köniz (koeniz_ch: Köniz)"},
        ),
    ],
)
def test_provider_picker_names_the_difference_between_namesakes(
    country: str, title: str, labels: set[str]
) -> None:
    _, options = _open_source_step(country)
    assert {o["label"] for o in options if o["label"].startswith(title)} == labels


def test_provider_picker_rejects_text_outside_the_catalog(monkeypatch) -> None:
    flow, _ = _open_source_step("United States of America")
    next_step = AsyncMock()
    monkeypatch.setattr(flow, "async_step_args", next_step)

    form = asyncio.run(
        flow.async_step_source(
            {CONF_SOURCE_NAME: "prince_georges_county_md_us\tUnknown entry\tunknown"}
        )
    )

    assert form["errors"] == {CONF_SOURCE_NAME: "invalid_source"}
    next_step.assert_not_awaited()


@pytest.mark.parametrize(
    ("country", "module", "title", "field", "expected"),
    [
        # "Triesen" is a prefix of "Triesenberg" and is listed first.
        ("Liechtenstein", "abfalltransport_li", "Triesen", "municipality", "triesen"),
        (
            "Liechtenstein",
            "abfalltransport_li",
            "Triesenberg",
            "municipality",
            "triesenberg",
        ),
        ("France", "clissonsevremaine_fr", "Clisson", "commune", "Clisson"),
        # The provider's own entry has no default_params, so nothing is pre-filled.
        (
            "France",
            "clissonsevremaine_fr",
            "Clisson Sèvre et Maine Agglo",
            "commune",
            None,
        ),
    ],
)
def test_selected_region_prefills_its_own_arguments(
    country: str, module: str, title: str, field: str, expected: str | None
) -> None:
    flow, options = _open_source_step(country)
    (value,) = [o["value"] for o in options if o["label"] == title]

    form = cast(Any, asyncio.run(flow.async_step_source({CONF_SOURCE_NAME: value})))

    assert flow._source == module
    (marker,) = [m for m in form["data_schema"].schema if m == field]
    assert (marker.description or {}).get("suggested_value") == expected


@pytest.mark.parametrize("country", sorted(_SOURCES))
def test_every_source_option_resolves_to_its_own_default_params(country: str) -> None:
    flow, options = _open_source_step(country)
    flow.async_step_args = AsyncMock()  # type: ignore[method-assign]
    entries = _SOURCES[country]

    assert len({option["value"] for option in options}) == len(entries)
    assert all(option["value"] == option["label"] for option in options)

    async def select_each_option() -> None:
        for option, entry in zip(options, entries, strict=True):
            await flow.async_step_source({CONF_SOURCE_NAME: option["value"]})
            assert flow._source == entry["module"]
            assert flow._title == entry["title"]
            assert flow._id == entry["id"]
            assert flow._extra_info_default_params == entry["default_params"]

    asyncio.run(select_each_option())


# --- #7444: the customize selection offers the provider's original labels ----


def _raw_label_entries():
    import datetime

    from waste_collection_schedule import Collection

    d = datetime.date(2030, 1, 1)
    carried = Collection(d, "Restmuell")
    carried.set_description_from_raw_label("Container Restmuell")
    genuine = Collection(d, "Papier")
    genuine.set_description("Real ICS DESCRIPTION")
    return [carried, genuine]


class _FakeSource:
    def fetch(self):
        return _raw_label_entries()


def _shell(show_original_label: bool) -> SourceShell:
    return SourceShell(
        source=_FakeSource(),
        customize={},
        title="t",
        description="d",
        url=None,
        calendar_title=None,
        unique_id="u",
        day_offset=0,
        show_original_label=show_original_label,
    )


def test_shell_exposes_raw_labels_but_not_genuine_descriptions() -> None:
    for show in (True, False):
        shell = _shell(show)
        assert shell.raw_labels == []
        assert shell.fetch()
        # Recorded before the description is cleared, so it survives
        # show_original_label=False; a genuine description is never included.
        assert shell.raw_labels == ["Container Restmuell"]


# --- default sensors are optional and combine with custom sensors --------------


def _finish_options(kinds: list[str] | None, custom: list[dict]) -> list[dict]:
    flow = object.__new__(WasteCollectionConfigFlow)
    flow._title = "t"
    flow._args_data = {}
    flow._options = {CONF_SENSORS: custom} if custom else {}
    flow._sensor_type_labels = {"paper": "Paper", "glass": "Glass"}
    if kinds is not None:
        flow._default_sensor_kinds = kinds
    captured: dict[str, Any] = {}

    def _create_entry(**kwargs: Any) -> dict:
        captured.update(kwargs)
        return kwargs

    flow.async_create_entry = _create_entry  # type: ignore[method-assign,assignment]
    asyncio.run(flow.finish())
    return captured["options"].get(CONF_SENSORS, [])


def test_both_default_sets_are_created_by_default() -> None:
    assert [s[CONF_NAME] for s in _finish_options(None, [])] == [
        "Paper",
        "Glass",
        *NEW_SENSOR_NAMES,
    ]


def test_only_the_legacy_default_sensors() -> None:
    assert [s[CONF_NAME] for s in _finish_options([KIND_LEGACY], [])] == [
        "Paper",
        "Glass",
    ]


def test_only_the_new_default_sensors() -> None:
    assert [s[CONF_NAME] for s in _finish_options([KIND_NEW], [])] == list(
        NEW_SENSOR_NAMES
    )


def test_default_sensors_can_be_switched_off() -> None:
    assert _finish_options([], []) == []


# ---------------------------------------------------------------------------
# cascading_select: one level per view
#
# The whole cascade used to live on the single argument form. Only the widest
# level could be populated up front — every deeper level needs the choices above
# it — so the rest rendered as free text and the user had to submit an
# incomplete form, and read the validation error it produced, once per level
# just to reveal the next dropdown (#7419).
# ---------------------------------------------------------------------------


def _register_cascade_source(name: str, choices, levels=("one", "two", "three")):
    """Install a throwaway cascading_select source under ``name``.

    ``choices`` is called as ``choices(field, selections)``; raising from it
    stands in for an unreachable provider.
    """
    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.config_params import cascading_select

    class _Source(BaseSource):
        TITLE = name
        PARAMS = (cascading_select(*levels),)

        @classmethod
        def get_choices(cls, field, selections):
            return choices(field, selections)

    module = types.ModuleType(f"waste_collection_schedule.source.{name}")
    module.Source = _Source  # type: ignore[attr-defined]
    sys.modules[f"waste_collection_schedule.source.{name}"] = module
    return module


def _cascade_flow(source_name: str):
    """A flow parked on ``source_name``, with async_show_form captured."""
    flow = WasteCollectionConfigFlow()
    flow.hass = cast(Any, _StubHass())
    flow._source = source_name
    flow._id = source_name
    flow._extra_info_default_params = {}
    shown: list[dict] = []

    def _show_form(**kwargs):
        shown.append(kwargs)
        return kwargs

    flow.async_show_form = _show_form  # type: ignore[method-assign,assignment]
    return flow, shown


def _shown_fields(form: Mapping) -> list[str]:
    return [
        str(getattr(marker, "schema", marker)) for marker in form["data_schema"].schema
    ]


def test_a_cascade_asks_for_one_level_per_view() -> None:
    picked = {"one": "A", "two": "B", "three": "C"}

    def choices(field, selections):
        # Mirrors the contract: a level is only offered once everything above it
        # has been answered.
        levels = ["one", "two", "three"]
        for level in levels:
            if level == field:
                return [picked[level], "other"]
            if not selections.get(level):
                return []
        return []

    _register_cascade_source("cascade_happy", choices)
    flow, shown = _cascade_flow("cascade_happy")

    form = asyncio.run(flow.async_step_args())
    assert _shown_fields(form) == ["one"]

    form = asyncio.run(flow.async_step_args({"one": "A"}))
    assert _shown_fields(form) == ["two"]

    form = asyncio.run(flow.async_step_args({"two": "B"}))
    assert _shown_fields(form) == ["three"]

    # Answering the last level hands over to the ordinary argument form. The
    # settled levels are NOT offered again: re-opening "one" there would let a
    # user invalidate "two"/"three" underneath it with no way to notice.
    form = asyncio.run(flow.async_step_args({"three": "C"}))
    assert _shown_fields(form) == [CONF_SOURCE_CALENDAR_TITLE]
    assert flow._cascade_selections == picked
    assert len(shown) == 4

    # ...and they are shown as text instead, so the user still sees what the
    # entry is about to be created from. That view has its own step, whose
    # description is the address and nothing else — no "configure your service
    # provider" blurb, no source HOWTO, both already answered by the cascade.
    assert form.get("step_id") == "cascade_confirm"
    placeholders = form.get("description_placeholders")
    assert placeholders is not None
    assert list(placeholders) == ["cascade_summary"]
    description_placeholders = form.get("description_placeholders")
    assert description_placeholders is not None
    summary = description_placeholders["cascade_summary"]
    assert isinstance(summary, str)
    for level, value in picked.items():
        # A markdown list item per level: the description is rendered as
        # markdown, where bare newlines would run the levels into one line.
        assert f"- **{level.capitalize()}:** {value}" in summary
    assert len(summary.splitlines()) == len(picked)


def test_the_confirmation_step_is_translated() -> None:
    # It is a fixed step id, so it needs a hand-maintained entry in every
    # shipped language or the view renders with raw keys.
    import json
    from pathlib import Path

    base = Path(__file__).resolve().parent.parent / (
        "custom_components/waste_collection_schedule/translations"
    )
    for lang in ("en", "de", "fr", "it", "nl", "sl", "da"):
        step = json.loads((base / f"{lang}.json").read_text(encoding="utf-8"))
        step = step["config"]["step"]["cascade_confirm"]
        assert step["description"] == "{cascade_summary}"
        assert step["data"][CONF_SOURCE_CALENDAR_TITLE]


def test_settled_cascade_levels_are_merged_back_into_the_submission() -> None:
    # They are not on the form, so nothing else would carry them into the entry.
    def choices(field, selections):
        levels = ["one", "two", "three"]
        for level in levels:
            if level == field:
                return ["A", "B", "C"]
            if not selections.get(level):
                return []
        return []

    _register_cascade_source("cascade_merge", choices)
    flow, _shown = _cascade_flow("cascade_merge")

    asyncio.run(flow.async_step_args())
    asyncio.run(flow.async_step_args({"one": "A"}))
    asyncio.run(flow.async_step_args({"two": "B"}))
    asyncio.run(flow.async_step_args({"three": "C"}))

    captured: dict = {}

    async def _validate(source, args_input, module):
        captured.update(args_input)
        return {}, {}, {}

    flow._WasteCollectionConfigFlow__validate_args_user_input = _validate  # type: ignore[attr-defined]
    flow.async_step_flow_type = lambda user_input=None: _done()  # type: ignore[method-assign,assignment]

    async def _done():
        return {"type": "done"}

    asyncio.run(flow.async_step_args({CONF_SOURCE_CALENDAR_TITLE: "Bins"}))

    assert captured["one"] == "A"
    assert captured["two"] == "B"
    assert captured["three"] == "C"


def test_a_cascade_level_with_no_options_is_skipped() -> None:
    # The cascading_select contract: a level that returns [] does not apply to
    # the current selection, so the wizard must step over it rather than
    # showing an empty dropdown.
    def choices(field, selections):
        if field == "one":
            return ["A"]
        if field == "two":
            return []  # not applicable
        return ["C"] if selections.get("one") else []

    _register_cascade_source("cascade_skips", choices)
    flow, _shown = _cascade_flow("cascade_skips")

    form = asyncio.run(flow.async_step_args())
    assert _shown_fields(form) == ["one"]

    form = asyncio.run(flow.async_step_args({"one": "A"}))
    assert _shown_fields(form) == ["three"]
    assert "two" not in flow._cascade_selections


def test_an_unreachable_cascade_falls_back_to_the_plain_form() -> None:
    # A dead provider must not dead-end the flow: the user still gets the
    # ordinary form (free text), which is what they had before the wizard.
    def choices(field, selections):
        raise RuntimeError("provider down")

    _register_cascade_source("cascade_down", choices)
    flow, _shown = _cascade_flow("cascade_down")

    form = asyncio.run(flow.async_step_args())

    assert set(_shown_fields(form)) == {
        CONF_SOURCE_CALENDAR_TITLE,
        "one",
        "two",
        "three",
    }


def test_a_source_without_a_cascade_still_gets_one_form() -> None:
    schema = _arg_schema("koppl_at")

    assert _field_names(schema) == {CONF_SOURCE_CALENDAR_TITLE}


def test_a_cascade_that_breaks_mid_way_keeps_what_was_answered() -> None:
    # Losing the levels already picked would send the user back to the start of
    # an address they had half-entered.
    def choices(field, selections):
        if field == "one":
            return ["A"]
        raise RuntimeError("provider down")

    _register_cascade_source("cascade_half", choices)
    flow, _shown = _cascade_flow("cascade_half")

    asyncio.run(flow.async_step_args())
    form = asyncio.run(flow.async_step_args({"one": "A"}))

    assert set(_shown_fields(form)) == {
        CONF_SOURCE_CALENDAR_TITLE,
        "one",
        "two",
        "three",
    }
    assert flow._extra_info_default_params == {"one": "A"}


def _settled_cascade(name: str):
    """A flow parked on the closing view, with all three levels answered."""

    def choices(field, selections):
        levels = ["one", "two", "three"]
        for level in levels:
            if level == field:
                return ["A", "B", "C"]
            if not selections.get(level):
                return []
        return []

    _register_cascade_source(name, choices)
    flow, shown = _cascade_flow(name)

    asyncio.run(flow.async_step_args())
    asyncio.run(flow.async_step_args({"one": "A"}))
    asyncio.run(flow.async_step_args({"two": "B"}))
    form = asyncio.run(flow.async_step_args({"three": "C"}))
    assert form.get("step_id") == "cascade_confirm"

    return flow, shown


def test_an_error_on_a_settled_level_re_opens_the_cascade() -> None:
    # The closing view has no input for a settled level, so an error naming one
    # would bind to a field that is not on the form: nothing renders, and the
    # user is asked to resubmit a form that never says what is wrong. The lists
    # can also go stale between the wizard reading them and the fetch, so this
    # is reachable however carefully the levels were picked.
    flow, _shown = _settled_cascade("cascade_stale")

    async def _validate(source, args_input, module):
        return (
            {"three": "invalid_arg"},
            {"invalid_arg_message": "no schedule for C"},
            {},
        )

    flow._WasteCollectionConfigFlow__validate_args_user_input = _validate  # type: ignore[attr-defined]

    form = asyncio.run(flow.async_step_args({CONF_SOURCE_CALENDAR_TITLE: "Bins"}))

    # Back on the ordinary argument form, with every level offered again - the
    # blamed one has to be changeable, and the levels above it decide what it
    # may be changed to.
    assert form.get("step_id") == "args_cascade_stale"
    assert set(_shown_fields(form)) == {
        CONF_SOURCE_CALENDAR_TITLE,
        "one",
        "two",
        "three",
    }
    assert form.get("errors") == {"three": "invalid_arg"}
    # invalid_arg's text is "Argument is invalid: {invalid_arg_message}", so the
    # placeholder has to survive the switch back to that step.
    description_placeholders = form.get("description_placeholders")
    assert description_placeholders is not None
    assert description_placeholders["invalid_arg_message"] == ("no schedule for C")
    # Still the user's own answers, not a blank form.
    assert flow._extra_info_default_params == {"one": "A", "two": "B", "three": "C"}


def test_an_error_elsewhere_keeps_the_closing_view() -> None:
    # Only an error the closing view cannot show re-opens the cascade. A fetch
    # error, or one naming a field that IS on the form, renders where it is and
    # must not throw the settled levels back at the user.
    flow, _shown = _settled_cascade("cascade_base_error")

    async def _validate(source, args_input, module):
        return {"base": "fetch_error"}, {"fetch_error_message": "boom"}, {}

    flow._WasteCollectionConfigFlow__validate_args_user_input = _validate  # type: ignore[attr-defined]

    form = asyncio.run(flow.async_step_args({CONF_SOURCE_CALENDAR_TITLE: "Bins"}))

    assert form.get("step_id") == "cascade_confirm"
    assert _shown_fields(form) == [CONF_SOURCE_CALENDAR_TITLE]
    assert form.get("errors") == {"base": "fetch_error"}


# ---------------------------------------------------------------------------
# The wizard is generic, so it also takes over the flow for the cascading_select
# sources that were already shipping. These drive it against the real ones,
# replaying each source's recorded get_choices walk (tests/fixtures/<source>/
# _choices.json), so the contract is checked against live-recorded provider
# responses rather than a synthetic stand-in.
# ---------------------------------------------------------------------------


def _walk_real_cascade(module_name: str, context: dict | None = None):
    """Run the wizard against a recorded source, answering as the walk records.

    Returns (fields asked one per view, final form).
    """
    import json

    import cassette  # tests/ is only on sys.path at runtime

    path = os.path.join(
        os.path.dirname(__file__), "fixtures", module_name, "_choices.json"
    )
    with open(path, encoding="utf-8") as fh:
        meta = json.load(fh)
    assert meta.get("widget") == "cascading_select"

    importlib.import_module(f"waste_collection_schedule.source.{module_name}")
    flow, _shown = _cascade_flow(module_name)
    # What the source needs but the cascade does not ask for: abfall_io keys
    # every lookup on `key`, which the user gets from the region they picked.
    flow._extra_info_default_params = dict(
        meta["context"] if context is None else context
    )

    asked: list[str] = []
    with cassette.replaying(path):
        form = asyncio.run(flow.async_step_args())
        for _ in range(len(meta["fields"]) + 1):
            fields = _shown_fields(form)
            # A cascade view is one dropdown and nothing else; anything wider is
            # the ordinary argument form, which ends the walk.
            if len(fields) != 1 or fields == [CONF_SOURCE_CALENDAR_TITLE]:
                break
            field = fields[0]
            asked.append(field)
            form = asyncio.run(
                flow.async_step_args({field: str(meta["expected"][field])})
            )

    return asked, form, meta


def test_the_wizard_walks_a_recorded_cascade_one_level_per_view() -> None:
    for module_name in (
        "kiedysmieci_info",
        "aw_harburg_de",
        "beachwood_oh_us",
        "luxembourg_lu",
    ):
        asked, form, meta = _walk_real_cascade(module_name)

        # Every level the recording resolved was asked for on its own view, in
        # declaration order, and the walk ended on the confirmation.
        assert asked == [f for f in meta["fields"] if f in meta["expected"]], (
            module_name
        )
        assert form.get("step_id") == "cascade_confirm", module_name
        assert _shown_fields(form) == [CONF_SOURCE_CALENDAR_TITLE], module_name


def test_a_cascade_keyed_on_a_non_level_param_still_walks() -> None:
    # abfall_io (41 regions) and app_abfallplus_de (145) resolve nothing without
    # a param that is not a cascade level - the service `key` / `app_id` that
    # the region pre-fills. Passing get_choices only the levels made it return
    # [] at every step, so the wizard skipped itself and silently handed back
    # the old single form.
    asked, form, _meta = _walk_real_cascade("abfall_io")

    # f_id_kommune is absent because this recorded service fixes its kommune and
    # returns [] for that level, which the cascade contract says to skip.
    assert asked == ["f_id_bezirk", "f_id_strasse", "f_id_strasse_hnr"]
    assert form.get("step_id") == "cascade_confirm"

    # ...and without the key, every level returns [] - which is what the wizard
    # did with it before, and is why it has to be passed through.
    asked, form, _meta = _walk_real_cascade("abfall_io", context={})

    assert asked == []
    assert form.get("step_id") == "args_abfall_io"


def test_a_skipped_level_is_not_offered_on_the_closing_form() -> None:
    # A level that returns no options does not apply to this selection, and the
    # wizard steps over it. It is settled just as much as an answered one: left
    # on the closing form it comes back as an empty text box, offering exactly
    # what was stepped over (app_abfallplus_de skips bundesland/landkreis for
    # apps that fix them).
    def choices(field, selections):
        if field == "two":
            return []  # not applicable
        if field == "one":
            return ["A"]
        return ["C"] if selections.get("one") else []

    _register_cascade_source("cascade_skip_hidden", choices)
    flow, _shown = _cascade_flow("cascade_skip_hidden")

    asyncio.run(flow.async_step_args())
    form = asyncio.run(flow.async_step_args({"one": "A"}))
    assert _shown_fields(form) == ["three"]
    form = asyncio.run(flow.async_step_args({"three": "C"}))

    assert form.get("step_id") == "cascade_confirm"
    assert _shown_fields(form) == [CONF_SOURCE_CALENDAR_TITLE]
    assert "two" in flow._cascade_omitted()
    # ...and it contributes nothing to the entry, rather than an empty string.
    assert "two" not in flow._cascade_values()
    # Nor is it listed in the summary, where a blank line would read as
    # something the user failed to fill in.
    assert (
        "two"
        not in (
            (form.get("description_placeholders") or {}).get("cascade_summary") or ""
        ).lower()
    )


def test_a_skipped_level_keeps_a_value_the_region_pre_filled() -> None:
    # Skipping must not drop it: it is not asked for because it is already
    # decided, and the entry still needs it.
    def choices(field, selections):
        return ["A"] if field == "one" else []

    _register_cascade_source("cascade_skip_prefilled", choices)
    flow, _shown = _cascade_flow("cascade_skip_prefilled")
    flow._extra_info_default_params = {"two": "pinned"}

    asyncio.run(flow.async_step_args())
    asyncio.run(flow.async_step_args({"one": "A"}))

    assert flow._cascade_values() == {"one": "A", "two": "pinned"}


def test_an_inert_cascade_leaves_every_level_editable() -> None:
    # Every level inapplicable means the cascade never engaged - a source whose
    # lookup key is not known yet (abfall_io before `key`). Nothing is settled,
    # so hiding the levels would leave a form with no address fields at all.
    def choices(field, selections):
        return []

    _register_cascade_source("cascade_inert", choices)
    flow, _shown = _cascade_flow("cascade_inert")

    form = asyncio.run(flow.async_step_args())

    assert form.get("step_id") == "args_cascade_inert"
    assert set(_shown_fields(form)) == {
        CONF_SOURCE_CALENDAR_TITLE,
        "one",
        "two",
        "three",
    }


def test_the_summary_shows_labels_not_stored_values() -> None:
    # An option may be a (label, value) pair and it is the value that is stored,
    # so a summary built from the selections shows abfall_io's numeric ids where
    # the user picked a municipality by name.
    def choices(field, selections):
        levels = ["one", "two", "three"]
        for level in levels:
            if level == field:
                return [(f"{level.capitalize()} Name", f"{level}-id-42")]
            if not selections.get(level):
                return []
        return []

    _register_cascade_source("cascade_labels", choices)
    flow, _shown = _cascade_flow("cascade_labels")

    asyncio.run(flow.async_step_args())
    asyncio.run(flow.async_step_args({"one": "one-id-42"}))
    asyncio.run(flow.async_step_args({"two": "two-id-42"}))
    form = asyncio.run(flow.async_step_args({"three": "three-id-42"}))

    description_placeholders = form.get("description_placeholders")
    assert description_placeholders is not None
    summary = description_placeholders["cascade_summary"]
    assert isinstance(summary, str)
    for level in ("one", "two", "three"):
        assert f"{level.capitalize()} Name" in summary
        assert f"{level}-id-42" not in summary
    # The stored value is still what reaches the entry.
    assert flow._cascade_values() == {
        "one": "one-id-42",
        "two": "two-id-42",
        "three": "three-id-42",
    }


def test_the_closing_step_labels_every_field_it_can_show() -> None:
    # cascade_confirm is a fixed step id, so its labels are hand-maintained
    # while args_<id> is generated. Any non-cascade param of a cascading source
    # can appear on that form (stadt_kerpen_de's waste-type selection is the
    # case that shows it), and an unlabelled field renders as its raw name.
    # Computed from the sources so a new cascading source cannot quietly add a
    # param that loses its label.
    import json
    from pathlib import Path

    from waste_collection_schedule.source import __path__ as source_path

    extras = {CONF_SOURCE_CALENDAR_TITLE}
    for module_path in sorted(Path(source_path[0]).glob("*.py")):
        if module_path.stem.startswith("_"):
            continue
        try:
            module = importlib.import_module(
                f"waste_collection_schedule.source.{module_path.stem}"
            )
        except Exception:
            continue
        params = getattr(getattr(module, "Source", None), "PARAMS", None)
        if not params or not any(p.widget == "cascading_select" for p in params):
            continue
        extras.update(
            field
            for param in params
            if param.widget != "cascading_select"
            for field in param.fields
        )

    base = Path(__file__).resolve().parent.parent / (
        "custom_components/waste_collection_schedule/translations"
    )
    for lang in ("en", "de", "fr", "it", "nl", "sl", "da"):
        labels = json.loads((base / f"{lang}.json").read_text(encoding="utf-8"))
        labels = labels["config"]["step"]["cascade_confirm"]["data"]
        missing = sorted(extras - set(labels))
        assert not missing, (
            f"{lang}.json: cascade_confirm.data has no label for {missing}. "
            "The closing view can show these, and an unlabelled field renders "
            "as its raw field name. Add them by hand - the args_* sections are "
            "generated, this one is not."
        )


def _flow_type_schema_and_choice(submitted: dict | None):
    flow = object.__new__(WasteCollectionConfigFlow)
    flow._title = "t"
    flow._args_data = {}
    flow._options = {}
    flow._sensor_type_labels = {"paper": "Paper"}
    captured: dict[str, Any] = {}

    def _show_form(**kwargs: Any) -> dict:
        captured["schema"] = kwargs["data_schema"]
        return kwargs

    def _create_entry(**kwargs: Any) -> dict:
        captured["options"] = kwargs["options"]
        return kwargs

    flow.async_show_form = _show_form  # type: ignore[method-assign,assignment]
    flow.async_create_entry = _create_entry  # type: ignore[method-assign,assignment]
    asyncio.run(flow.async_step_flow_type(submitted))
    return captured


def test_flow_type_offers_both_default_sets_preselected() -> None:
    schema = _flow_type_schema_and_choice(None)["schema"]
    marker, validator = _marker_and_validator(schema, "default_sensors")
    assert marker.default() == [KIND_LEGACY, KIND_NEW]
    assert validator.config["multiple"] is True
    assert validator.config["translation_key"] == "default_sensors"


def test_flow_type_choice_decides_which_default_sets_are_created() -> None:
    def names(submitted: dict) -> list[str]:
        options = _flow_type_schema_and_choice(submitted)["options"]
        return [s[CONF_NAME] for s in options.get(CONF_SENSORS, [])]

    assert names({"default_sensors": [KIND_NEW]}) == list(NEW_SENSOR_NAMES)
    assert names({"default_sensors": []}) == []
    assert names({}) == ["Paper", *NEW_SENSOR_NAMES]  # untouched = both


# Catalogue creation is shared by setup and later enablement.


def test_predefined_sensors_have_stable_origins_and_semantic_defaults():
    sensors = build_default_sensors([KIND_LEGACY, KIND_NEW], {"paper": "Paper"})
    paper, upcoming, days, fetched = sensors
    assert (
        paper["id"],
        paper["origin"],
        paper["types"],
        paper["state_format"],
        paper["language"],
    ) == ("type_paper", "type:paper", ["paper"], "relative", "auto")
    assert (upcoming["id"], upcoming["state_format"], upcoming["types"]) == (
        "next_collection",
        "types",
        [],
    )
    assert days["kind"] == "days_to"
    assert fetched["kind"] == "last_update"


def test_renamed_catalogue_sensor_is_not_created_again():
    existing = build_default_sensors([KIND_LEGACY], {"paper": "Paper"})
    existing[0]["name"] = "My blue bin"
    assert build_default_sensors(
        [KIND_LEGACY], {"paper": "Paper", "glass": "Glass"}, existing
    )[0]["types"] == ["glass"]
    assert build_default_sensors([KIND_LEGACY], {"paper": "Paper"}, existing) == []


# --- a successful reconfigure ------------------------------------------------


@pytest.mark.asyncio
async def test_reconfigure_keeps_the_title_and_updates_the_arguments(ha) -> None:
    from sensor_fixtures import entry_for

    entry = entry_for(ha, {})
    old_args = {"type": "Paper", "dates": ["2099-01-01"]}
    ha.config_entries.async_update_entry(
        entry, title="Grandma", data={"name": "static", "args": old_args}
    )
    flow = WasteCollectionConfigFlow()
    flow.hass = ha
    flow.context = {"source": "reconfigure", "entry_id": entry.entry_id}

    new_args = {"type": "Paper", "dates": ["2099-02-02"]}
    result = cast(Any, await flow.async_step_reconfigure(dict(new_args)))

    assert (result["type"], result["reason"]) == ("abort", "reconfigure_successful")
    assert entry.data["args"] == new_args
    assert entry.title == "Grandma"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("default", "customize"), [(True, True), (False, False), (True, False)]
)
async def test_rsag_dynamic_options(ha, monkeypatch, default, customize):
    from datetime import date

    from waste_collection_schedule import Collection
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.source import rsag_de

    request = Mock()
    request.return_value.json.return_value = [
        {"name": "Papiertonne 4-wö.", "wastetype_id": 6, "selected_default": default},
        {"name": "Neue Sonderabfuhr", "wastetype_id": 99},
    ]
    monkeypatch.setattr(rsag_de, "_WASTE_TYPES", request)
    fetched = []

    def fetch(self):
        fetched.append(self.params["waste_type_ids"])
        return [Collection(date(2099, 1, 1), waste_type=wt.PAPER)]

    monkeypatch.setattr(rsag_de.Source, "fetch", fetch)
    form = await _open_setup_form(ha, "Germany", rsag_de.Source.TITLE)
    assert _field_names(form["data_schema"]) == {
        "city",
        "street",
        CONF_SOURCE_CALENDAR_TITLE,
    }
    submit = ha.config_entries.flow.async_configure
    flow_id = form["flow_id"]
    address = dict(rsag_de.Source.TEST_CASES["Königswinter, Winzerstraße"])
    details = await submit(flow_id, address)
    assert details["step_id"] == "flow_type"
    assert not fetched
    step = await submit(flow_id, {"show_customize_config": customize})
    if not customize and default:
        assert step["data"]["args"] == {**address, "waste_type_ids": ["6"]}
        assert fetched[0] == ["6"]
        return
    assert not fetched
    schema = step["data_schema"]
    assert _field_names(schema) == {"waste_type_ids"}
    marker, selector = _marker_and_validator(schema, "waste_type_ids")
    assert isinstance(marker, vol.Required)
    assert marker.description["suggested_value"] == (["6"] if default else [])
    assert selector.config["multiple"]
    assert selector.config["options"] == [
        {"label": "Papiertonne 4-wö.", "value": "6"},
        {"label": "Neue Sonderabfuhr", "value": "99"},
    ]
    empty = await submit(flow_id, {"waste_type_ids": []})
    assert empty["errors"] == {"waste_type_ids": "invalid_arg"}
    assert _suggested_value(empty, "waste_type_ids") == []
    step = await submit(flow_id, {"waste_type_ids": ["99"]})
    assert fetched[0] == ["99"]
    if customize:
        assert step["step_id"] == "waste_types"
        paper = wt.display_name(wt.PAPER, ha.config.language)
        assert _field_names(step["data_schema"]) == {paper, "types"}
        _, mode = _marker_and_validator(step["data_schema"], paper)
        assert mode.config["options"] == ["standard", "individual"]
        step = await submit(flow_id, {paper: "individual"})
        assert step["step_id"] == "customize"
        assert "show" not in _field_names(step["data_schema"])
        step = await submit(flow_id, {"alias": "My paper"})
        assert step["options"]["customize"]["paper"]["alias"] == "My paper"
    assert step["data"]["args"] == {**address, "waste_type_ids": ["99"]}
    request.assert_called_once()


@pytest.mark.asyncio
async def test_rsag_address_retry_keeps_custom_selection(ha, monkeypatch):
    from waste_collection_schedule.source.rsag_de import Source

    monkeypatch.setattr(
        Source,
        "get_multi_choices",
        Mock(return_value=[("Bin", "6", True), ("Container", "12", False)]),
    )
    monkeypatch.setattr(
        Source, "fetch", Mock(side_effect=SourceArgumentNotFound("street", "Typo"))
    )
    form = await _open_setup_form(ha, "Germany", Source.TITLE)
    submit = ha.config_entries.flow.async_configure
    flow_id = form["flow_id"]
    address = Source.TEST_CASES["Siegburg, Annostraße"]
    await submit(flow_id, {**address, "street": "Typo"})
    await submit(flow_id, {"show_customize_config": True})
    error = await submit(flow_id, {"waste_type_ids": ["12"]})
    assert error["errors"] == {"street": "invalid_arg"}
    corrected = await submit(flow_id, dict(address))
    assert _suggested_value(corrected, "waste_type_ids") == ["12"]


@pytest.mark.asyncio
async def test_rsag_later_customization_only_styles_fetched_types(ha, monkeypatch):
    from sensor_fixtures import entry_for
    from waste_collection_schedule.source.rsag_de import Source

    from custom_components.waste_collection_schedule.sensor_options import (
        SensorOptionsFlow,
    )

    entry = entry_for(ha, {})
    args = {**Source.TEST_CASES["Königswinter, Winzerstraße"], "waste_type_ids": ["6"]}
    ha.config_entries.async_update_entry(entry, data={"name": "rsag_de", "args": args})
    shell = Mock(
        _source=Source(**args),
        type_candidates={"paper": {("paper", "Papier")}},
        display_language="de",
        raw_labels=[],
    )
    manager = Mock(type_labels={"paper": "Papier", "glass": "Glass"})
    manager.coordinator.shell = shell
    monkeypatch.setattr(SensorOptionsFlow, "manager", property(lambda self: manager))
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_waste_types()
    assert len(flow._overview_rows) == 1
    field, row = next(iter(flow._overview_rows.items()))
    assert row[1] == "paper"
    _, mode = _marker_and_validator(form["data_schema"], field)
    assert mode.config["options"] == ["standard", "individual"]


@pytest.mark.asyncio
async def test_rsag_reconfigure(ha, monkeypatch):
    from datetime import date

    from sensor_fixtures import entry_for
    from waste_collection_schedule import Collection
    from waste_collection_schedule.source.rsag_de import Source

    choices = Mock(return_value=[("Bin", "6", True), ("Container", "12", False)])
    monkeypatch.setattr(Source, "get_multi_choices", choices)
    monkeypatch.setattr(
        Source, "fetch", lambda self: [Collection(date(2099, 1, 1), "Papier")]
    )
    entry = entry_for(ha, {})
    args = dict(Source.TEST_CASES["Siegburg, Annostraße"])
    ha.config_entries.async_update_entry(entry, data={"name": "rsag_de", "args": args})
    flow = WasteCollectionConfigFlow()
    flow.hass = ha
    flow.context = {"source": "reconfigure", "entry_id": entry.entry_id}
    form = cast(Any, await flow.async_step_reconfigure())
    assert _suggested_value(form, "waste_type_ids") == ["6", "12"]
    empty = cast(Any, await flow.async_step_reconfigure({**args, "waste_type_ids": []}))
    assert empty["errors"]["waste_type_ids"] == "invalid_arg"
    assert _suggested_value(empty, "waste_type_ids") == []
    missing = cast(Any, await flow.async_step_reconfigure(dict(args)))
    assert missing["errors"]["waste_type_ids"] == "invalid_arg"
    assert _suggested_value(missing, "waste_type_ids") == []
    updated = {**args, "waste_type_ids": ["12"]}
    await flow.async_step_reconfigure(updated)
    assert entry.data["args"] == updated
    choices.assert_called_once()
    form = cast(Any, await flow.async_step_reconfigure())
    assert _suggested_value(form, "waste_type_ids") == ["12"]


@pytest.mark.asyncio
async def test_rsag_choice_failure(ha, monkeypatch):
    from waste_collection_schedule.source.rsag_de import Source

    monkeypatch.setattr(
        Source, "get_multi_choices", Mock(side_effect=ConnectionError("offline"))
    )
    form = await _open_reconfigure_form(
        ha,
        "rsag_de",
        {**Source.TEST_CASES["Siegburg, Annostraße"], "waste_type_ids": ["12"]},
    )
    assert form["errors"]["base"] == "fetch_error"
    assert _suggested_value(form, "waste_type_ids") == ["12"]


def test_every_abort_reason_has_a_text_in_every_language() -> None:
    """The frontend shows the raw key of an abort reason that has no text."""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    integration = root / "custom_components/waste_collection_schedule"
    code = (integration / "config_flow.py").read_text(encoding="utf-8")
    reasons = set(re.findall(r'\breason="(\w+)"', code))
    assert "reconfigure_successful" in reasons
    # Raised inside Home Assistant by _abort_if_unique_id_configured().
    reasons.add("already_configured")

    # A new language starts as a template; translations/ is generated after the
    # merge, so check the templates too to catch a gap in the language's own PR.
    translations = sorted((integration / "translations").glob("*.json"))
    templates = sorted((root / "translation_templates").glob("*.json"))
    assert translations and templates
    for path in translations + templates:
        texts = json.loads(path.read_text(encoding="utf-8"))["config"]["abort"]
        missing = sorted(reason for reason in reasons if not texts.get(reason))
        assert not missing, (
            f"{path.relative_to(root)}: config.abort has no text for {missing}"
        )


# --- coords() ("map") rendered as LocationSelector ---------------------------


def test_coords_renders_as_single_location_selector_and_prefills() -> None:
    schema = _build_schema_from_params(
        [coords(lat="latitude", lon="longitude")],
        pre_filled={"latitude": "-36.7585", "longitude": 144.2818},
        args_input=None,
        include_title=False,
    )

    assert [str(k) for k in schema.schema] == ["location"]
    marker, selector = _marker_and_validator(schema, "location")
    assert isinstance(selector, LocationSelector)
    assert marker.description == {
        "suggested_value": {"latitude": -36.7585, "longitude": 144.2818}
    }


def test_coords_avoids_location_key_collision() -> None:
    schema = _build_schema_from_params(
        [text_field("location", "Area"), coords(lat="lat", lon="lon")],
        pre_filled={"location": "North", "lat": 48.8768, "lon": 2.1875},
        args_input=None,
        include_title=False,
    )

    assert [str(k) for k in schema.schema] == ["location", "lat_lon"]
    marker, selector = _marker_and_validator(schema, "lat_lon")
    assert isinstance(selector, LocationSelector)
    assert marker.description == {
        "suggested_value": {"latitude": 48.8768, "longitude": 2.1875}
    }


@pytest.mark.asyncio
async def test_coords_setup_splits_location_selector_into_custom_fields(
    ha, monkeypatch
) -> None:
    from datetime import date

    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.collection import Collection
    from waste_collection_schedule.source.bendigo_vic_gov_au import Source

    seen: dict[str, Any] = {}

    def fake_fetch(self):
        seen.update(self.params)
        return [Collection(date(2099, 1, 1), wt.GENERAL_WASTE)]

    monkeypatch.setattr(Source, "fetch", fake_fetch)

    form = await _open_setup_form(ha, "Australia", Source.TITLE)
    assert [str(k) for k in form["data_schema"].schema] == [
        CONF_SOURCE_CALENDAR_TITLE,
        "location",
    ]
    _, selector = _marker_and_validator(form["data_schema"], "location")
    assert isinstance(selector, LocationSelector)

    step = await ha.config_entries.flow.async_configure(
        form["flow_id"],
        {"location": {"latitude": -36.7585, "longitude": 144.2818}},
    )
    assert step["type"] == "form"
    assert step["step_id"] == "flow_type"
    assert seen == {"latitude": -36.7585, "longitude": 144.2818}

    flow = ha.config_entries.flow._progress[form["flow_id"]]
    assert flow._args_data["args"] == {
        "latitude": -36.7585,
        "longitude": 144.2818,
    }


@pytest.mark.asyncio
async def test_coords_reconfigure_prefills_and_splits_point(ha, monkeypatch) -> None:
    from datetime import date

    from sensor_fixtures import entry_for
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.collection import Collection
    from waste_collection_schedule.source.rueil_malmaison_fr import Source

    monkeypatch.setattr(
        Source,
        "fetch",
        lambda self: [Collection(date(2099, 1, 1), wt.GENERAL_WASTE)],
    )

    entry = entry_for(ha, {})
    ha.config_entries.async_update_entry(
        entry,
        title="Rueil",
        data={
            "name": "rueil_malmaison_fr",
            "args": {"lat": "48.8768", "lon": "2.1875"},
        },
    )

    form = await ha.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    marker, selector = _marker_and_validator(form["data_schema"], "location")
    assert isinstance(selector, LocationSelector)
    assert marker.description == {
        "suggested_value": {"latitude": 48.8768, "longitude": 2.1875}
    }

    result = await ha.config_entries.flow.async_configure(
        form["flow_id"],
        {"location": {"latitude": 48.886, "longitude": 2.173}},
    )
    assert (result["type"], result["reason"]) == ("abort", "reconfigure_successful")
    assert entry.data["args"] == {"lat": 48.886, "lon": 2.173}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "args",
    [
        {},
        {
            "address": "100 Cedric Street, Stirling, WA, Australia",
            "location": {"latitude": -31.9034, "longitude": 115.832},
        },
    ],
    ids=["neither", "both"],
)
async def test_coords_in_alternatives_maps_validation_errors_to_location(
    ha, monkeypatch, args
) -> None:
    from waste_collection_schedule.source.stirling_wa_gov_au import Source

    fetch = Mock(return_value=[])
    monkeypatch.setattr(Source, "fetch", fetch)

    form = await _open_setup_form(ha, "Australia", Source.TITLE)
    _, selector = _marker_and_validator(form["data_schema"], "location")
    assert isinstance(selector, LocationSelector)

    form = await ha.config_entries.flow.async_configure(form["flow_id"], args)
    assert form["errors"] == {
        "address": "invalid_arg",
        "location": "invalid_arg",
    }
    fetch.assert_not_called()


@pytest.mark.asyncio
async def test_coords_in_alternatives_accepts_location_or_address(
    ha, monkeypatch
) -> None:
    from datetime import date

    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.collection import Collection
    from waste_collection_schedule.source.stirling_wa_gov_au import Source

    monkeypatch.setattr(
        Source,
        "fetch",
        lambda self: [Collection(date(2099, 1, 1), wt.GENERAL_WASTE)],
    )

    form = await _open_setup_form(ha, "Australia", Source.TITLE)
    step = await ha.config_entries.flow.async_configure(
        form["flow_id"],
        {"location": {"latitude": -31.9034, "longitude": 115.832}},
    )
    assert step["type"] == "form"
    assert step["step_id"] == "flow_type"
    flow = ha.config_entries.flow._progress[form["flow_id"]]
    assert flow._args_data["args"] == {"lat": -31.9034, "lon": 115.832}

    form2 = await _open_setup_form(ha, "Australia", Source.TITLE)
    step2 = await ha.config_entries.flow.async_configure(
        form2["flow_id"],
        {"address": "100 Cedric Street, Stirling, WA, Australia"},
    )
    assert step2["type"] == "form"
    assert step2["step_id"] == "flow_type"
    flow2 = ha.config_entries.flow._progress[form2["flow_id"]]
    assert flow2._args_data["args"] == {
        "address": "100 Cedric Street, Stirling, WA, Australia"
    }
