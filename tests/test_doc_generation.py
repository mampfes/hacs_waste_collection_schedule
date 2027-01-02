"""Tests for the BaseSource doc generator (doc_generator.render_source_doc).

New-architecture (BaseSource) sources derive their doc/source/<id>.md from
class metadata. These tests assert the generated markdown contains the
expected structural pieces (title, URL, each PARAMS field, an example block,
and the HOWTO text where present). They do NOT require a byte-identical match
to the hand-written files, because the prose around the structure varies.
"""

import calendar  # noqa: F401 — stdlib calendar must be imported FIRST
import importlib
import json
import os
import pathlib
import sys
from string import Formatter

import pytest
import yaml

# Ensure the inner package path is importable. As in tests/test_new_architecture.py,
# stdlib `calendar` is imported above BEFORE this path is added, because HA's
# calendar.py on this path would otherwise shadow the stdlib module.
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__),
        "../custom_components/waste_collection_schedule",
    ),
)

# doc_generator lives at the repo root (next to update_docu_links.py).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from doc_generator import (
    GENERATED_MD_HEADER,
    GENERATED_SECTION_NOTICE,
    render_source_doc,
)
from sensor_translations import apply_sensor_translations


def _body(doc: str) -> str:
    """Strip the generated-file HTML comment so structural asserts stay stable."""
    if doc.startswith("<!--"):
        return doc.split("-->", 1)[1].lstrip("\n")
    return doc


def _load_source(source_id: str):
    module = importlib.import_module(f"waste_collection_schedule.source.{source_id}")
    return module.Source


def test_field_term_resolves_label_and_help_independently():
    from waste_collection_schedule.config_params import text_field
    from waste_collection_schedule.field_terms import FieldTerm
    from waste_collection_schedule.waste_types import SUPPORTED_LANGUAGES

    term = FieldTerm(
        key="route",
        labels={"de": "Tour", "en": "Route", "fr": " "},
        descriptions={"en": "Your route", "fr": "Votre tournée"},
    )
    param = text_field("route_id", term=term)
    for lang in SUPPORTED_LANGUAGES:
        assert param.labels[lang]["route_id"] == ("Tour" if lang == "de" else "Route")
        assert param.descriptions[lang]["route_id"] == (
            "Votre tournée" if lang == "fr" else "Your route"
        )
    assert FieldTerm(key="route", labels={"en": "Route"}).descriptions == {}


@pytest.mark.parametrize(
    ("labels", "descriptions", "error"),
    [
        ({"de": "Tour"}, {}, "labels requires English"),
        ({"en": " "}, {}, "labels requires English"),
        ({"en": "Route"}, {"de": "Ihre Tour"}, "descriptions requires English"),
        ({"en": "Route", "zz": "Route"}, {}, "unsupported languages"),
    ],
)
def test_field_term_rejects_invalid_translations(labels, descriptions, error):
    from waste_collection_schedule.field_terms import FieldTerm

    with pytest.raises(ValueError, match=error):
        FieldTerm(key="route", labels=labels, descriptions=descriptions)


def test_cascade_confirmation_uses_source_fields(tmp_path, monkeypatch):
    from waste_collection_schedule import field_terms
    from waste_collection_schedule.config_params import dropdown, text_field

    import update_docu_links as generator

    monkeypatch.setattr(generator, "PACKAGE_DIR", tmp_path)
    monkeypatch.setattr(generator, "generate_base_source_doc", lambda *args: None)
    monkeypatch.setattr(generator, "update_sources_json", lambda countries: None)
    source = _load_source("stadt_kerpen_de")
    monkeypatch.setattr(
        source,
        "PARAMS",
        (
            *source.PARAMS,
            dropdown(
                "provider",
                [("Example Council", "abc")],
                label=field_terms.SERVICE_PROVIDER,
            ),
            text_field("rhythm", term=field_terms.COLLECTION_RHYTHM, optional=True),
        ),
    )
    _, sources = generator.get_source_by_file("stadt_kerpen_de")
    _, other = generator.get_source_by_file("kiertokapula_fi")
    output = tmp_path / "translations"
    output.mkdir()
    for lang in generator.LANGUAGES:
        original = (
            pathlib.Path(__file__).resolve().parents[1]
            / "custom_components"
            / "waste_collection_schedule"
            / "translations"
            / f"{lang}.json"
        )
        (output / original.name).write_bytes(original.read_bytes())
    generator.update_json({"Germany": sources, "Finland": other})
    for lang in generator.LANGUAGES:
        steps = json.loads((output / f"{lang}.json").read_text(encoding="utf-8"))[
            "config"
        ]["step"]
        confirm = steps["cascade_confirm_stadt_kerpen_de"]
        assert confirm["description"] == "{cascade_summary}"
        assert confirm["data"]["calendar_title"]
        assert confirm["data"]["f_abfallarten"]
        assert confirm["data"]["provider"] == field_terms.SERVICE_PROVIDER.labels[lang]
        assert (
            confirm["data_description"]["rhythm"]
            == field_terms.COLLECTION_RHYTHM.descriptions[lang]
        )
        assert "cascade_confirm_kiertokapula_fi" not in steps
    generator.update_json({"Finland": other})
    steps = json.loads((output / "en.json").read_text(encoding="utf-8"))["config"][
        "step"
    ]
    assert "cascade_confirm_stadt_kerpen_de" not in steps


@pytest.mark.parametrize("existing", [False, True])
def test_finnish_translation_seed_generates_provider_steps(
    tmp_path, monkeypatch, existing
):
    """A missing output is bootstrapped; an old output cannot hide UI updates."""
    import update_docu_links as generator

    monkeypatch.setattr(generator, "PACKAGE_DIR", tmp_path)
    monkeypatch.setattr(generator, "LANGUAGES", ["fi"])
    monkeypatch.setattr(generator, "update_sources_json", lambda countries: None)
    output = tmp_path / "translations" / "fi.json"
    if existing:
        output.parent.mkdir()
        output.write_text('{"title": "Old UI"}', encoding="utf-8")
    _, sources = generator.get_source_by_file("kiertokapula_fi")
    generator.update_json({"Finland": sources})
    translation = json.loads(output.read_text(encoding="utf-8"))
    steps = translation["config"]["step"]
    assert steps["user"]["title"] == "Valitse lähdetyyppi"
    assert steps["country"]["title"] == "Valitse maa"
    for step in ("args_kiertokapula_fi", "reconfigure_kiertokapula_fi"):
        assert steps[step]["data"]["username"] == "Käyttäjätunnus"
        assert steps[step]["data"]["password"] == "Salasana"
        assert "Kiertokapulan" in steps[step]["data_description"]["username"]


@pytest.mark.parametrize("lang", ["fi", "sv", "nb", "sk", "hr", "pl", "es", "eu", "hu"])
def test_ui_template_has_all_common_keys_and_matching_placeholders(lang):
    """Translation must not remove fields or break HA formatting variables."""
    root = pathlib.Path(__file__).resolve().parent.parent
    english = json.loads(
        (
            root / "custom_components/waste_collection_schedule/translations/en.json"
        ).read_text(encoding="utf-8")
    )
    translated = json.loads(
        (root / f"translation_templates/{lang}.json").read_text(encoding="utf-8")
    )
    # Compare the generated common UI on both sides, rather than a generated
    # English file against a seed which has not had the sensor strings applied.
    apply_sensor_translations(english, "en")
    apply_sensor_translations(translated, lang)
    english["config"]["step"] = {
        key: value
        for key, value in english["config"]["step"].items()
        if not key.startswith(("args_", "reconfigure_", "cascade_confirm_"))
    }

    def compare(reference, translated):
        if isinstance(reference, dict):
            assert reference.keys() == translated.keys()
            for key in reference:
                compare(reference[key], translated[key])
        else:
            assert isinstance(translated, str) and translated
            formatter = Formatter()
            expected = {field for _, field, _, _ in formatter.parse(reference) if field}
            actual = {field for _, field, _, _ in formatter.parse(translated) if field}
            assert expected == actual

    compare(english, translated)


@pytest.mark.parametrize(
    "lang",
    [
        "en",
        "de",
        "fr",
        "it",
        "nl",
        "sl",
        "da",
        "fi",
        "sv",
        "nb",
        "sk",
        "hr",
        "pl",
        "es",
        "eu",
        "hu",
    ],
)
def test_waste_type_overview_translation_survives_generation(lang):
    """The maintained overview strings must survive repeated generation."""
    root = pathlib.Path(__file__).resolve().parent.parent
    path = root / f"translation_templates/{lang}.json"
    if not path.exists():
        path = (
            root
            / f"custom_components/waste_collection_schedule/translations/{lang}.json"
        )
    translated = json.loads(path.read_text(encoding="utf-8"))
    expected_step = translated["options"]["step"]["waste_types"].copy()
    expected_setup = translated["config"]["step"]["waste_types"].copy()
    assert expected_setup["description"] != expected_step["description"]
    expected_selector = translated["selector"]["waste_type_mode"].copy()
    error_keys = ("invalid_waste_type_mode", "waste_type_selection_conflict")
    expected_errors = {key: translated["options"]["error"][key] for key in error_keys}
    for _ in range(2):
        apply_sensor_translations(translated, lang)
        assert translated["options"]["step"]["waste_types"] == expected_step
        assert translated["config"]["step"]["waste_types"] == expected_setup
        assert "customize_select" not in translated["config"]["step"]
        assert translated["selector"]["waste_type_mode"] == expected_selector
        assert {
            key: translated["options"]["error"][key] for key in error_keys
        } == expected_errors
        assert {
            key: translated["config"]["error"][key] for key in error_keys
        } == expected_errors


def test_waste_type_overview_translation_fallback():
    """Older UI files acquire a complete overview instead of the old form."""
    translated = {
        "config": {"step": {}},
        "options": {"step": {"waste_types": {"data": {"types": "Old label"}}}},
    }
    apply_sensor_translations(translated, "en")
    step = translated["options"]["step"]["waste_types"]
    assert step["data"]["types"] == "Advanced rule selection (optional)"
    assert step["description"]
    assert set(translated["selector"]["waste_type_mode"]["options"]) == {
        "disabled",
        "standard",
        "individual",
        "keep",
    }


def test_customize_reset_labels_survive_generation():
    from sensor_translations import CUSTOMIZE_RESET_LABELS

    for language in CUSTOMIZE_RESET_LABELS:
        translated = {"config": {"step": {}}, "options": {"step": {}}}
        apply_sensor_translations(translated, language)
        step = translated["options"]["step"]["customize"]
        assert step["data"]["reset_fields"]
        assert step["data_description"]["reset_fields"]
        assert step["data_description"]["color"]
        assert step["data"]["color"] == CUSTOMIZE_RESET_LABELS[language][5]
        selector = translated["selector"]["customize_reset_fields"]
        assert set(selector["options"]) == {
            "alias",
            "icon",
            "picture",
            "color",
            "dedicated_calendar_title",
            "day_offset",
        }
        apply_sensor_translations(translated, language)
        assert translated["selector"]["customize_reset_fields"] == selector
        assert translated["config"]["step"]["customize"] == step
        assert selector["options"] == {
            key: step["data"][key] for key in selector["options"]
        }
        assert translated["options"]["step"]["sensor_advanced"]["data"]["color"]


@pytest.mark.parametrize(
    "language",
    [
        "en",
        "de",
        "fr",
        "it",
        "nl",
        "sl",
        "da",
        "fi",
        "sv",
        "nb",
        "sk",
        "hr",
        "pl",
        "es",
        "eu",
        "hu",
    ],
)
def test_sensor_form_explains_that_a_custom_template_wins(language):
    """A custom state template replaces the state text, so the form says so (#8815)."""
    from sensor_translations import CUSTOM_TEMPLATE_HINTS

    translated = {"config": {"step": {}}, "options": {"step": {}}}
    apply_sensor_translations(translated, language)
    hint = CUSTOM_TEMPLATE_HINTS[language]
    assert hint.strip()
    # The language field is where a user wonders why the setting does nothing.
    assert translated["options"]["step"]["edit_sensor"]["data_description"] == {
        "language": hint
    }
    # The same hint sits on the template field that overrides it.
    advanced = translated["options"]["step"]["sensor_advanced"]
    assert advanced["data_description"] == {"value_template": hint}
    # The generated files carry the hint in every shipped language.
    for _ in range(2):
        apply_sensor_translations(translated, language)
        assert translated["options"]["step"]["edit_sensor"]["data_description"] == {
            "language": hint
        }
        assert translated["options"]["step"]["sensor_advanced"]["data_description"] == {
            "value_template": hint
        }


def test_custom_template_hints_cover_every_shipped_language():
    """A new UI language must not fall back to English for this hint."""
    import pathlib

    from sensor_translations import CUSTOM_TEMPLATE_HINTS

    root = pathlib.Path(__file__).resolve().parent.parent
    shipped = {
        path.stem
        for path in (
            root / "custom_components/waste_collection_schedule/translations"
        ).glob("*.json")
    }
    assert shipped == set(CUSTOM_TEMPLATE_HINTS)


def test_customize_reset_labels_match_form_fields():
    """Use actual form labels and remove the obsolete setup step."""
    translated = {
        "config": {
            "step": {
                "customize_select": {"title": "Old step"},
                "customize": {"data": {"alias": "Setup name", "picture": "Photo"}},
            }
        },
        "options": {
            "step": {
                "customize": {
                    "data": {"alias": "Display name", "color": "Old color label"}
                }
            }
        },
    }
    for _ in range(2):
        apply_sensor_translations(translated, "en")
        selector = translated["selector"]["customize_reset_fields"]["options"]
        assert selector["alias"] == "Display name"
        assert selector["picture"] == "Photo"
        assert selector["color"] == "Color"
        for context in ("config", "options"):
            step = translated[context]["step"]["customize"]
            assert {key: step["data"][key] for key in selector} == selector
            assert step["data_description"]["color"]
        assert "customize_select" not in translated["config"]["step"]


@pytest.mark.parametrize("language", ["de", "fr"])
@pytest.mark.parametrize("context", ["config", "options"])
def test_customize_form_translation_is_complete(language, context):
    """Keep every customization label, help text and formatting variable."""
    root = pathlib.Path(__file__).resolve().parent.parent
    directory = root / "custom_components/waste_collection_schedule/translations"
    english = json.loads((directory / "en.json").read_text(encoding="utf-8"))
    translated = json.loads(
        (directory / f"{language}.json").read_text(encoding="utf-8")
    )
    expected = english[context]["step"]["customize"]
    actual = json.loads(json.dumps(translated[context]["step"]["customize"]))

    def placeholders(value):
        return {field for _, field, _, _ in Formatter().parse(value) if field}

    for key in ("title", "description"):
        assert actual[key].strip()
        assert placeholders(actual[key]) == placeholders(expected[key])
    for group in ("data", "data_description"):
        assert actual[group].keys() == expected[group].keys()
        for key, value in actual[group].items():
            assert value.strip()
            assert placeholders(value) == placeholders(expected[group][key])

    for _ in range(2):
        apply_sensor_translations(translated, language)
        assert translated[context]["step"]["customize"] == actual


# (source_id, expects_howto)
_CONVERTED_SOURCES = [
    ("launceston_tas_gov_au", True),
    ("koppl_at", False),
    ("newcastle_nsw_gov_au", True),
    ("reading_gov_uk", False),
]


@pytest.mark.parametrize("source_id,expects_howto", _CONVERTED_SOURCES)
def test_render_contains_title_and_url(source_id, expects_howto):
    source_cls = _load_source(source_id)
    doc = render_source_doc(source_id, source_cls)

    assert doc.startswith(GENERATED_MD_HEADER)
    assert _body(doc).startswith(f"# {source_cls.TITLE}\n")
    assert source_cls.URL in doc


@pytest.mark.parametrize("source_id,expects_howto", _CONVERTED_SOURCES)
def test_render_contains_config_block(source_id, expects_howto):
    source_cls = _load_source(source_id)
    doc = render_source_doc(source_id, source_cls)

    assert "## Configuration via configuration.yaml" in doc
    assert f"- name: {source_id}" in doc


@pytest.mark.parametrize("source_id,expects_howto", _CONVERTED_SOURCES)
def test_render_contains_each_param_field(source_id, expects_howto):
    source_cls = _load_source(source_id)
    doc = render_source_doc(source_id, source_cls)

    assert "### Configuration Variables" in doc

    field_names = [
        field_name for param in source_cls.PARAMS for field_name in param.fields
    ]
    if field_names:
        for field_name in field_names:
            # Each field appears as a bold entry with a type/requirement line.
            assert f"**{field_name}**" in doc
            assert field_name.upper() in doc  # placeholder in the config block
    else:
        assert "No configuration arguments are required." in doc


@pytest.mark.parametrize("source_id,expects_howto", _CONVERTED_SOURCES)
def test_render_contains_example_block(source_id, expects_howto):
    source_cls = _load_source(source_id)
    doc = render_source_doc(source_id, source_cls)

    assert "## Example" in doc
    # The example must contain a fenced yaml block naming the source.
    example = doc.split("## Example", 1)[1]
    assert "```yaml" in example
    assert f"- name: {source_id}" in example


@pytest.mark.parametrize("source_id,expects_howto", _CONVERTED_SOURCES)
def test_render_howto_section_presence(source_id, expects_howto):
    source_cls = _load_source(source_id)
    doc = render_source_doc(source_id, source_cls)

    if expects_howto:
        assert "## How to get the source arguments" in doc
        howto_text = source_cls.HOWTO.get("en") or next(iter(source_cls.HOWTO.values()))
        # A distinctive fragment of the howto text should be present.
        assert howto_text.strip()[:20] in doc
    else:
        # Sources without a HOWTO must NOT emit the howto section.
        if not source_cls.HOWTO:
            assert "## How to get the source arguments" not in doc


def test_render_required_param_marked_required():
    """A required param renders as ``(required)``; the bold field name appears."""
    source_cls = _load_source("kwinana_wa_gov_au")
    doc = render_source_doc("kwinana_wa_gov_au", source_cls)
    assert "**address**" in doc
    assert "(required)" in doc


def test_render_no_args_block_when_no_params():
    """A source with empty PARAMS omits the ``args:`` block entirely."""
    source_cls = _load_source("koppl_at")
    doc = render_source_doc("koppl_at", source_cls)
    assert "args:" not in doc
    assert "No configuration arguments are required." in doc


def test_render_alternatives_source_renders_per_group():
    """An alternatives() source renders one config/example block per group.

    reading_gov_uk accepts a UPRN OR a postcode plus house name/number, so the
    doc must show both options, mark the fields as an alternative (not plain
    required/optional), and tell the user to provide exactly one group.
    """
    source_cls = _load_source("reading_gov_uk")
    doc = render_source_doc("reading_gov_uk", source_cls)

    # One labelled block per mutually-exclusive group.
    assert "### Using uprn" in doc
    assert "### Using postcode and housenameornumber" in doc
    # Grouped fields are marked as an alternative, not (required)/(optional).
    assert "*(string) (alternative)*" in doc
    # A summary line names the groups.
    assert "Provide one of: `uprn` or `postcode` + `housenameornumber`." in doc
    # The example shows a real value per group.
    assert "postcode: RG31 5PN" in doc

    # Canonical 2-space mapping indentation in every config block.
    assert "\n  sources:\n" in doc
    assert "\n    sources:\n" not in doc


def test_render_toulouse_keeps_the_map_example_and_documents_street_name():
    source_id = "toulouse_metropole_fr"
    doc = render_source_doc(source_id, _load_source(source_id))

    assert "Provide one of: `location` or `street_name`." in doc
    assert "**location**  \n*(mapping) (alternative)*" in doc
    assert "**street_name**  \n*(string) (alternative)*" in doc
    example = (
        doc.split("## Example\n", 1)[1].split("```yaml\n", 1)[1].split("```", 1)[0]
    )
    args = yaml.safe_load(example)["waste_collection_schedule"]["sources"][0]["args"]
    assert set(args["location"]) == {"latitude", "longitude"}
    assert "street_name" not in args


# --------------------------------------------------------------------------- #
# ICS yaml `regions:` key
#
# One ICS definition may cover several providers, listed under `regions:`. That
# key was called `extra_info:` until 2026-08, which named it after the deprecated
# Python EXTRA_INFO attribute it has nothing to do with: this key has always fed
# ics.REGIONS, the current path, while EXTRA_INFO is the legacy form adapted by
# regions.from_extra_info(). The old spelling is still read so an in-flight
# contribution keeps working, but nothing in the tree should use it.
# --------------------------------------------------------------------------- #

_ICS_YAML_DIR = pathlib.Path(__file__).resolve().parent.parent / "doc" / "ics" / "yaml"


def _ics_yaml_files():
    return sorted(_ICS_YAML_DIR.glob("*.yaml"))


@pytest.mark.parametrize("path", _ics_yaml_files(), ids=lambda p: p.stem)
def test_ics_yaml_uses_the_regions_key(path):
    """No yaml may use the old `extra_info:` spelling."""
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    assert "extra_info" not in data, (
        f"{path.name} uses the old `extra_info:` key. Rename it to `regions:`. "
        "The old name came from the deprecated Python EXTRA_INFO attribute, "
        "which is a different mechanism for legacy Python sources."
    )


def test_ics_loader_reads_both_spellings():
    """The old spelling still works, so a pending contribution is not broken."""
    from waste_collection_schedule.source import ics

    definition = {
        "title": "Example",
        "url": "https://example.com",
        "howto": {"en": "..."},
        "extra_info": [{"title": "Second Provider"}],
    }
    old = ics._regions_from_definition(definition)
    definition["regions"] = definition.pop("extra_info")
    new = ics._regions_from_definition(definition)
    expected = ["Example", "Second Provider"]  # the file's own region, then its own
    assert [r.title for r in old] == [r.title for r in new] == expected


def test_ics_regions_key_wins_when_both_are_present():
    from waste_collection_schedule.source import ics

    definition = {
        "title": "Example",
        "url": "https://example.com",
        "howto": {"en": "..."},
        "regions": [{"title": "New"}],
        "extra_info": [{"title": "Old"}],
    }
    titles = [r.title for r in ics._regions_from_definition(definition)]
    assert titles == ["Example", "New"], "the `regions:` key must win over the old one"


def test_render_source_doc_starts_with_generated_header():
    """The header is what tells contributors not to edit pipeline source docs."""
    source_cls = _load_source("koppl_at")
    doc = render_source_doc("koppl_at", source_cls)
    assert doc.startswith(GENERATED_MD_HEADER)
    assert _body(doc).startswith(f"# {source_cls.TITLE}\n")


def test_write_ics_md_file_starts_with_generated_header(tmp_path):
    import update_docu_links as generator

    data = {
        "title": "Example ICS provider",
        "url": "https://example.invalid/calendar.ics",
        "howto": {"en": "Download the ICS file from the provider website."},
        "test_cases": {"Example": {"url": "https://example.invalid/calendar.ics"}},
    }
    out = tmp_path / "example.md"
    generator.write_ics_md_file(out, data)
    text = out.read_text(encoding="utf-8")
    assert text.startswith(GENERATED_MD_HEADER)
    assert "# Example ICS provider" in text


def test_readme_country_section_is_prefixed_with_a_notice(tmp_path, monkeypatch):
    """The country list is patched in place; a notice is written inside the section.

    info.md is not given an extra comment line: its country marker sits at the
    end of a table row, and a line between rows would break the HACS/GitHub table.
    """
    import update_docu_links as generator

    readme = tmp_path / "README.md"
    readme.write_text(
        "intro\n<!--Begin of country section-->\nold\n<!--End of country section-->\nfooter\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(generator, "PROJECT_ROOT", tmp_path)
    generator.update_readme_md({"Atlantis": []})
    text = readme.read_text(encoding="utf-8")
    assert "<!--Begin of country section-->\n" + GENERATED_SECTION_NOTICE in text
    assert "intro" in text and "footer" in text
    assert text.index(GENERATED_SECTION_NOTICE) < text.index(
        "<!--End of country section-->"
    )


def test_coords_ui_translations_use_location_while_yaml_doc_keeps_lat_lon():
    import update_docu_links as generator

    source_cls = _load_source("bendigo_vic_gov_au")
    assert generator._ui_param_names(source_cls.PARAMS) == ["location"]
    labels = generator._params_labels(source_cls, "labels")
    descriptions = generator._params_labels(source_cls, "descriptions")
    assert labels["en"] == {"location": "Collection location"}
    assert labels["de"] == {"location": "Abholort"}
    assert descriptions["en"]["location"]

    doc = render_source_doc("bendigo_vic_gov_au", source_cls)
    assert "**latitude**" in doc
    assert "**longitude**" in doc


@pytest.mark.parametrize(
    "source_id", ["app_my_local_services_au", "bendigo_vic_gov_au"]
)
def test_coords_source_with_own_init_uses_location_form_key(source_id):
    """A coords() source that overrides __init__(lat, lon) still gets the
    LocationSelector form key, so its labels match and generation succeeds."""
    import update_docu_links as generator

    _, infos = generator.get_source_by_file(source_id)
    assert infos
    for info in infos:
        assert info.params == ["location"]

    countries = {"Australia": infos}
    translations, descriptions, _, _ = generator.get_custom_translations(countries)
    assert set(translations[source_id]) == {"location"}
    assert translations[source_id]["location"]["en"] == "Collection location"
    assert descriptions[source_id]["location"]["en"]
