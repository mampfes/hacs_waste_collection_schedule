"""Tests for the new source architecture.

Validates every step of the pipeline from configuration through to
collection record creation and customisation:

1. Core types: WasteType, Collection, LegacyCollection, CollectionGroup
2. Pipeline steps: retrievers, parsers, date_parsers
3. Configuration: ConfigParam declarations
4. Pipeline orchestration: BaseSource fetch → retrieve → parse → classify
5. Customisation: source_shell filter/customize/day_offset
6. Source validation: auto-discover new-style sources, run TEST_CASES
"""

import calendar  # noqa: F401 — must import stdlib calendar FIRST
import datetime
import json
import os
import re
import sys
from dataclasses import FrozenInstanceError
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import MagicMock, patch

import pytest
from freezegun import freeze_time

# Ensure source path is available.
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
from update_docu_links import BLACK_LIST, LANGUAGES  # isort:skip

# Shared generic-engine allowance: modules documenting a shared engine (ics,
# static, ...) rather than one provider — same BLACK_LIST test_source_components.py
# uses to exempt these from a required COUNTRY. A generic engine has no single
# provider TITLE/COUNTRY/URL/waste-type vocabulary to declare, by design.
_GENERIC_ENGINE_SOURCES = {g.split("/")[-1].removesuffix(".md") for g in BLACK_LIST}


# =====================================================================
# 1. Core types
# =====================================================================


class TestLanguageRegistries:
    """The config-flow allowlist and the waste-type languages move together."""

    def test_languages_match_supported_languages(self):
        from waste_collection_schedule.waste_types import SUPPORTED_LANGUAGES

        assert set(LANGUAGES) == set(SUPPORTED_LANGUAGES), (
            "update_docu_links.LANGUAGES and waste_types.SUPPORTED_LANGUAGES must "
            "list the same languages: add a language to both (with complete "
            "waste_types names and field_terms labels), or to neither."
        )


class TestWasteType:
    """WasteType is a frozen dataclass with id, icon, color, names."""

    def test_attributes(self):
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        assert GENERAL_WASTE.id == "general_waste"
        assert GENERAL_WASTE.icon == "mdi:trash-can"
        assert GENERAL_WASTE.color == "#6B6B6B"
        assert GENERAL_WASTE.names["en"] == "General Waste"
        assert "de" in GENERAL_WASTE.names

    def test_frozen(self):
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        with pytest.raises(FrozenInstanceError):
            GENERAL_WASTE.id = "something_else"

    def test_all_types_have_required_fields(self):
        from waste_collection_schedule.waste_types import ALL_TYPES

        for wt in ALL_TYPES:
            assert wt.id, "WasteType missing id"
            assert wt.icon, f"{wt.id} missing icon"
            assert wt.color, f"{wt.id} missing color"
            assert "en" in wt.names, f"{wt.id} missing English name"

    def test_all_ids_unique(self):
        from waste_collection_schedule.waste_types import ALL_TYPES

        ids = [wt.id for wt in ALL_TYPES]
        assert len(ids) == len(set(ids)), "Duplicate WasteType ids"


class TestWasteTypeResolution:
    """resolve() recognises labels across languages; unknowns are preserved."""

    def test_resolve_across_languages(self):
        from waste_collection_schedule import waste_types as wt

        cases = {
            "Restmüll": "general_waste",  # de display name
            "Restabfall": "general_waste",  # de alias
            "Ordures ménagères": "general_waste",  # fr name
            "Wertstofftonne": "recyclables",  # de alias
            "Gelber Sack": "recyclables",
            "Gelbe Tonne / Säcke": "recyclables",
            "Gelbe Tonne/Säcke": "recyclables",
            "Bioabfall": "organic",
            "Blaue Tonne": "paper",
            "Altglas": "glass",
            "Vetro": "glass",  # it name
            "Sperrmüll": "bulky_waste",
            "Problemstoff": "hazardous",
            "Weiße Ware": "electronics",
            "Grünschnitt": "garden_waste",
            "Déchets verts": "garden_waste",  # fr alias
            "Altkleider": "textiles",  # de name
            "Altkleidersammlung": "textiles",  # de alias
            "Abiti usati": "textiles",  # it name
            "Textiel": "textiles",  # nl name
        }
        for label, expected_id in cases.items():
            resolved = wt.resolve(label)
            assert resolved is not None, f"{label!r} should resolve"
            assert resolved.id == expected_id, f"{label!r} -> {resolved.id}"

    def test_textiles_never_claims_the_italian_false_friend(self):
        """``tessili sanitari`` is residual waste, not a textile round (#7097).

        It reads like "textiles" and means nappies and hygiene absorbents, so
        the type is named ``Abiti usati`` rather than ``Tessili`` precisely to
        stop someone aliasing it in later. ``apricaspa_it:54`` already maps it
        to the legacy textile icon with ``pannolini`` (nappies) on the next
        line, which is the mistake this guards against repeating in the shared
        vocabulary, where it would reach every Italian provider at once.
        """
        from waste_collection_schedule import waste_types as wt

        assert wt.TEXTILES.names["it"] == "Abiti usati"
        for label in ("tessili", "tessili sanitari", "pannolini"):
            resolved = wt.resolve(label)
            assert resolved is not wt.TEXTILES, (
                f"{label!r} must not resolve to TEXTILES: it is hygiene "
                f"absorbent waste, which is residual"
            )

    def test_textiles_does_not_swallow_a_combined_round(self):
        """A round bundling textiles with WEEE or batteries is not TEXTILES.

        Those labels name two streams on one day and belong to the combined-
        round work in #7030, not to this type's aliases. Resolving them here
        would silently drop the other half.
        """
        from waste_collection_schedule import waste_types as wt

        for label in (
            "Textiles and Small WEEE",
            "BATTERIES-SMALL ELECTRICALS-TEXTILES",
            "Electricals and textiles",
            "Textiles/Batteries/Electricals",
        ):
            assert wt.resolve(label) is not wt.TEXTILES, (
                f"{label!r} is a combined round (#7030), not a textile round"
            )

    def test_resolve_is_case_and_whitespace_insensitive(self):
        from waste_collection_schedule import waste_types as wt

        assert wt.resolve("  RESTMÜLL  ") is wt.GENERAL_WASTE

    def test_resolve_christmas_tree_pickup(self):
        """``Abfuhr Weihnachtsbäume`` is garden waste, like ``Abfuhr Laubsäcke`` (#8356)."""
        from waste_collection_schedule import waste_types as wt

        assert wt.resolve("Abfuhr Weihnachtsbäume") is wt.GARDEN_WASTE
        # regioentsorgung_de hyphenates it and leaves a trailing space (#8745).
        assert wt.resolve("Weihnachtsbaum-Sammlung ") is wt.GARDEN_WASTE

    def test_resolve_papiertonne_1100_is_paper_8388(self):
        from waste_collection_schedule import waste_types as wt

        # abfallnavi_de (nuernberg) sends the 1,100 l paper container as its
        # own label next to the plain "Papiertonne".
        assert wt.resolve("Papiertonne 1100") is wt.PAPER

    def test_resolve_christbaumsammlung_is_garden_waste(self):
        from waste_collection_schedule import waste_types as wt

        # kriftel_de's 2027 calendars label the Christmas-tree round this way.
        assert wt.resolve("Christbaumsammlung") is wt.GARDEN_WASTE

    def test_resolve_bioabfall_saison_is_organic(self):
        from waste_collection_schedule import waste_types as wt

        assert wt.resolve("Bioabfall-Saison") is wt.ORGANIC

    def test_resolve_app_abfallplus_labels(self):
        from waste_collection_schedule import waste_types as wt

        # Labels app_abfallplus_de receives next to the plain "Restmüll".
        assert wt.resolve("Bioabfälle") is wt.ORGANIC
        assert wt.resolve("Papier & Pappe") is wt.PAPER
        assert wt.resolve("Kunststoffe & Metalle") is wt.RECYCLABLES
        assert wt.resolve("Sondermülltag") is wt.HAZARDOUS

    def test_resolve_unknown_returns_none(self):
        from waste_collection_schedule import waste_types as wt

        assert wt.resolve("Frobnitz-Tonne") is None

    def test_preserved_keeps_label_in_every_locale(self):
        from waste_collection_schedule import waste_types as wt

        p = wt.preserved("Frobnitz-Tonne")
        # The id preserves the original case (#7024); only incidental
        # whitespace is normalised.
        assert p.id == "preserved:Frobnitz-Tonne"
        assert p.names["en"] == p.names["de"] == "Frobnitz-Tonne"
        assert p.icon == wt.OTHER.icon  # borrows OTHER's icon/colour

    def test_preserved_label_is_deterministic_7024(self):
        from waste_collection_schedule import waste_types as wt

        # Variants differing only in incidental whitespace collapse to one
        # type, shown verbatim with a deterministic label (id and name derive
        # from the same normalised text) — previously the id merged them but
        # the surviving display label was arbitrary.
        a = wt.preserved("Frobnitz  Tonne")
        b = wt.preserved(" Frobnitz Tonne ")
        assert a.id == b.id == "preserved:Frobnitz Tonne"
        assert a.names["en"] == b.names["en"] == "Frobnitz Tonne"

        # Case-distinct labels stay distinct and each shown as-is.
        lower = wt.preserved("frobnitz tonne")
        assert lower.id != a.id
        assert lower.names["en"] == "frobnitz tonne"

    def test_other_is_not_resolvable(self):
        # OTHER is an explicit sink, not part of the recognised vocabulary.
        from waste_collection_schedule import waste_types as wt

        assert wt.resolve("Other") is not wt.OTHER

    def test_source_mapped_types_are_not_resolvable(self):
        """METAL, PLASTIC and CARTONS are reached only via type_value_map (#7604).

        "Plastic" is the whole recycling round for some providers and a
        plastic-only round for others, so resolve() cannot decide from the
        label alone. Adding these types must not change what existing
        sources resolve: "Plastic" still resolves to RECYCLABLES.
        """
        from waste_collection_schedule import waste_types as wt

        for waste_type in (wt.METAL, wt.PLASTIC, wt.CARTONS, wt.OTHER):
            assert waste_type.auto_resolve is False
            assert waste_type.aliases == {}, (
                f"{waste_type.id} is source-mapped; aliases would never be used"
            )
            for name in waste_type.names.values():
                assert wt.resolve(name) is not waste_type, (
                    f"{name!r} must not auto-resolve to {waste_type.id}"
                )
        assert wt.resolve("Plastic") is wt.RECYCLABLES

    def test_every_type_is_named_in_every_supported_language(self):
        from waste_collection_schedule import waste_types as wt

        for waste_type in wt.ALL_TYPES:
            missing = set(wt.SUPPORTED_LANGUAGES) - set(waste_type.names)
            assert not missing, f"{waste_type.id} has no name for {sorted(missing)}"

    def test_vocabulary_has_no_ambiguous_labels(self, caplog):
        """No two auto-resolved types claim the same normalised label.

        _build_index() keeps the first definition and logs a warning on a
        collision, which would surface on every Home Assistant start.
        """
        import logging

        from waste_collection_schedule import waste_types as wt

        with caplog.at_level(logging.WARNING, logger=wt.__name__):
            wt._build_index()
        assert not [r for r in caplog.records if "Ambiguous" in r.getMessage()], (
            caplog.text
        )


class TestCollection:
    """Collection(date, waste_type) — new-style primary interface."""

    def test_new_style_creation(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import RECYCLABLES

        c = Collection(date=datetime.date(2026, 4, 10), waste_type=RECYCLABLES)
        assert c.date == datetime.date(2026, 4, 10)
        assert c.waste_type is RECYCLABLES
        assert c.type == "Recycling"
        assert c.icon == "mdi:recycle"
        assert c.picture is None

    def test_type_derives_from_waste_type(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import ORGANIC

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=ORGANIC)
        assert c.type == ORGANIC.names["en"]
        assert c.icon == ORGANIC.icon

    def test_set_type_overrides(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        c.set_type("Custom Name")
        assert c.type == "Custom Name"
        # icon unchanged
        assert c.icon == GENERAL_WASTE.icon

    def test_set_icon_overrides(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        c.set_icon("mdi:custom")
        assert c.icon == "mdi:custom"
        # type unchanged
        assert c.type == "General Waste"

    def test_set_picture(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        assert c.picture is None
        c.set_picture("https://example.com/pic.png")
        assert c.picture == "https://example.com/pic.png"

    def test_set_date(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        c.set_date(datetime.date(2026, 6, 15))
        assert c.date == datetime.date(2026, 6, 15)

    def test_as_dict(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import PAPER

        c = Collection(date=datetime.date(2026, 3, 20), waste_type=PAPER)
        d = c.as_dict()
        assert d["date"] == "2026-03-20"
        assert d["type"] == "Paper & Cardboard"
        assert d["icon"] == "mdi:package-variant"
        assert d["picture"] is None

    def test_equality_and_hash(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GLASS

        a = Collection(date=datetime.date(2026, 1, 1), waste_type=GLASS)
        b = Collection(date=datetime.date(2026, 1, 1), waste_type=GLASS)
        assert a == b
        assert hash(a) == hash(b)

    def test_inequality(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GLASS, PAPER

        a = Collection(date=datetime.date(2026, 1, 1), waste_type=GLASS)
        b = Collection(date=datetime.date(2026, 1, 1), waste_type=PAPER)
        assert a != b

    def test_days_to(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        tomorrow = datetime.date.today() + datetime.timedelta(days=1)
        c = Collection(date=tomorrow, waste_type=GENERAL_WASTE)
        assert c.daysTo == 1

    def test_location_and_description(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        assert c.location is None
        assert c.description is None
        c.set_location("Zone A")
        c.set_description("Fortnightly")
        assert c.location == "Zone A"
        assert c.description == "Fortnightly"

    def test_location_in_as_dict(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        assert "location" not in c.as_dict()
        c.set_location("Block 3")
        assert c.as_dict()["location"] == "Block 3"

    def test_set_location_strips_whitespace(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        c.set_location("  Zone B  ")
        assert c.location == "Zone B"

    def test_set_location_none_clears(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        c.set_location("Zone A")
        c.set_location(None)
        assert c.location is None

    def test_dict_read_protocol_matches_as_dict(self):
        # The pre-refactor Collection was a dict subclass; templates could
        # iterate/unpack it. Restore that read surface over as_dict().
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 15), waste_type=GENERAL_WASTE)
        c.set_location("Zone A")
        expected = c.as_dict()

        assert dict(c) == expected
        assert {**c} == expected
        assert set(c.keys()) == set(expected)
        assert set(c) == set(expected)
        assert len(c) == len(expected)
        assert dict(c.items()) == expected
        assert list(c.values()) == list(expected.values())
        assert "date" in c and "location" in c

    def test_collection_group_dict_read_protocol(self):
        from waste_collection_schedule.collection import Collection, CollectionGroup
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        c1 = Collection(date=datetime.date(2026, 1, 15), waste_type=GENERAL_WASTE)
        c2 = Collection(date=datetime.date(2026, 1, 15), waste_type=RECYCLABLES)
        g = CollectionGroup.create([c1, c2])
        expected = g.as_dict()

        assert dict(g) == expected
        assert {**g} == expected
        assert len(g) == len(expected)
        assert "types" in g


class TestLegacyCollection:
    """LegacyCollection — adapter for old-style sources using t= and icon=."""

    def test_creation(self):
        from waste_collection_schedule.collection import LegacyCollection

        c = LegacyCollection(
            date=datetime.date(2026, 4, 10), t="Refuse", icon="mdi:trash-can"
        )
        assert c.type == "Refuse"
        assert c.icon == "mdi:trash-can"
        assert c.date == datetime.date(2026, 4, 10)

    def test_is_subclass_of_collection(self):
        from waste_collection_schedule.collection import Collection, LegacyCollection

        c = LegacyCollection(date=datetime.date(2026, 1, 1), t="Test")
        assert isinstance(c, Collection)

    def test_default_icon_from_other(self):
        from waste_collection_schedule.collection import LegacyCollection
        from waste_collection_schedule.waste_types import OTHER

        c = LegacyCollection(date=datetime.date(2026, 1, 1), t="Mystery Bin")
        assert c.icon == OTHER.icon

    def test_with_picture(self):
        from waste_collection_schedule.collection import LegacyCollection

        c = LegacyCollection(
            date=datetime.date(2026, 1, 1),
            t="Test",
            picture="https://example.com/bin.jpg",
        )
        assert c.picture == "https://example.com/bin.jpg"

    def test_ad_hoc_waste_type(self):
        from waste_collection_schedule.collection import LegacyCollection

        c = LegacyCollection(date=datetime.date(2026, 1, 1), t="Refuse")
        assert c.waste_type.id == "legacy_Refuse"
        assert c.waste_type.names["en"] == "Refuse"

    def test_location_and_description(self):
        from waste_collection_schedule.collection import LegacyCollection

        c = LegacyCollection(
            date=datetime.date(2026, 1, 1),
            t="Refuse",
            location="Bin bay 2",
            description="Every other week",
        )
        assert c.location == "Bin bay 2"
        assert c.description == "Every other week"
        assert c.as_dict()["location"] == "Bin bay 2"


class TestCollectionFactory:
    """The factory exported as Collection from __init__.py."""

    def test_new_style_dispatch(self):
        from waste_collection_schedule import Collection
        from waste_collection_schedule.collection import Collection as RealCollection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        assert isinstance(c, RealCollection)
        assert c.type == "General Waste"

    def test_legacy_dispatch(self):
        from waste_collection_schedule import Collection
        from waste_collection_schedule.collection import Collection as RealCollection
        from waste_collection_schedule.collection import (
            LegacyCollection,
        )

        c = Collection(date=datetime.date(2026, 1, 1), t="Refuse", icon="mdi:trash-can")
        assert isinstance(c, LegacyCollection)
        assert isinstance(c, RealCollection)

    def test_error_without_type_or_waste_type(self):
        from waste_collection_schedule import Collection

        with pytest.raises(ValueError, match="waste_type or t"):
            Collection(date=datetime.date(2026, 1, 1))

    def test_isinstance_check(self):
        from waste_collection_schedule import Collection
        from waste_collection_schedule.collection import Collection as RealCollection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        # The factory's __instancecheck__ should work
        assert isinstance(c, RealCollection)


class TestCollectionGroup:
    """CollectionGroup — groups collections on the same date."""

    def test_single_collection(self):
        from waste_collection_schedule.collection import Collection, CollectionGroup
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        g = CollectionGroup.create([c])
        assert g.date == datetime.date(2026, 1, 1)
        assert g.types == ["General Waste"]
        assert g.icon == "mdi:trash-can"

    def test_multiple_collections(self):
        from waste_collection_schedule.collection import Collection, CollectionGroup
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        collections = [
            Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE),
            Collection(date=datetime.date(2026, 1, 1), waste_type=RECYCLABLES),
        ]
        g = CollectionGroup.create(collections)
        assert g.types == ["General Waste", "Recycling"]
        assert g.icon == "mdi:numeric-2-box-multiple"
        assert g.picture is None

    def test_mixed_new_and_legacy(self):
        from waste_collection_schedule.collection import (
            Collection,
            CollectionGroup,
            LegacyCollection,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        collections = [
            Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE),
            LegacyCollection(date=datetime.date(2026, 1, 1), t="Bulky Waste"),
        ]
        g = CollectionGroup.create(collections)
        assert len(g.types) == 2
        assert "General Waste" in g.types
        assert "Bulky Waste" in g.types

    def test_location_aggregation(self):
        from waste_collection_schedule.collection import Collection, CollectionGroup
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        c1 = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        c1.set_location("Zone A")
        c2 = Collection(date=datetime.date(2026, 1, 1), waste_type=RECYCLABLES)
        c2.set_location("Zone B")
        g = CollectionGroup.create([c1, c2])
        assert g.locations == ["Zone A", "Zone B"]
        assert g.location == "Zone A, Zone B"
        assert g.as_dict()["location"] == "Zone A, Zone B"

    def test_location_deduplication(self):
        from waste_collection_schedule.collection import Collection, CollectionGroup
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        c1 = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        c1.set_location("Zone A")
        c2 = Collection(date=datetime.date(2026, 1, 1), waste_type=RECYCLABLES)
        c2.set_location("Zone A")
        g = CollectionGroup.create([c1, c2])
        assert g.locations == ["Zone A"]

    def test_no_location_omitted_from_as_dict(self):
        from waste_collection_schedule.collection import Collection, CollectionGroup
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        g = CollectionGroup.create([c])
        assert "location" not in g.as_dict()
        assert g.locations is None


# =====================================================================
# 2. Pipeline steps
# =====================================================================


class TestDateParsers:
    """date_parsers.auto and date_parsers.for_format."""

    def test_iso_week_ignores_month_name(self):
        from waste_collection_schedule.date_parsers import iso_week

        assert iso_week()("v41 2027") == datetime.date(2027, 10, 11)
        assert iso_week()("v41 Okt 2027") == datetime.date(2027, 10, 11)

    def test_auto_iso(self):
        from waste_collection_schedule.date_parsers import auto

        assert auto(None, "2026-04-10") == datetime.date(2026, 4, 10)

    def test_auto_verbose(self):
        from waste_collection_schedule.date_parsers import auto

        assert auto(None, "10 April 2026") == datetime.date(2026, 4, 10)

    def test_auto_strips_whitespace(self):
        from waste_collection_schedule.date_parsers import auto

        assert auto(None, "  2026-04-10  ") == datetime.date(2026, 4, 10)

    def test_for_format(self):
        from waste_collection_schedule.date_parsers import for_format

        parser = for_format("%d/%m/%Y")
        assert parser(None, "10/04/2026") == datetime.date(2026, 4, 10)

    def test_for_format_strips(self):
        from waste_collection_schedule.date_parsers import for_format

        parser = for_format("%Y-%m-%d")
        assert parser(None, "  2026-04-10  ") == datetime.date(2026, 4, 10)

    def test_for_format_wrong_format_raises(self):
        from waste_collection_schedule.date_parsers import for_format

        parser = for_format("%d/%m/%Y")
        with pytest.raises(ValueError):
            parser(None, "2026-04-10")  # ISO format, not dd/mm/yyyy

    def test_next_weekday_bare_name_rolls_to_next_occurrence(self):
        from waste_collection_schedule.date_parsers import next_weekday

        # 2026-06-15 is a Monday; "Friday" should resolve to that same week.
        parser = next_weekday(on_or_after=datetime.date(2026, 6, 15))
        assert parser("Friday") == datetime.date(2026, 6, 19)

    def test_next_weekday_bare_name_on_the_day_itself(self):
        from waste_collection_schedule.date_parsers import next_weekday

        parser = next_weekday(on_or_after=datetime.date(2026, 6, 15))  # a Monday
        assert parser("Monday") == datetime.date(2026, 6, 15)

    def test_next_weekday_unrecognised_name_raises(self):
        from waste_collection_schedule.date_parsers import next_weekday

        parser = next_weekday(on_or_after=datetime.date(2026, 6, 15))
        with pytest.raises(ValueError):
            parser("Notaday")

    def test_next_weekday_day_month_same_year(self):
        from waste_collection_schedule.date_parsers import next_weekday

        parser = next_weekday("%A %d %B", on_or_after=datetime.date(2026, 7, 1))
        assert parser("Friday 10 July") == datetime.date(2026, 7, 10)

    def test_next_weekday_day_month_rolls_to_next_year(self):
        from waste_collection_schedule.date_parsers import next_weekday

        # "10 January" on/after 1 July should resolve to next year, not a past date.
        parser = next_weekday("%d %B", on_or_after=datetime.date(2026, 7, 1))
        assert parser("10 January") == datetime.date(2027, 1, 10)

    @pytest.mark.parametrize(
        "on_or_after",
        [
            datetime.date(2028, 2, 20),
            datetime.date(2028, 2, 29),
            datetime.date(2027, 12, 1),  # rolls into the leap year
            datetime.date(2028, 3, 1),  # just past, and 2029 has no 29 February
        ],
    )
    def test_next_weekday_day_month_leap_day(self, on_or_after):
        from waste_collection_schedule.date_parsers import next_weekday

        parser = next_weekday("%A %d %B", on_or_after=on_or_after)
        assert parser("Tuesday 29 February") == datetime.date(2028, 2, 29)

    @pytest.mark.parametrize(
        ("on_or_after", "text", "expected"),
        [
            # Common year
            ((2026, 2, 28), "28 February", (2026, 2, 28)),
            ((2026, 3, 1), "28 February", (2027, 2, 28)),
            ((2026, 2, 28), "1 March", (2026, 3, 1)),
            ((2026, 12, 31), "31 December", (2026, 12, 31)),
            ((2026, 12, 31), "1 January", (2027, 1, 1)),
            # Leap year
            ((2028, 2, 29), "28 February", (2029, 2, 28)),
            ((2028, 2, 29), "1 March", (2028, 3, 1)),
            ((2028, 1, 1), "31 December", (2028, 12, 31)),
            ((2028, 1, 1), "1 January", (2028, 1, 1)),
        ],
    )
    def test_next_weekday_day_month_boundaries(self, on_or_after, text, expected):
        from waste_collection_schedule.date_parsers import next_weekday

        parser = next_weekday("%d %B", on_or_after=datetime.date(*on_or_after))
        assert parser(text) == datetime.date(*expected)

    @pytest.mark.parametrize("text", ["29 February", "2026-07-10"])
    def test_next_weekday_day_month_unparsable_raises(self, text):
        from waste_collection_schedule.date_parsers import next_weekday

        # Neither 2026 nor 2027 is a leap year.
        parser = next_weekday("%d %B", on_or_after=datetime.date(2026, 7, 1))
        with pytest.raises(ValueError, match="does not match"):
            parser(text)

    def test_next_weekday_rejects_fmt_with_year(self):
        from waste_collection_schedule.date_parsers import next_weekday

        with pytest.raises(ValueError):
            next_weekday("%Y-%m-%d")


class TestParsers:
    """JsonParser, TextParser, HtmlParser, IcsParser, IcsEventsParser."""

    def _mock_response(self, text, json_data=None):
        resp = MagicMock()
        resp.text = text
        resp.json.return_value = json_data
        return resp

    def test_json_parser_top_level(self):
        from waste_collection_schedule.parsers import JsonParser

        data = [{"date": "2026-01-01", "type": "bin"}]
        resp = self._mock_response("", json_data=data)
        assert JsonParser()(resp) == data

    def test_json_parser_nested_key(self):
        from waste_collection_schedule.parsers import JsonParser

        data = {"collections": [{"date": "2026-01-01", "type": "bin"}]}
        resp = self._mock_response("", json_data=data)
        assert JsonParser("collections")(resp) == data["collections"]

    def test_json_parser_deep_key_path(self):
        from waste_collection_schedule.parsers import JsonParser

        data = {"data": {"items": [{"date": "2026-01-01"}]}}
        resp = self._mock_response("", json_data=data)
        assert JsonParser("data", "items")(resp) == data["data"]["items"]

    def test_json_parser_checks_status_before_decoding(self):
        from waste_collection_schedule.parsers import JsonParser

        resp = self._mock_response("", json_data={"data": []})
        resp.raise_for_status.side_effect = RuntimeError("HTTP 503")
        with pytest.raises(RuntimeError, match="HTTP 503"):
            JsonParser("data", raise_for_status=True)(resp)
        resp.json.assert_not_called()

    def test_json_parser_rejects_application_error_before_drilling(self):
        from waste_collection_schedule.parsers import JsonParser

        resp = self._mock_response(
            "", json_data={"message": "Invalid UPRN", "data": []}
        )
        with pytest.raises(ValueError, match="Invalid UPRN"):
            JsonParser("data", expected_values={"message": "OK"})(resp)

    def test_text_parser(self):
        from waste_collection_schedule.parsers import TextParser

        resp = self._mock_response("hello world")
        assert TextParser()(resp) == "hello world"

    def test_html_parser_with_selector(self):
        from waste_collection_schedule.parsers import HtmlParser

        resp = self._mock_response(
            "<table><tr><th>H</th></tr><tr><td>2024-01-15</td></tr></table>"
        )
        parser = HtmlParser("tr", skip=1)
        rows = parser(resp)
        assert len(rows) == 1
        assert rows[0].select_one("td").text == "2024-01-15"

    def test_html_parser_skip(self):
        from waste_collection_schedule.parsers import HtmlParser

        resp = self._mock_response("<ul><li>a</li><li>b</li><li>c</li></ul>")
        parser = HtmlParser("li", skip=1)
        items = parser(resp)
        assert len(items) == 2
        assert items[0].text == "b"

    def test_ics_parser_returns_date_summary_tuples(self):
        from waste_collection_schedule.parsers import IcsParser

        resp = MagicMock()
        resp.text = "BEGIN:VCALENDAR\nEND:VCALENDAR"
        expected = [(datetime.date(2026, 1, 15), "General Waste")]

        with patch(
            "waste_collection_schedule.service.ICS.ICS.convert", return_value=expected
        ):
            result = IcsParser()(resp)
            assert result == expected

    def test_ics_events_parser_returns_full_events(self):
        from waste_collection_schedule.parsers import IcsEventsParser
        from waste_collection_schedule.service.ICS import IcsEvent

        resp = MagicMock()
        resp.text = "BEGIN:VCALENDAR\nEND:VCALENDAR"
        expected = [
            IcsEvent(
                datetime.date(2026, 1, 15),
                "General Waste",
                location="Route 1",
                description="weekly",
            )
        ]

        with patch(
            "waste_collection_schedule.service.ICS.ICS.convert_events",
            return_value=expected,
        ):
            result = IcsEventsParser()(resp)
            assert result == expected
            assert result[0].location == "Route 1"

    def test_ics_parser_default_forwards_ics_defaults(self):
        """With no args, IcsParser must construct ICS() with its own defaults
        (offset/regex/split_at=None, title_template="{{date.summary}}"), so
        existing callers passing only min_events see no behaviour change."""
        from waste_collection_schedule.parsers import IcsParser

        resp = MagicMock()
        resp.text = "BEGIN:VCALENDAR\nEND:VCALENDAR"

        with patch("waste_collection_schedule.service.ICS.ICS") as mock_ics_cls:
            mock_ics_cls.return_value.convert.return_value = []
            IcsParser()(resp)
            mock_ics_cls.assert_called_once_with(
                offset=None,
                regex=None,
                split_at=None,
                title_template="{{date.summary}}",
            )

    def test_ics_parser_forwards_offset_regex_split_at_title_template(self):
        """IcsParser forwards offset/regex/split_at/title_template to ICS()."""
        from waste_collection_schedule.parsers import IcsParser

        resp = MagicMock()
        resp.text = "BEGIN:VCALENDAR\nEND:VCALENDAR"

        with patch("waste_collection_schedule.service.ICS.ICS") as mock_ics_cls:
            mock_ics_cls.return_value.convert.return_value = [
                (datetime.date(2026, 1, 1), "General Waste")
            ]
            parser = IcsParser(
                min_events=1,
                offset=-1,
                regex=r"^Prefix: (.*)",
                split_at=r" & ",
                title_template="{{date.summary}}x",
            )
            parser(resp)
            mock_ics_cls.assert_called_once_with(
                offset=-1,
                regex=r"^Prefix: (.*)",
                split_at=r" & ",
                title_template="{{date.summary}}x",
            )

    def test_ics_events_parser_forwards_options(self):
        """IcsEventsParser forwards the same options to ICS()."""
        from waste_collection_schedule.parsers import IcsEventsParser

        resp = MagicMock()
        resp.text = "BEGIN:VCALENDAR\nEND:VCALENDAR"

        with patch("waste_collection_schedule.service.ICS.ICS") as mock_ics_cls:
            mock_ics_cls.return_value.convert_events.return_value = []
            parser = IcsEventsParser(offset=1, regex=r"(.*)", split_at="/")
            parser(resp)
            mock_ics_cls.assert_called_once_with(
                offset=1, regex=r"(.*)", split_at="/", title_template="{{date.summary}}"
            )


def test_eval_json_keeps_commas_inside_strings() -> None:
    from waste_collection_schedule.parsers import eval_json

    response = SimpleNamespace(
        text=('eval({"note": "a, ]b", "other": "c, }d", "quote": "e\\", ]f",})')
    )
    assert eval_json(response) == {
        "note": "a, ]b",
        "other": "c, }d",
        "quote": 'e", ]f',
    }


def test_eval_json_drops_trailing_commas_outside_strings() -> None:
    from waste_collection_schedule.parsers import eval_json

    response = SimpleNamespace(
        text='eval({"dane": [{"data_m": "01",},], "note": "x", })'
    )
    assert eval_json(response) == {"dane": [{"data_m": "01"}], "note": "x"}


class TestByBodyPrefix:
    """Picking the parser from the document the provider actually returned.

    Stands in for the former ``data_umweltprofis_at`` (#7095), which served a
    deprecated iCalendar export and its XML replacement from one source, and
    where the body was what said which.
    """

    def _mock_response(self, text):
        resp = MagicMock()
        resp.text = text
        return resp

    def test_a_matching_prefix_selects_its_parser(self):
        from waste_collection_schedule.parsers import ByBodyPrefix

        parser = ByBodyPrefix(
            {"BEGIN:VCALENDAR": lambda r, s=None: ["ics"]},
            default=lambda r, s=None: ["xml"],
        )
        assert parser(self._mock_response("BEGIN:VCALENDAR\r\nEND:VCALENDAR")) == [
            "ics"
        ]

    def test_an_unmatched_body_falls_through_to_the_default(self):
        from waste_collection_schedule.parsers import ByBodyPrefix

        parser = ByBodyPrefix(
            {"BEGIN:VCALENDAR": lambda r, s=None: ["ics"]},
            default=lambda r, s=None: ["xml"],
        )
        body = '<?xml version="1.0"?><Appointments/>'
        assert parser(self._mock_response(body)) == ["xml"]

    def test_leading_whitespace_does_not_hide_the_prefix(self):
        from waste_collection_schedule.parsers import ByBodyPrefix

        parser = ByBodyPrefix(
            {"BEGIN:VCALENDAR": lambda r, s=None: ["ics"]},
            default=lambda r, s=None: ["xml"],
        )
        assert parser(self._mock_response("\r\n  BEGIN:VCALENDAR\r\n")) == ["ics"]

    def test_the_first_matching_prefix_wins(self):
        from waste_collection_schedule.parsers import ByBodyPrefix

        parser = ByBodyPrefix(
            {"BE": lambda r, s=None: ["first"], "BEGIN": lambda r, s=None: ["second"]},
            default=lambda r, s=None: ["xml"],
        )
        assert parser(self._mock_response("BEGIN:VCALENDAR")) == ["first"]

    def test_the_source_is_handed_to_the_chosen_parser(self):
        from waste_collection_schedule.parsers import ByBodyPrefix

        seen = {}

        def inner(response, source=None):
            seen["source"] = source
            return []

        source = MagicMock()
        ByBodyPrefix({"X": inner}, default=inner)(self._mock_response("X"), source)
        assert seen["source"] is source


class TestXmlDateListParser:
    """The flat XML appointment export, walked into (date, label) pairs.

    Also stands in for the former ``data_umweltprofis_at``'s XML branch.
    """

    _FEED = (
        '<?xml version="1.0" encoding="utf-8"?>'
        "<Appointments>"
        "<AppointmentEntry>"
        "<Datum>2026-02-10T00:00:00</Datum><WasteType>Restmüll</WasteType>"
        "</AppointmentEntry>"
        "<AppointmentEntry>"
        "<Datum>2026-02-17</Datum><WasteType>Biotonne</WasteType>"
        "</AppointmentEntry>"
        "</Appointments>"
    )

    def _mock_response(self, text):
        resp = MagicMock()
        resp.text = text
        return resp

    def test_entries_become_date_label_tuples(self):
        from waste_collection_schedule.parsers import XmlDateListParser

        parser = XmlDateListParser("AppointmentEntry", "Datum", "WasteType")
        assert parser(self._mock_response(self._FEED)) == [
            (datetime.date(2026, 2, 10), "Restmüll"),
            (datetime.date(2026, 2, 17), "Biotonne"),
        ]

    def test_a_feed_with_no_entries_yields_nothing(self):
        from waste_collection_schedule.parsers import XmlDateListParser

        parser = XmlDateListParser("AppointmentEntry", "Datum", "WasteType")
        assert parser(self._mock_response("<Appointments/>")) == []

    def test_a_missing_child_element_raises_rather_than_skipping(self):
        from waste_collection_schedule.parsers import XmlDateListParser

        body = (
            "<Appointments><AppointmentEntry><Datum>2026-02-10</Datum>"
            "</AppointmentEntry></Appointments>"
        )
        parser = XmlDateListParser("AppointmentEntry", "Datum", "WasteType")
        with pytest.raises(IndexError):
            parser(self._mock_response(body))


class TestJsVarParser:
    """JSON literals assigned to JavaScript variables in an inline script."""

    _PAGE = (
        "<html><script>"
        'var tblMuellarten = [{"MuellId":"1","Art":"Restabfall"}];'
        'let tblTermine = [{"Datum":"2026-10-12","Text":"until ]; later"}];\n'
        'const config = {"year": 2026};'
        'var tblMuellarten = [{"MuellId":"9","Art":"later copy"}];'
        "</script></html>"
    )

    def _mock_response(self, text):
        resp = MagicMock()
        resp.text = text
        return resp

    def test_one_name_returns_its_value(self):
        from waste_collection_schedule.parsers import JsVarParser

        assert JsVarParser("config")(self._mock_response(self._PAGE)) == {"year": 2026}

    def test_several_names_return_a_dict_and_the_first_assignment_wins(self):
        from waste_collection_schedule.parsers import JsVarParser

        tables = JsVarParser("tblMuellarten", "tblTermine")(
            self._mock_response(self._PAGE)
        )
        assert tables == {
            "tblMuellarten": [{"MuellId": "1", "Art": "Restabfall"}],
            # Decoded, not cut at the "];" inside the string.
            "tblTermine": [{"Datum": "2026-10-12", "Text": "until ]; later"}],
        }

    def test_a_name_is_not_matched_as_a_suffix_of_another(self):
        from waste_collection_schedule.parsers import JsVarParser
        from waste_collection_schedule.response_shape import ResponseShapeError

        with pytest.raises(ResponseShapeError, match="'Termine' not found"):
            JsVarParser("Termine")(self._mock_response(self._PAGE))

    def test_a_missing_variable_raises_response_shape_error(self):
        from waste_collection_schedule.parsers import JsVarParser
        from waste_collection_schedule.response_shape import ResponseShapeError

        with pytest.raises(ResponseShapeError, match="'tblStrassen' not found"):
            JsVarParser("tblStrassen")(self._mock_response(self._PAGE))

    def test_a_non_json_literal_raises_response_shape_error(self):
        from waste_collection_schedule.parsers import JsVarParser
        from waste_collection_schedule.response_shape import ResponseShapeError

        page = "<script>var rows = [{'a': 1},];</script>"
        with pytest.raises(ResponseShapeError, match="not a JSON literal"):
            JsVarParser("rows")(self._mock_response(page))

    def test_needs_a_name(self):
        from waste_collection_schedule.parsers import JsVarParser

        with pytest.raises(ValueError):
            JsVarParser()

    def test_json_parse_reads_a_json_string_property(self):
        from waste_collection_schedule.parsers import JsVarParser
        from waste_collection_schedule.response_shape import ResponseShapeError

        page = '<script>calendar({ events: JSON.parse(`[{"start": "2026-01-02"}]`) })</script>'
        parser = JsVarParser("events", json_parse=True)
        assert parser(self._mock_response(page)) == [{"start": "2026-01-02"}]
        with pytest.raises(ResponseShapeError, match="'other' not found"):
            JsVarParser("other", json_parse=True)(self._mock_response(page))


class TestBartecPublicDashboard:
    """The Bartec Municipal Public Dashboard components."""

    PREMISES = (
        '"dataSource": ejs.data.DataUtil.parse.isJson('
        '[{"UPRN": 10010724045.0, "Premises": "1 Ash Grove"}])'
    )

    @staticmethod
    def _page(*blocks: str):
        response = MagicMock()
        response.text = "<script>" + ",".join(blocks) + "</script>"
        return response

    @staticmethod
    def _source(**params):
        source = MagicMock()
        source.params = params
        return source

    def test_reads_each_appointment_once(self):
        from waste_collection_schedule.service.BartecPublicDashboard import (
            BartecDashboardParser,
        )

        appointments = (
            '"dataSource": ejs.data.DataUtil.parse.isJson(['
            '{"Subject": "Rubbish", "StartTime": "2026-07-02T00:00:00"},'
            '{"Subject": "Rubbish", "StartTime": "2026-07-02T00:00:00"},'
            '{"Subject": "Recycling", "StartTime": "2026-07-09T00:00:00"}])'
        )
        records = BartecDashboardParser()(
            self._page(self.PREMISES, appointments),
            self._source(postcode="SK23 6BQ", uprn="10010724045"),
        )
        assert records == [
            {"date": "2026-07-02", "type": "Rubbish"},
            {"date": "2026-07-09", "type": "Recycling"},
        ]

    def test_unknown_uprn_suggests_the_postcodes_premises(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.service.BartecPublicDashboard import (
            BartecDashboardParser,
        )

        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
            BartecDashboardParser()(
                self._page(
                    self.PREMISES, '"dataSource": ejs.data.DataUtil.parse.isJson([])'
                ),
                self._source(postcode="SK23 6BQ", uprn="999"),
            )
        assert raised.value.argument == "uprn"
        assert "1 Ash Grove (UPRN 10010724045)" in str(raised.value)

    def test_unknown_postcode_blames_the_postcode(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound
        from waste_collection_schedule.service.BartecPublicDashboard import (
            BartecDashboardParser,
        )

        with pytest.raises(SourceArgumentNotFound) as raised:
            BartecDashboardParser()(
                self._page('"dataSource": ejs.data.DataUtil.parse.isJson([])'),
                self._source(postcode="ZZ9 9ZZ", uprn="1"),
            )
        assert raised.value.argument == "postcode"

    def test_known_uprn_without_appointments_is_just_empty(self):
        from waste_collection_schedule.service.BartecPublicDashboard import (
            BartecDashboardParser,
        )

        assert (
            BartecDashboardParser()(
                self._page(self.PREMISES),
                self._source(postcode="SK23 6BQ", uprn=10010724045),
            )
            == []
        )


class TestJaduXfpRetriever:
    FORM = "https://example.gov.uk/xfp/form/1"

    def test_uprn_none_needs_an_address_field(self):
        from waste_collection_schedule.service.JaduXfp import XfpFormRetriever

        with pytest.raises(ValueError, match="identifying the property"):
            XfpFormRetriever(self.FORM, page="1", question="q1", uprn=None)
        # lookup_address alone still picks the property by UPRN.
        with pytest.raises(ValueError, match="identifying the property"):
            XfpFormRetriever(
                self.FORM, page="1", question="q1", uprn=None, lookup_address=True
            )

    def test_valid_configurations_construct(self):
        from waste_collection_schedule.service.JaduXfp import XfpFormRetriever

        assert XfpFormRetriever(self.FORM, page="1", question="q1").uprn == "uprn"
        by_address = XfpFormRetriever(
            self.FORM, page="1", question="q1", uprn=None, address="address"
        )
        assert by_address.lookup_address is True


class TestXmlInJsonAndNestedGroups:
    def test_xml_parser_reads_xml_out_of_a_json_field(self):
        from waste_collection_schedule import parsers

        response = MagicMock()
        response.json.return_value = {
            "result": '<?xml version="1.0" encoding="utf-8"?>'
            '<r xmlns="urn:x"><Job><Name>A</Name></Job><Job><Name>B</Name></Job></r>'
        }
        jobs = parsers.XmlParser(
            ".//x:Job", namespaces={"x": "urn:x"}, from_json_key="result"
        )(response)
        assert [job.findtext("x:Name", namespaces={"x": "urn:x"}) for job in jobs] == [
            "A",
            "B",
        ]

    def test_flatten_groups_takes_a_list_of_lists(self):
        from waste_collection_schedule import preprocessors

        flat = preprocessors.FlattenGroups()([[{"a": 1}, {"a": 2}], [{"a": 3}]])
        assert list(flat) == [{"a": 1}, {"a": 2}, {"a": 3}]


class TestWasteInfoComponents:
    """The waste-info.com.au (Impact Apps) platform components."""

    @staticmethod
    def _response(payload):
        response = MagicMock()
        response.json.return_value = payload
        return response

    @freeze_time("2026-09-26")  # a Saturday
    def test_events_parser_expands_weekly_events_and_reads_one_offs(self):
        from waste_collection_schedule.service.WasteInfo import WasteInfoEventsParser

        payload = [
            # Weekly on Sunday, which FullCalendar numbers 0.
            {"start_date": "2026-09-20", "daysOfWeek": [0], "event_type": "organic"},
            # Weekly on Monday. The real calendars put the property details on
            # one ordinary event row like this one.
            {
                "property": {"address": "1 Test St"},
                "start_date": "2026-09-21",
                "daysOfWeek": [1],
                "event_type": "waste",
            },
            {"start": "2026-10-01", "event_type": "special", "name": "Drop off"},
            # A drop-off weekend: FullCalendar's end is exclusive.
            {
                "start": "2026-10-03",
                "end": "2026-10-05",
                "event_type": "special",
                "name": "Weekend",
            },
            # A one-day event that spells out its exclusive end.
            {"start": "2026-10-02", "end": "2026-10-03", "event_type": "recycle"},
            # No event_type names no collection.
            {"start": "2026-10-02"},
        ]
        records = WasteInfoEventsParser(window_days=9)(self._response(payload))
        got = [(r["date"].isoformat(), r["type"], r["name"]) for r in records]
        assert got == [
            # Expanded from today, not from the series' start in the past.
            ("2026-09-27", "organic", None),
            ("2026-10-04", "organic", None),
            ("2026-09-28", "waste", None),
            # The window's last day (today + 9) is included.
            ("2026-10-05", "waste", None),
            ("2026-10-01", "special", "Drop off"),
            ("2026-10-03", "special", "Weekend"),
            ("2026-10-04", "special", "Weekend"),
            ("2026-10-02", "recycle", None),
        ]

    def test_council_api_accepts_name_url_slug_and_old_spelling(self):
        from waste_collection_schedule.service.WasteInfo import council_api

        assert council_api("City of Ballarat") == "https://ballarat.waste-info.com.au"
        assert (
            council_api("Murrindindi Shire Counci")
            == "https://murrindindi.waste-info.com.au"
        )
        assert (
            council_api("https://brisbane.waste-info.com.au/")
            == "https://brisbane.waste-info.com.au"
        )
        assert council_api("redland") == "https://redland.waste-info.com.au"

    def test_property_lookup_tries_each_register_in_turn(self):
        from waste_collection_schedule.service.WasteInfo import (
            PropertyKey,
            WasteInfoProperty,
        )

        answers = {
            "https://a/api/v1/localities.json": {
                "localities": [{"id": 1, "name": "Elsewhere"}]
            },
            "https://b/api/v1/localities.json": {
                "localities": [{"id": 7, "name": "Summer Hill"}]
            },
            "https://b/api/v1/streets.json": {
                "streets": [{"id": 70, "name": "Lackey Street"}]
            },
            "https://b/api/v1/properties.json": {
                "properties": [{"id": 700, "name": "29 Lackey Street Summer Hill"}]
            },
        }
        source = MagicMock()
        source.params = {
            "suburb": "summer  hill",
            "street_name": "Lackey Street",
            "street_number": "29",
        }
        source.session.get.side_effect = lambda url, **_: self._response(answers[url])

        step = WasteInfoProperty(("https://a", "https://b"))
        assert step(source, ()) == PropertyKey("https://b", 700)

        # A one-line address whose suburb only the second register knows is
        # not stopped by the first register failing to split it.
        source.params = {"street_address": "29 Lackey Street, Summer Hill"}
        step = WasteInfoProperty(
            ("https://a", "https://b"), street_address="street_address"
        )
        assert step(source, ()) == PropertyKey("https://b", 700)

    def test_one_line_address_unknown_to_every_register_lists_all_suburbs(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.service.WasteInfo import WasteInfoProperty

        answers = {
            "https://a/api/v1/localities.json": {
                "localities": [{"id": 1, "name": "Elsewhere"}]
            },
            "https://b/api/v1/localities.json": {
                "localities": [{"id": 7, "name": "Summer Hill"}]
            },
        }
        source = MagicMock()
        source.params = {"street_address": "1 Nowhere Road, Atlantis"}
        source.session.get.side_effect = lambda url, **_: self._response(answers[url])

        step = WasteInfoProperty(
            ("https://a", "https://b"), street_address="street_address"
        )
        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
            step(source, ())
        assert raised.value.argument == "street_address"
        assert raised.value.suggestions == ["Elsewhere", "Summer Hill"]

    def test_property_id_skips_the_address_lookup(self):
        from waste_collection_schedule.service.WasteInfo import (
            PropertyKey,
            WasteInfoProperty,
        )

        source = MagicMock()
        source.params = {"propertyID": "21444"}
        step = WasteInfoProperty("https://w", property_id="propertyID")
        assert step(source, ()) == PropertyKey("https://w", "21444")
        source.session.get.assert_not_called()

    def test_split_address_prefers_the_longest_suburb(self):
        from waste_collection_schedule.service.WasteInfo import split_address

        assert split_address(
            "399 Queen St, Altona Meadows", ["Altona", "Altona Meadows"]
        ) == ("399", "Queen St", "Altona Meadows")


class TestIndexAndYearlyFetch:
    """retrievers.JsonIndexLookup and retrievers.YearUrl."""

    @staticmethod
    def _source(**params):
        source = MagicMock()
        source.params = params
        return source

    def test_index_lookup_resolves_the_name_to_its_id(self):
        from waste_collection_schedule import retrievers

        source = self._source(town="  bad   GANDERSHEIM ")
        source.session.get.return_value.json.return_value = {
            "towns": [
                {"id": "abbecke", "name": "Abbecke"},
                {"id": "bad_gandersheim", "name": "Bad Gandersheim"},
            ]
        }
        lookup = retrievers.JsonIndexLookup(
            "https://x/index.json", argument="town", items=("towns",)
        )
        assert lookup(source) == "bad_gandersheim"
        # Also usable as a LookupChainRetriever step.
        assert lookup(source, ()) == "bad_gandersheim"

    def test_index_lookup_suggests_every_name_on_a_miss(self):
        from waste_collection_schedule import retrievers
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )

        source = self._source(town="Nowhere")
        source.session.get.return_value.json.return_value = [
            {"id": "a", "name": "Abbecke"}
        ]
        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
            retrievers.JsonIndexLookup("https://x/i.json", argument="town")(source)
        assert raised.value.argument == "town"
        assert "Abbecke" in str(raised.value)

    def test_year_url_formats_year_key_and_params(self):
        from waste_collection_schedule import retrievers

        source = self._source(district="north")
        retrievers.YearUrl("https://x/{year}/{district}-{key}.json")(
            source, 2026, "abbecke"
        )
        assert (
            source.session.get.call_args.args[0] == "https://x/2026/north-abbecke.json"
        )
        source.session.get.return_value.raise_for_status.assert_called_once()


class TestSourcesFetchNextYear:
    """Yearly calendars that must also be asked for next year in December."""

    @staticmethod
    def _response(body, status=200):
        response = MagicMock(status_code=status, headers={}, text=body)
        response.json.side_effect = lambda: json.loads(response.text)
        if status >= 400:
            response.raise_for_status.side_effect = OSError(f"HTTP {status}")
        return response

    def _fetch(self, module_name, answer, **args):
        from importlib import import_module

        source = import_module(f"waste_collection_schedule.source.{module_name}")
        instance = source.Source(**args)
        session = MagicMock()
        session.get.side_effect = lambda url, **kwargs: answer(url, kwargs)
        session.post.side_effect = lambda url, **kwargs: answer(url, kwargs)
        session.request.side_effect = lambda method, url, **kwargs: answer(url, kwargs)
        with patch.object(source.Source, "session", session):
            return sorted(entry.date for entry in instance.fetch())

    @freeze_time("2026-12-24")
    @pytest.mark.parametrize("next_status", [200, 404])
    def test_hvcgroep_nl(self, next_status):
        def day(date):
            return {"ophaaldatum": date, "afvalstroom_id": 1}

        def answer(url, kwargs):
            if "/kalender/2026" in url:
                days = [day("2026-12-28"), day("2027-01-05")]
                return self._response(json.dumps(days))
            if "/kalender/2027" in url:
                days = [day("2027-01-05"), day("2027-01-19")]
                return self._response(json.dumps(days), next_status)
            if url.endswith("/afvalstromen"):
                return self._response('[{"id": 1, "title": "GFT afval"}]')
            return self._response('[{"bagid": "1"}]')

        dates = self._fetch(
            "hvcgroep_nl", answer, postal_code="2591BB", house_number="87"
        )
        expected = [datetime.date(2026, 12, 28), datetime.date(2027, 1, 5)]
        if next_status == 200:
            expected.append(datetime.date(2027, 1, 19))
        assert dates == expected

    @freeze_time("2026-12-24")
    @pytest.mark.parametrize("next_status", [200, 404])
    def test_moray_gov_uk(self, next_status):
        def answer(url, kwargs):
            year = int(re.search(r"cal_(\d{4})_view", url).group(1))
            page = (
                f'<div class="title_txt">Collections for {year}</div>'
                '<div class="month-container"><div class="month-header">January'
                '</div><div class="days-container"><div class="G">5</div></div></div>'
            )
            return self._response(page, 200 if year == 2026 else next_status)

        dates = self._fetch("moray_gov_uk", answer, id="13734")
        expected = [datetime.date(2026, 1, 5)]
        if next_status == 200:
            expected.append(datetime.date(2027, 1, 5))
        assert dates == expected

    @freeze_time("2026-12-24")
    @pytest.mark.parametrize("published", [True, False])
    def test_stadtservice_bruehl_de(self, published):
        def answer(url, kwargs):
            data = kwargs["data"]
            if "post_year" not in data:
                return self._response(
                    '<input type="hidden" name="post_district" value="7O">'
                )
            year = data["post_year"]
            day = {2026: "20261228", 2027: "20270105"}[year]
            event = (
                f"BEGIN:VEVENT\r\nUID:{year}\r\nDTSTART;VALUE=DATE:{day}\r\n"
                "SUMMARY:Biotonne (Braun) - Abfuhr\r\nEND:VEVENT\r\n"
            )
            if year == 2027 and not published:
                event = ""
            return self._response(
                f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{event}END:VCALENDAR\r\n"
            )

        dates = self._fetch(
            "stadtservice_bruehl_de", answer, strasse="Badorfer Straße", hnr="1"
        )
        expected = [datetime.date(2026, 12, 28)]
        if published:
            expected.append(datetime.date(2027, 1, 5))
        assert dates == expected

    @freeze_time("2026-12-24")
    @pytest.mark.parametrize("published", [True, False])
    @pytest.mark.parametrize(
        "module_name,city",
        [("gmrmatawinie_qc_ca", "Saint-Côme"), ("mrcjoliette_qc_ca", "Crabtree")],
    )
    def test_quebec(self, module_name, city, published):
        days = [datetime.date(2026, 12, 29)]
        if published:
            days.append(datetime.date(2027, 1, 5))

        def answer(url, kwargs):
            start, end = (
                datetime.datetime.fromtimestamp(
                    kwargs["params"][key] / 1000, tz=datetime.UTC
                ).date()
                for key in ("from", "to")
            )
            # MRC Matawinie answers a window spanning two years with nothing.
            if module_name == "gmrmatawinie_qc_ca" and start.year != end.year:
                return self._response('{"result": []}')
            noon = datetime.time(12, tzinfo=datetime.UTC)
            events = [
                {
                    "color": "bac_noir",
                    "start": int(
                        datetime.datetime.combine(day, noon).timestamp() * 1000
                    ),
                }
                for day in days
                if start <= day <= end
            ]
            return self._response(json.dumps({"result": events}))

        assert self._fetch(module_name, answer, city_id=city) == days


@freeze_time("2027-01-02")
class TestSidecYearFallback:
    """SIDEC appended 2027 dates to 2026.json without changing its year field."""

    @staticmethod
    def _response(status, dates=()):
        from requests import Response

        response = Response()
        response.status_code = status
        response._content = json.dumps(
            {
                "year": 2026,
                "communes": {
                    "Rambrouch": {"menager": dates, "fournisseur": "mixte"},
                    "Mersch": {"bio": ["2027-01-07"]},
                },
            }
        ).encode()
        return response

    def test_combined_calendar(self):
        from waste_collection_schedule.source.sidec_lu import Source

        source = Source(commune="Rambrouch (1234)")
        with patch.object(
            source.session,
            "get",
            side_effect=[
                self._response(404),
                self._response(200, ["2026-01-05", "2027-01-04"]),
            ],
        ) as get:
            entries = source.fetch()
        assert [call.args[0] for call in get.call_args_list] == [
            "https://sidec.lu/collectes/2027.json",
            "https://sidec.lu/collectes/2026.json",
        ]
        assert datetime.date(2027, 1, 4) in [entry.date for entry in entries]

    @pytest.mark.parametrize("status", [404, 503])
    def test_no_current_dates_for_commune_or_server_error(self, status):
        from requests import HTTPError
        from waste_collection_schedule.source.sidec_lu import Source

        source = Source(commune="Rambrouch")
        with (
            patch.object(
                source.session,
                "get",
                side_effect=[
                    self._response(status),
                    self._response(200, ["2026-01-05"]),
                ],
            ) as get,
            pytest.raises(HTTPError) as error,
        ):
            source.fetch()
        assert error.value.response.status_code == status
        assert get.call_count == (2 if status == 404 else 1)


class TestYearlyRetriever:
    """retrievers.YearlyRetriever year rollover and fallback behavior."""

    @freeze_time("2026-12-22")
    def test_falls_back_to_next_year_when_current_year_fails_in_rollover_month(self):
        from waste_collection_schedule import retrievers

        next_year_response = MagicMock(name="resp_2027")
        requested_years: list[int] = []

        def fetch(source, year, context):
            requested_years.append(year)
            if year == 2026:
                raise LookupError("no remaining collections in 2026")
            return next_year_response

        retriever = retrievers.YearlyRetriever(fetch=fetch, rollover_month=12)
        assert retriever(MagicMock()) == [next_year_response]
        assert requested_years == [2026, 2027]

    @freeze_time("2026-12-22")
    def test_reraises_current_year_error_when_both_years_fail(self):
        from waste_collection_schedule import retrievers
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )

        requested_years: list[int] = []

        def fetch(source, year, context):
            requested_years.append(year)
            if year == 2026:
                raise SourceArgumentNotFoundWithSuggestions("house_number", 999, [])
            raise ValueError("next year not published yet")

        retriever = retrievers.YearlyRetriever(fetch=fetch, rollover_month=1)
        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
            retriever(MagicMock())
        assert raised.value.argument == "house_number"
        assert requested_years == [2026, 2027]

    @freeze_time("2026-06-15")
    def test_does_not_try_next_year_before_rollover_month(self):
        from waste_collection_schedule import retrievers

        requested_years: list[int] = []

        def fetch(source, year, context):
            requested_years.append(year)
            raise LookupError("missing")

        retriever = retrievers.YearlyRetriever(fetch=fetch, rollover_month=12)
        with pytest.raises(LookupError):
            retriever(MagicMock())
        assert requested_years == [2026]

    @freeze_time("2026-12-22")
    def test_keeps_current_year_when_next_year_fails(self):
        from waste_collection_schedule import retrievers

        current_response = MagicMock(name="resp_2026")

        def fetch(source, year, context):
            if year == 2026:
                return current_response
            raise ValueError("not published yet")

        retriever = retrievers.YearlyRetriever(fetch=fetch, rollover_month=12)
        assert retriever(MagicMock()) == [current_response]

    @freeze_time("2026-12-22")
    def test_awb_oldenburg_returns_next_year_when_current_year_has_no_export_link(
        self,
    ):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.source.awb_oldenburg_de import Source

        form_html = (
            "<form></form>"
            '<form action="/abfuhrkalender.html">'
            '<input type="hidden" name="__csrf" value="tok"/>'
            '<select name="tx_collectioncalendar_collectioncalendar[street]">'
            '<option value="42">Friedhofsweg</option>'
            "</select>"
            '<select name="tx_collectioncalendar_collectioncalendar[year]">'
            '<option value="2026">2026</option>'
            '<option value="2027">2027</option>'
            "</select>"
            "</form>"
        )
        empty_result_html = "<html><body><p>No upcoming dates</p></body></html>"
        export_result_html = (
            '<html><body><a href="/exportIcs?year=2027">Export</a></body></html>'
        )
        ics_2027 = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "BEGIN:VEVENT\r\n"
            "DTSTART;VALUE=DATE:20270104\r\n"
            "SUMMARY:Restabfall\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )

        def fake_get(url, **_):
            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            if "exportIcs" in url:
                resp.text = ics_2027
                resp.content = ics_2027.encode()
            else:
                resp.text = form_html
            return resp

        def fake_post(url, data=None, **_):
            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            year = (data or {}).get("tx_collectioncalendar_collectioncalendar[year]")
            resp.text = export_result_html if year == "2027" else empty_result_html
            return resp

        src = Source(street="Friedhofsweg", house_number=30)
        session = MagicMock()
        session.get.side_effect = fake_get
        session.post.side_effect = fake_post
        src._session = session

        collections = src.fetch()
        assert len(collections) == 1
        assert collections[0].date == datetime.date(2027, 1, 4)

        # Invalid house number: neither year has an export link -> still raises.
        def fake_post_both_empty(url, data=None, **_):
            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            resp.text = empty_result_html
            return resp

        session.post.side_effect = fake_post_both_empty
        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
            src.fetch()
        assert raised.value.argument == "house_number"

    @freeze_time("2026-10-15")
    @pytest.mark.parametrize(
        "make_error",
        [
            lambda: _make_requests_error("Timeout", "read timed out"),
            lambda: _make_requests_error("ConnectionError", "connection reset"),
            lambda: _make_requests_http_error(503),
            lambda: _make_curl_timeout_error(),
            lambda: _make_curl_http_error(502),
            lambda: _make_requests_http_error(429),
        ],
    )
    def test_reraises_transient_current_year_error_without_falling_back(
        self, make_error
    ):
        from waste_collection_schedule import retrievers

        requested_years: list[int] = []
        err = make_error()

        def fetch(source, year, context):
            requested_years.append(year)
            if year == 2026:
                raise err
            return MagicMock(name="resp_2027")

        retriever = retrievers.YearlyRetriever(fetch=fetch, rollover_month=1)
        with pytest.raises(type(err)):
            retriever(MagicMock())
        assert requested_years == [2026]

    @freeze_time("2026-12-22")
    def test_falls_back_on_http_404_and_logs_warning(self, caplog):
        import logging

        from waste_collection_schedule import retrievers

        next_year_response = MagicMock(name="resp_2027")
        requested_years: list[int] = []

        def fetch(source, year, context):
            requested_years.append(year)
            if year == 2026:
                raise _make_requests_http_error(404)
            return next_year_response

        source = MagicMock()
        source.TITLE = "Test Source"
        retriever = retrievers.YearlyRetriever(fetch=fetch, rollover_month=12)
        with caplog.at_level(
            logging.WARNING, logger="waste_collection_schedule.retrievers"
        ):
            assert retriever(source) == [next_year_response]

        assert requested_years == [2026, 2027]
        assert any(
            "2026" in rec.message and "2027" in rec.message for rec in caplog.records
        )


def _make_requests_error(cls_name: str, message: str) -> Exception:
    import requests

    return getattr(requests, cls_name)(message)


def _make_requests_http_error(status_code: int) -> Exception:
    import requests

    resp = requests.Response()
    resp.status_code = status_code
    return requests.HTTPError(f"HTTP {status_code}", response=resp)


def _make_curl_timeout_error() -> Exception:
    from curl_cffi.requests.exceptions import Timeout as CurlTimeout

    return CurlTimeout("timed out")


def _make_curl_http_error(status_code: int) -> Exception:
    from curl_cffi.requests.exceptions import HTTPError as CurlHTTPError

    resp = MagicMock()
    resp.status_code = status_code
    return CurlHTTPError(f"HTTP {status_code}", 0, resp)


class TestDeclaredRequests:
    """retrievers.Request, Lookup, Chain and Suggestions (#7139)."""

    @staticmethod
    def _source(**params):
        source = MagicMock()
        source.params = params
        return source

    def test_request_resolves_every_field_against_args_and_params(self):
        from waste_collection_schedule import retrievers

        source = self._source(street="Main St")
        request = retrievers.Request(
            lambda year, street_id, **_: f"https://x/{year}",
            method="POST",
            params={"fixed": 1},
            data=lambda year, street_id, street, **_: {"id": street_id, "s": street},
            headers={"Accept": "text/calendar"},
        )
        request(source, 2026, "42")
        call = source.session.post.call_args
        assert call.args[0] == "https://x/2026"
        assert call.kwargs["params"] == {"fixed": 1}
        assert call.kwargs["data"] == {"id": "42", "s": "Main St"}
        assert call.kwargs["headers"] == {"Accept": "text/calendar"}
        source.session.post.return_value.raise_for_status.assert_called_once()

    def test_request_rejects_a_body_on_a_get(self):
        from waste_collection_schedule import retrievers

        with pytest.raises(ValueError):
            retrievers.Request("https://x", data={"a": 1})

    def test_request_before_steps_extend_the_args(self):
        from waste_collection_schedule import retrievers

        source = self._source()
        source.session.get.return_value.json.return_value = {"token": "t0k"}
        request = retrievers.Request(
            "https://x/ics",
            before=(
                retrievers.Lookup(
                    "https://x/token",
                    pick=lambda response, *_, **__: response.json()["token"],
                ),
            ),
            params=lambda year, token, **_: {"year": year, "data": token},
        )
        request(source, 2026)
        assert source.session.get.call_args.kwargs["params"] == {
            "year": 2026,
            "data": "t0k",
        }

    def test_request_when_false_makes_no_request(self):
        from waste_collection_schedule import retrievers

        source = self._source()
        request = retrievers.Request("https://x", when=lambda *_, **__: False)
        assert request(source) is None
        source.session.get.assert_not_called()

    def test_request_optional_gives_nothing_when_it_fails(self, caplog):
        from curl_cffi.requests import RequestsError
        from curl_cffi.requests.exceptions import HTTPError
        from waste_collection_schedule import retrievers

        source = self._source()
        request = retrievers.Request(
            lambda target, *_, **__: f"https://x/{target}",
            optional=lambda target, *_, **__: target == "old",
        )
        source.session.get.return_value.raise_for_status.side_effect = HTTPError("404")
        assert request(source, "old") is None
        assert "Left out https://x/old: 404" in caplog.text
        with pytest.raises(HTTPError):
            request(source, "new")
        source.session.get.side_effect = RequestsError("timed out")
        assert request(source, "old") is None
        with pytest.raises(RequestsError):
            request(source, "new")

    def test_request_retry_if_asks_once_more(self):
        from waste_collection_schedule import retrievers

        source = self._source()
        first, second = MagicMock(text="interstitial"), MagicMock(text="page")
        source.session.get.side_effect = [first, second]
        request = retrievers.Request(
            "https://x", retry_if=lambda response: response.text == "interstitial"
        )
        assert request(source) is second
        assert source.session.get.call_count == 2

    def test_request_retries_repeats_a_flagged_response_up_to_n_times(self):
        from waste_collection_schedule import retrievers

        source = self._source()
        pages = [MagicMock(text="interstitial") for _ in range(3)]
        source.session.get.side_effect = [*pages, MagicMock(text="page")]
        request = retrievers.Request(
            "https://x",
            retry_if=lambda response: response.text == "interstitial",
            retries=2,
        )
        # Asked twice more, then the last (still flagged) response is returned.
        assert request(source) is pages[2]
        assert source.session.get.call_count == 3

    def test_request_names_a_cloudflare_challenge(self):
        from curl_cffi.requests.exceptions import HTTPError
        from waste_collection_schedule import retrievers

        source = self._source()
        source.session.get.return_value = MagicMock(
            status_code=403, headers={"cf-mitigated": "challenge"}
        )
        with pytest.raises(retrievers.CloudflareChallengeError) as raised:
            retrievers.Request("https://x/api")(source)
        # Still an HTTPError, so callers handling an error status keep working.
        assert isinstance(raised.value, HTTPError)
        assert "Cloudflare challenge" in str(raised.value)
        source.session.get.return_value.raise_for_status.assert_not_called()

    def test_lookup_picks_from_the_response_with_keys_and_params(self):
        from waste_collection_schedule import retrievers

        source = self._source(street="Main St")
        source.session.get.return_value.json.return_value = {"Main St": "7"}
        lookup = retrievers.Lookup(
            lambda city_id, **_: f"https://x/{city_id}/streets",
            pick=lambda response, city_id, street, **_: response.json()[street],
        )
        assert lookup(source, ("berlin",)) == "7"
        assert source.session.get.call_args.args[0] == "https://x/berlin/streets"

    def test_lookup_given_and_when_skip_the_request(self):
        from waste_collection_schedule import retrievers

        source = self._source(street_id="99", street=None)
        given = retrievers.Lookup(
            "https://x",
            given=lambda street_id=None, **_: street_id,
            pick=lambda *_, **__: "unused",
        )
        skipped = retrievers.Lookup(
            "https://x",
            when=lambda street=None, **_: street is not None,
            pick=lambda *_, **__: "unused",
        )
        assert given(source) == "99"
        assert skipped(source) is None
        source.session.get.assert_not_called()

    def test_lookup_takes_a_whole_request_but_not_both(self):
        from waste_collection_schedule import retrievers

        request = retrievers.Request("https://x")
        assert retrievers.Lookup(request, pick=lambda *_: 1).request is request
        with pytest.raises(ValueError):
            retrievers.Lookup(request, pick=lambda *_: 1, method="POST")

    def test_chain_resolves_to_the_tuple_of_keys(self):
        from waste_collection_schedule import retrievers

        source = self._source()
        chain = retrievers.Chain(
            lambda source, keys: "a",
            lambda source, keys: f"{keys[-1]}b",
        )
        assert chain(source) == ("a", "ab")

    def test_suggestions_pick_and_fallback(self):
        from waste_collection_schedule import retrievers

        source = self._source(street="Mai")
        source.session.get.return_value.json.return_value = ["Main St", "High St"]
        suggestions = retrievers.Suggestions(
            "https://x",
            pick=lambda response, street, **_: [
                s for s in response.json() if s.startswith(street)
            ],
        )
        assert suggestions(source) == ["Main St"]

        source.session.get.side_effect = OSError("down")
        with pytest.raises(OSError):
            suggestions(source)
        quiet = retrievers.Suggestions(
            "https://x", pick=lambda *_, **__: [], fallback=[]
        )
        assert quiet(source) == []
        assert quiet(None) == []


class TestNextActionRetriever:
    """retrievers.NextActionRetriever's bundle scan (port of #8506)."""

    PAGE = (
        '<script src="/_next/static/chunks/a.js"></script>'
        '<script src="/_next/static/chunks/b.js"></script>'
    )

    @staticmethod
    def _chunk(*ids):
        text = " ".join(f'"{i}" searchAddressAction' for i in ids)
        return MagicMock(status_code=200, text=text)

    @staticmethod
    def _accepted():
        return MagicMock(status_code=200, text='0:{}\n1:{"id": "k"}')

    def _retriever(self):
        from waste_collection_schedule import retrievers

        return retrievers.NextActionRetriever(
            page_url="https://x/page",
            action_name="searchAddressAction",
            arguments=["Main St 1"],
            extract=lambda result, source: result["id"] if result else None,
            schedule_url=lambda key, **_: f"https://x/{key}.ics",
        )

    def _source(self, gets, posts):
        source = MagicMock()
        source.params = {}
        source.session.get.side_effect = gets
        source.session.post.side_effect = posts
        return source

    def test_stops_downloading_chunks_once_an_id_is_accepted(self):
        stale, live = "a" * 40, "b" * 40
        source = self._source(
            [MagicMock(text=self.PAGE), self._chunk(stale, live), MagicMock()],
            [MagicMock(status_code=404, text=""), self._accepted()],
        )
        self._retriever()(source)
        urls = [call.args[0] for call in source.session.get.call_args_list]
        assert urls == [
            "https://x/page",
            "https://x/_next/static/chunks/a.js",
            "https://x/k.ics",
        ]

    def test_a_rotated_id_triggers_a_fresh_scan(self):
        old, new = "a" * 40, "b" * 40
        retriever = self._retriever()
        source = self._source(
            [
                MagicMock(text=self.PAGE),
                self._chunk(old),
                MagicMock(),  # schedule
                MagicMock(text=self.PAGE),
                self._chunk(new),
                MagicMock(),  # schedule
            ],
            [self._accepted(), MagicMock(status_code=404, text=""), self._accepted()],
        )
        retriever(source)
        retriever(source)
        sent = [
            call.kwargs["headers"]["next-action"]
            for call in source.session.post.call_args_list
        ]
        assert sent == [old, old, new]

    def test_rate_limiting_is_raised_not_read_as_a_stale_id(self):
        limited = MagicMock(status_code=429, text="")
        limited.raise_for_status.side_effect = RuntimeError("429")
        source = self._source(
            [MagicMock(text=self.PAGE), self._chunk("a" * 40, "b" * 40)],
            [limited],
        )
        with pytest.raises(RuntimeError):
            self._retriever()(source)
        assert source.session.post.call_count == 1


class TestAbfallkalenderRetriever:
    """service/Abfallkalender.py's retriever for the whole vendor conversation."""

    _DISTRICTS = (
        "f.ak_ortsteil.options[1].value = '1-1';"
        "f.ak_ortsteil.options[1].text = 'Kernstadt';"
        "f.ak_ortsteil.options[2].value = '2-0';"
        "f.ak_ortsteil.options[2].text = 'Dorf';"
    )
    _STREETS = "f.ak_strasse.options[1].value = '51';f.ak_strasse.options[1].text = 'Futterhof';"

    def _source(self, **params):
        source = MagicMock()
        source.params = params
        replies = {
            "get_ortsteile.php": self._DISTRICTS,
            "get_strassen.php": self._STREETS,
        }
        source.session.get.side_effect = lambda url, **_: MagicMock(
            text=replies[url.rsplit("/", 1)[-1]]
        )
        return source

    def test_resolves_district_and_street_then_posts_each_year(self):
        from waste_collection_schedule.service.Abfallkalender import (
            AbfallkalenderRetriever,
        )

        source = self._source(district="Kernstadt", street="Futterhof")
        retriever = AbfallkalenderRetriever(
            "https://x/module/abfallkalender",
            district="district",
            street="street",
            form=lambda year: {"extra": year},
            rollover_month=None,
        )
        retriever(source)
        data = source.session.post.call_args.kwargs["data"]
        assert list(data) == [
            "year",
            "ak_bezirk",
            "ak_ortsteil",
            "alle_arten",
            "extra",
            "ak_strasse",
        ]
        assert data["ak_ortsteil"] == "1-1"
        assert data["ak_strasse"] == "51"

    def test_single_street_district_skips_the_street_lookup(self):
        from waste_collection_schedule.service.Abfallkalender import (
            AbfallkalenderRetriever,
        )

        source = self._source(district="Dorf", street=None)
        AbfallkalenderRetriever(
            "https://x/m",
            district="district",
            street="street",
            street_required=True,
            rollover_month=None,
        )(source)
        assert "ak_strasse" not in source.session.post.call_args.kwargs["data"]
        assert source.session.get.call_count == 1

    def test_required_street_is_reported_with_the_list(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentRequiredWithSuggestions,
        )
        from waste_collection_schedule.service.Abfallkalender import (
            AbfallkalenderRetriever,
        )

        source = self._source(district="Kernstadt", street=None)
        retriever = AbfallkalenderRetriever(
            "https://x/m",
            district="district",
            street="street",
            street_required=True,
            rollover_month=None,
        )
        with pytest.raises(SourceArgumentRequiredWithSuggestions) as raised:
            retriever(source)
        assert "Futterhof" in str(raised.value)


class TestSismsPl:
    """The SISMS / BLISKO platform components."""

    def test_owner_accepts_the_listed_name_and_the_short_one(self):
        from waste_collection_schedule.service.SismsPl import owner_id

        # The config flow pre-fills the full listed name; people type the short
        # one. Both must resolve.
        assert owner_id("Gmina Jeżewo") == owner_id("Jeżewo") == 218
        assert owner_id(" miasto rydułtowy ") == 223

    def test_unknown_owner_lists_the_gminas(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.service.SismsPl import owner_id

        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
            owner_id("Nowhere")
        assert raised.value.argument == "owner"

    def test_parser_names_each_reception_by_its_bin(self):
        from waste_collection_schedule.service.SismsPl import SismsParser

        response = {
            "bins": {"data": [{"id": "b:1", "name": "Szkło"}]},
            "timetable": {
                "data": [
                    {"receptions": [{"date": "2026-10-01", "binId": "b:1"}]},
                    {"receptions": [{"date": "2026-11-05", "binId": "b:1"}]},
                ]
            },
        }
        assert SismsParser()(response) == [
            {"date": "2026-10-01", "type": "Szkło"},
            {"date": "2026-11-05", "type": "Szkło"},
        ]

    def test_retriever_needs_a_house_number(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentExceptionMultiple,
        )
        from waste_collection_schedule.service.SismsPl import SismsRetriever

        source = MagicMock()
        source.params = {"owner": "Jeżewo", "town": "Ciemniki"}
        with pytest.raises(SourceArgumentExceptionMultiple):
            SismsRetriever()(source)
        source.session.get.assert_not_called()


class TestArcGisComponents:
    """ArcGis service contributes a Retriever and a Parser, kept independent."""

    def test_feature_retriever_geocodes_then_queries_raw(self):
        from waste_collection_schedule.service import ArcGis

        source = MagicMock()
        source.params = {"address": "1 Test St"}
        captured = {}

        def fake_get(url, params=None, timeout=None):
            captured["url"] = url
            captured["params"] = params
            return MagicMock()

        retriever = ArcGis.ArcGisFeatureRetriever(
            "https://x/FeatureServer/0", address="address"
        )
        with (
            patch.object(ArcGis, "geocode", return_value={"x": 1.0, "y": 2.0}),
            patch.object(ArcGis.requests, "get", side_effect=fake_get),
        ):
            retriever(source)

        assert captured["url"].endswith("/FeatureServer/0/query")
        assert captured["params"]["f"] == "json"
        assert "geometry" in captured["params"]

    def test_feature_retriever_resolves_web_map_layer_per_fetch(self):
        from waste_collection_schedule.service import ArcGis

        source = MagicMock()
        source.params = {"address": "Aspen 195"}
        urls = []

        def fake_get(url, params=None, timeout=None):
            urls.append(url)
            response = MagicMock()
            response.json.return_value = {
                "operationalLayers": [
                    {"url": "https://x/Hosted/L_2026/FeatureServer/0"}
                ]
            }
            return response

        retriever = ArcGis.ArcGisFeatureRetriever(
            ArcGis.WebMapLayer("https://x/items/abc/data"),
            where=lambda address, **_: f"beladress = '{address}'",
        )
        with patch.object(ArcGis.requests, "get", side_effect=fake_get):
            retriever(source)

        assert urls == [
            "https://x/items/abc/data",
            "https://x/Hosted/L_2026/FeatureServer/0/query",
        ]

    def test_feature_retriever_bad_address_raises_source_argument(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound
        from waste_collection_schedule.service import ArcGis

        source = MagicMock()
        source.params = {"address": "nowhere"}
        retriever = ArcGis.ArcGisFeatureRetriever("https://x/FeatureServer/0")
        with patch.object(
            ArcGis, "geocode", side_effect=ArcGis.ArcGisGeocodeError("none")
        ):
            with pytest.raises(SourceArgumentNotFound):
                retriever(source)

    @pytest.mark.parametrize(
        ("address_type", "accepted"),
        [("PointAddress", True), ("StreetName", False), ("Locality", False)],
    )
    def test_feature_retriever_can_require_a_house_address(
        self, address_type, accepted
    ):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound
        from waste_collection_schedule.service import ArcGis

        source = MagicMock()
        source.params = {"address": "99999 Test St"}
        location = {"x": 1.0, "y": 2.0, "attributes": {"Addr_type": address_type}}
        retriever = ArcGis.ArcGisFeatureRetriever(
            "https://x/FeatureServer/0", address_types=ArcGis.HOUSE_ADDRESS_TYPES
        )
        with (
            patch.object(ArcGis, "geocode", return_value=location) as geocode,
            patch.object(ArcGis.requests, "get") as get,
        ):
            if accepted:
                retriever(source)
            else:
                with pytest.raises(SourceArgumentNotFound):
                    retriever(source)
        assert geocode.call_args.kwargs["out_fields"] == "Addr_type"
        assert get.called is accepted

    def test_feature_parser_extracts_attributes_from_raw_response(self):
        from waste_collection_schedule.service import ArcGis

        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "features": [{"attributes": {"a": 1}}, {"attributes": {"a": 2}}]
        }
        # Runs standalone against a fixture Response — no retriever involved.
        assert ArcGis.ArcGisFeatureParser()(resp) == [{"a": 1}, {"a": 2}]

    def test_feature_parser_empty_features(self):
        from waste_collection_schedule.service import ArcGis

        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"features": []}
        assert ArcGis.ArcGisFeatureParser()(resp) == []

    @pytest.mark.parametrize(
        "payload",
        [
            {"error": {"code": 400}},
            {"features": [{"attributes": {"a": 1}}], "exceededTransferLimit": True},
        ],
    )
    def test_feature_parser_can_require_complete_results(self, payload):
        from waste_collection_schedule.response_shape import ResponseShapeError
        from waste_collection_schedule.service import ArcGis

        resp = MagicMock()
        resp.json.return_value = payload
        parser = ArcGis.ArcGisFeatureParser(argument="address", require_complete=True)
        with pytest.raises(ResponseShapeError, match="feature results are incomplete"):
            parser(resp)

    # --- two-step lookup across two layers (fredrikstad_no) ---------------- #

    @staticmethod
    def _two_step_urls(**kwargs):
        """Run a two-step retriever over stubs; return the URLs it queried."""
        from waste_collection_schedule.service import ArcGis

        source = MagicMock()
        source.params = {"address": "Kanelveien 4"}
        urls = []

        def fake_get(url, params=None, timeout=None):
            urls.append(url)
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"features": [{"attributes": {"AvtLnr": 4711}}]}
            return resp

        retriever = ArcGis.ArcGisTwoStepFeatureRetriever(
            "https://x/MapServer/1",
            lookup_where="UPPER(Adresse) = 'KANELVEIEN 4'",
            schedule_where=lambda key, **_: f"AvtLnr = {key}",
            id_field="AvtLnr",
            **kwargs,
        )
        with patch.object(ArcGis.requests, "get", side_effect=fake_get):
            retriever(source)
        return urls

    def test_two_step_retriever_looks_up_on_the_same_layer_by_default(self):
        # The default must leave every existing single-layer provider unchanged.
        assert self._two_step_urls() == [
            "https://x/MapServer/1/query",
            "https://x/MapServer/1/query",
        ]

    def test_two_step_retriever_can_look_up_on_a_second_layer(self):
        # A MapServer that splits the address index (layer 0) from the dated
        # schedule (layer 1) queries each on its own layer.
        assert self._two_step_urls(lookup_url="https://x/MapServer/0") == [
            "https://x/MapServer/0/query",
            "https://x/MapServer/1/query",
        ]

    # --- coded-value domains (fredrikstad_no) ------------------------------ #

    @staticmethod
    def _fields_response(fields):
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"fields": fields}
        return resp

    def test_coded_values_reads_a_fields_coded_value_domain(self):
        from waste_collection_schedule.service import ArcGis

        metadata = self._fields_response(
            [
                {"name": "Dato", "domain": None},
                {
                    "name": "AvfallId",
                    "domain": {
                        "type": "codedValue",
                        "codedValues": [
                            {"code": 1, "name": "Restavfall"},
                            {"code": 16, "name": "Matavfall"},
                        ],
                    },
                },
            ]
        )
        with patch.object(ArcGis.requests, "get", return_value=metadata) as get:
            values = ArcGis.coded_values("https://x/MapServer/1", "AvfallId")

        assert values == {1: "Restavfall", 16: "Matavfall"}
        # The domain lives on the layer itself, not on /query.
        assert get.call_args.args[0] == "https://x/MapServer/1"
        assert get.call_args.kwargs["params"] == {"f": "json"}

    def test_coded_values_is_empty_without_a_coded_domain(self):
        from waste_collection_schedule.service import ArcGis

        cases = [
            [{"name": "AvfallId", "domain": None}],
            [{"name": "AvfallId", "domain": {"type": "range"}}],
            [{"name": "SomethingElse", "domain": {"type": "codedValue"}}],
            [],
        ]
        for fields in cases:
            with patch.object(
                ArcGis.requests, "get", return_value=self._fields_response(fields)
            ):
                assert ArcGis.coded_values("https://x/MapServer/1", "AvfallId") == {}

    def test_coded_value_parser_decodes_falls_back_and_names_the_unknown(self):
        from waste_collection_schedule.service import ArcGis

        features = MagicMock()
        features.raise_for_status.return_value = None
        features.json.return_value = {
            "features": [
                {"attributes": {"Dato": 1, "AvfallId": 1}},
                {"attributes": {"Dato": 2, "AvfallId": 4}},
                {"attributes": {"Dato": 3, "AvfallId": 99}},
            ]
        }
        metadata = self._fields_response(
            [
                {
                    "name": "AvfallId",
                    "domain": {
                        "type": "codedValue",
                        "codedValues": [{"code": 1, "name": "Restavfall"}],
                    },
                }
            ]
        )
        parser = ArcGis.ArcGisCodedValueParser(
            "https://x/MapServer/1",
            "AvfallId",
            into="AvfallNavn",
            fallback={4: "Glass og metall"},
            unknown="Avfall {code}",
        )
        with patch.object(ArcGis.requests, "get", return_value=metadata):
            records = parser(features)

        assert [r["AvfallNavn"] for r in records] == [
            "Restavfall",  # the layer's own domain
            "Glass og metall",  # the source's fallback for a code it omits
            "Avfall 99",  # neither: named rather than dropped
        ]
        # The raw code survives alongside the decoded label.
        assert [r["AvfallId"] for r in records] == [1, 4, 99]

    # --- holidays layer (shawinigan_ca) ------------------------------------ #

    @staticmethod
    def _holiday_response(attributes):
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "features": [{"attributes": attrs} for attrs in attributes]
        }
        return resp

    def test_holiday_impacts_reduces_each_impact_column(self):
        from waste_collection_schedule.service import ArcGis

        # 2026-07-01 00:00 UTC, the date every impact below is measured from.
        holiday = datetime.date(2026, 7, 1)
        layer = self._holiday_response(
            [
                {
                    "HOLIDAYDATE": 1782864000000,
                    "IMPACTGARB": "OneDayFrwd",
                    "IMPACTCOMP": "TwoDayFrwd",
                    "IMPACTSHIFT": "Shift Forw",
                    "IMPACTBACK": "OneDayBack",
                    "IMPACTRECY": "Cancel",
                    "IMPACTNONE": "None",
                    "IMPACTBLANK": "  ",
                    "IMPACTODD": "Next Sat",
                    "NOTANIMPACT": "Cancel",
                },
                # A feature with no date at all contributes nothing.
                {"HOLIDAYDATE": None, "IMPACTGARB": "Cancel"},
            ]
        )
        with patch.object(ArcGis.requests, "get", return_value=layer):
            impacts = ArcGis.holiday_impacts("https://x/MapServer/6")

        assert impacts == {
            "IMPACTGARB": {holiday: holiday + datetime.timedelta(days=1)},
            "IMPACTCOMP": {holiday: holiday + datetime.timedelta(days=2)},
            "IMPACTSHIFT": {holiday: holiday + datetime.timedelta(days=1)},
            "IMPACTBACK": {holiday: holiday - datetime.timedelta(days=1)},
            "IMPACTRECY": {holiday: None},
        }

    def test_arcgis_holiday_shift_moves_cancels_and_passes_rows_through(self):
        from waste_collection_schedule.service import ArcGis

        holiday = datetime.date(2026, 7, 1)
        layer = self._holiday_response(
            [
                {
                    "HOLIDAYDATE": 1782864000000,
                    "IMPACTGARB": "OneDayFrwd",
                    "IMPACTRECY": "Cancel",
                }
            ]
        )
        rows = [
            (holiday, "ORDURES"),  # moved by IMPACTGARB
            (holiday, "RECYCLAGE"),  # cancelled by IMPACTRECY
            (holiday, "COMPOST"),  # no column recorded: unchanged
            (datetime.date(2026, 7, 8), "ORDURES"),  # not a holiday: unchanged
        ]
        shift = ArcGis.ArcGisHolidayShift(
            "https://x/MapServer/6",
            impact_field=lambda key, _source: {
                "ORDURES": "IMPACTGARB",
                "RECYCLAGE": "IMPACTRECY",
            }.get(key),
        )
        with patch.object(ArcGis.requests, "get", return_value=layer) as get:
            assert list(shift(rows)) == [
                (datetime.date(2026, 7, 2), "ORDURES"),
                (holiday, "COMPOST"),
                (datetime.date(2026, 7, 8), "ORDURES"),
            ]
        # One request for the whole row stream, not one per row.
        assert get.call_count == 1

    def test_arcgis_holiday_shift_accepts_one_column_for_every_row(self):
        from waste_collection_schedule.service import ArcGis

        holiday = datetime.date(2026, 7, 1)
        layer = self._holiday_response(
            [{"HOLIDAYDATE": 1782864000000, "IMPACTGARB": "OneDayBack"}]
        )
        shift = ArcGis.ArcGisHolidayShift(
            "https://x/MapServer/6", impact_field="IMPACTGARB"
        )
        with patch.object(ArcGis.requests, "get", return_value=layer):
            assert list(shift([(holiday, "ORDURES"), (holiday, "COMPOST")])) == [
                (datetime.date(2026, 6, 30), "ORDURES"),
                (datetime.date(2026, 6, 30), "COMPOST"),
            ]


class TestPublishedHolidayMoves:
    """Moves announced on a council's notice page, on synthetic pages."""

    CHRISTMAS = datetime.date(2026, 12, 25)

    @staticmethod
    def _source(*responses):
        source = MagicMock()
        source.session.get.side_effect = responses
        return source

    @staticmethod
    def _page(*cells):
        page = MagicMock()
        page.text = "".join(f"<td>{cell}</td>" for cell in cells)
        return page

    @pytest.mark.parametrize(
        "text,expected",
        [
            (
                "Friday 25 December 2026 | Collections move to Monday 28 December 2026",
                {CHRISTMAS: datetime.date(2026, 12, 28)},
            ),
            (
                "Friday 1 January Collections move to Monday 4 January",
                {datetime.date(2027, 1, 1): datetime.date(2027, 1, 4)},
            ),
            (
                "Thursday 31 December moves to Saturday 2 January",
                {datetime.date(2026, 12, 31): datetime.date(2027, 1, 2)},
            ),
            (
                "Friday 25 December No change "
                "Monday 28 December Collections move to Tuesday 29 December",
                {datetime.date(2026, 12, 28): datetime.date(2026, 12, 29)},
            ),
            ("Friday 25 December 2026 move to Friday 22 January 2027", {}),
        ],
    )
    def test_reads_moves_from_the_page_text(self, text, expected):
        from waste_collection_schedule.service.HolidayNotice import published_moves

        assert published_moves(text, datetime.date(2026, 12, 18)) == expected

    def test_last_years_undated_page_does_not_move_this_years_rows(self):
        from waste_collection_schedule.service.HolidayNotice import published_moves

        moves = published_moves(
            "Thursday 25 December Collections move to Saturday 27 December",
            self.CHRISTMAS,
        )
        assert self.CHRISTMAS not in moves

    def test_moves_matching_rows_from_the_fallback_page(self):
        from waste_collection_schedule.service.HolidayNotice import (
            PublishedHolidayMoves,
        )

        source = self._source(
            OSError("HTTP Error 403"),
            self._page("Friday 25 December 2026", "Move to Monday 28 December 2026"),
        )
        rows = [(datetime.date(2026, 12, 18), "a"), (self.CHRISTMAS, "b")]
        assert list(
            PublishedHolidayMoves("https://x/1", "https://x/2")(rows, source)
        ) == [
            (datetime.date(2026, 12, 18), "a"),
            (datetime.date(2026, 12, 28), "b"),
        ]

    def test_unavailable_page_leaves_the_rows_unchanged(self):
        from waste_collection_schedule.service.HolidayNotice import (
            PublishedHolidayMoves,
        )

        rows = [(self.CHRISTMAS, "a")]
        source = self._source(OSError("HTTP Error 403"))
        assert list(PublishedHolidayMoves("https://x")(rows, source)) == rows

    def test_page_is_not_requested_outside_its_months(self):
        from waste_collection_schedule.service.HolidayNotice import (
            PublishedHolidayMoves,
        )

        rows = [(datetime.date(2026, 11, 4), "a")]
        source = self._source()
        assert list(PublishedHolidayMoves("https://x")(rows, source)) == rows
        source.session.get.assert_not_called()


class TestPreprocessors:
    """Shared preprocessors, tested directly on synthetic records."""

    def test_date_fields_expands_one_record_per_field(self):
        from waste_collection_schedule import preprocessors

        preprocess = preprocessors.DateFields(
            fields={
                "garbage_next_pickup_date": "Garbage",
                "recycling_next_pickup_date": "Recycling",
            },
            parse_date=lambda value: (
                datetime.date.fromisoformat(value) if value else None
            ),
        )
        records = [
            {
                "garbage_next_pickup_date": "2026-01-06",
                "recycling_next_pickup_date": "2026-01-08",
            }
        ]
        # Rows come out in `fields` order, labelled by the round not the field.
        assert list(preprocess(records)) == [
            (datetime.date(2026, 1, 6), "Garbage"),
            (datetime.date(2026, 1, 8), "Recycling"),
        ]

    def test_date_fields_drops_a_missing_or_unreadable_field(self):
        from waste_collection_schedule import preprocessors

        seen = []

        def parse_date(value):
            seen.append(value)
            return datetime.date(2026, 1, 6) if value == "good" else None

        preprocess = preprocessors.DateFields(
            fields={"a": "Garbage", "b": "Recycling", "c": "Garden"},
            parse_date=parse_date,
        )
        # "b" holds text with no date in it; "c" is not in the record at all.
        records = [{"a": "good", "b": "no pickup scheduled"}]
        assert list(preprocess(records)) == [(datetime.date(2026, 1, 6), "Garbage")]
        assert seen == ["good", "no pickup scheduled", ""]


class TestAchieveFormsKeepToday:
    """Opt-in last-date handling on AchieveFormsDynamicRowsPreprocessor."""

    _PATTERN = r"^(.+?)(?:NextDate|LastDateRaw)$"

    def _preprocess(self, **kwargs):
        from waste_collection_schedule import date_parsers
        from waste_collection_schedule.service.AchieveForms import (
            AchieveFormsDynamicRowsPreprocessor,
        )

        return AchieveFormsDynamicRowsPreprocessor(
            self._PATTERN,
            parse_date=date_parsers.auto,
            **kwargs,
        )

    @freeze_time("2026-11-04")
    def test_keeps_last_date_when_it_is_today(self):
        rows = {
            "0": {
                "RefuseNextDate": "2026-11-18",
                "RefuseLastDateRaw": "2026-11-04T06:00:00+00:00",
                "RecyclingNextDate": "2026-11-11",
                "RecyclingLastDateRaw": "2026-10-28T06:00:00+00:00",
            }
        }
        assert list(self._preprocess(keep_today=("LastDateRaw", "NextDate"))(rows)) == [
            (datetime.date(2026, 11, 18), "Refuse"),
            (datetime.date(2026, 11, 4), "Refuse"),
            (datetime.date(2026, 11, 11), "Recycling"),
        ]

    @freeze_time("2026-11-04")
    def test_skips_last_date_when_next_date_is_already_today(self):
        rows = {
            "0": {
                "RefuseNextDate": "2026-11-04",
                "RefuseLastDateRaw": "2026-11-04T06:00:00+00:00",
            }
        }
        assert list(self._preprocess(keep_today=("LastDateRaw", "NextDate"))(rows)) == [
            (datetime.date(2026, 11, 4), "Refuse"),
        ]

    @freeze_time("2026-11-04")
    def test_ignores_a_past_last_date(self):
        rows = {
            "0": {
                "RefuseNextDate": "2026-11-18",
                "RefuseLastDateRaw": "2026-10-28T06:00:00+00:00",
            }
        }
        assert list(self._preprocess(keep_today=("LastDateRaw", "NextDate"))(rows)) == [
            (datetime.date(2026, 11, 18), "Refuse"),
        ]

    @freeze_time("2026-11-04")
    def test_option_off_leaves_past_last_dates_unchanged(self):
        rows = {
            "0": {
                "RefuseNextDate": "2026-11-18",
                "RefuseLastDateRaw": "2026-10-28T06:00:00+00:00",
            }
        }
        assert list(self._preprocess()(rows)) == [
            (datetime.date(2026, 11, 18), "Refuse"),
            (datetime.date(2026, 10, 28), "Refuse"),
        ]


class TestPipelineContext:
    """Parser/preprocessor receive the source; source exposes a lazy session."""

    def test_parse_receives_source(self):
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        seen = {}

        class Src(BaseSource):
            def __init__(self):
                super().__init__()

            def retrieve(self, source):
                return "raw"

            def parse(self, raw, source):
                # The parser can read params off the source it is handed.
                seen["got_source"] = source is self
                return [raw]

            def classify(self, record):
                return Collection(
                    date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE
                )

        Src().fetch()
        assert seen["got_source"] is True

    def test_preprocessor_receives_source(self):
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        seen = {}

        class Src(BaseSource):
            def __init__(self):
                super().__init__(town="x")

            def retrieve(self, source):
                return ["a"]

            def parse(self, raw, source):
                return raw

            def preprocess(self, records, source):
                seen["town"] = source.params.get("town")
                return records

            def classify(self, record):
                return Collection(
                    date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE
                )

        Src().fetch()
        assert seen["town"] == "x"

    def test_session_is_lazy_and_cached(self):
        from waste_collection_schedule.base_source import BaseSource

        class Src(BaseSource):
            def __init__(self):
                super().__init__()

        src = Src()
        assert src._session is None
        sentinel = object()
        with patch("curl_cffi.requests.Session", return_value=sentinel) as session_cls:
            first = src.session
            second = src.session
        assert first is sentinel
        assert second is sentinel
        session_cls.assert_called_once()  # created once, then cached


class TestRiSKommunalComponents:
    """RiSKommunal contributes a lazy paginating Retriever and a config-aware Parser."""

    _PAGE0 = (
        '<table class="ris_table">'
        "<tr><td>01.07.2026</td><td><a>Restmüll</a></td></tr>"
        "<tr><td>02.07.2026</td><td><a>Bioabfall</a></td></tr>"
        "</table>"
    )
    _EMPTY = "<html><body>no calendar</body></html>"

    def _response(self, text):
        resp = MagicMock()
        resp.text = text
        resp.apparent_encoding = "utf-8"
        resp.raise_for_status.return_value = None
        return resp

    def test_retriever_pages_are_lazy(self):
        """Retriever yields raw pages; only those the parser pulls get fetched."""
        from waste_collection_schedule.service import RiSKommunalAT as R

        calls = {"n": 0}
        outer = self

        class FakeSession:
            def get(self, url, params=None, headers=None, timeout=None):
                calls["n"] += 1
                page = (params or {}).get("page", 0)
                return outer._response(outer._PAGE0 if page == 0 else outer._EMPTY)

        source = MagicMock()
        source.params = {}
        retriever = R.RiSKommunalRetriever(
            base_url="https://example.at", query_params={"x": "1"}
        )
        parser = R.RiSKommunalParser()
        with patch.object(R.requests, "Session", return_value=FakeSession()):
            rows = list(parser(retriever(source), source))

        # page 0 (rows) + page 1 (empty -> stop). Pages 2..49 never fetched.
        assert calls["n"] == 2
        assert [t for _, t in rows] == ["Restmüll", "Bioabfall"]

    def test_reithia_at_cleaner_strips_waste_suffixes(self):
        from waste_collection_schedule.source import reithia_at

        assert reithia_at._clean_type("Restmüll 14tägig") == "Restmüll"
        assert reithia_at._clean_type("Restmüll + Reither Kogel") == "Restmüll"
        assert (
            reithia_at._clean_type("Problemstoffsammlung am Recyclinghof")
            == "Problemstoffsammlung"
        )

    def test_parser_filters_by_zone_from_params(self):
        from waste_collection_schedule.service import RiSKommunalAT as R

        page = (
            '<table class="ris_table">'
            "<tr><td>10.07.2026</td><td><a>Restmüll</a></td><td>Zone A</td></tr>"
            "<tr><td>11.07.2026</td><td><a>Restmüll</a></td><td>Zone B</td></tr>"
            "<tr><td>12.07.2026</td><td><a>Bioabfall</a></td><td>Gemeinde Alle</td></tr>"
            "</table>"
        )
        source = MagicMock()
        source.params = {"zone": "Zone A"}
        parser = R.RiSKommunalParser(zone_param="zone")
        rows = list(parser([page, self._EMPTY], source))
        days = {d.isoformat() for d, _ in rows}
        assert "2026-07-10" in days  # Zone A kept
        assert "2026-07-12" in days  # "Gemeinde Alle" always kept
        assert "2026-07-11" not in days  # Zone B filtered out

    def test_parser_unset_zone_keeps_only_the_declared_zones(self):
        """An unset zone means every declared zone, not every row (#7144).

        The third column names the calendar a row belongs to, and an install
        files its non-waste calendars there too: Felixdorf's legal-advice slots
        sit under Kalendertyp="Rechtsberatung" beside Rayon 1 and Rayon 2. So
        "no zone chosen" had been publishing legal advice as a bin collection.
        """
        from waste_collection_schedule.service import RiSKommunalAT as R

        page = (
            '<table class="ris_table">'
            "<tr><td>10.07.2026</td><td><a>Restmüll</a></td><td>Zone A</td></tr>"
            "<tr><td>11.07.2026</td><td><a>Restmüll</a></td><td>Zone B</td></tr>"
            "<tr><td>12.07.2026</td><td><a>Rechtsberatung</a></td>"
            "<td>Rechtsberatung</td></tr>"
            "</table>"
        )
        source = MagicMock()
        source.params = {"zone": None}

        undeclared = R.RiSKommunalParser(zone_param="zone")
        assert len(list(undeclared([page, self._EMPTY], source))) == 3

        declared = R.RiSKommunalParser(zone_param="zone", zones=["Zone A", "Zone B"])
        rows = list(declared([page, self._EMPTY], source))
        assert [t for _, t in rows] == ["Restmüll", "Restmüll"]

    def test_parser_reads_the_javascript_grid_rendering(self):
        """A third rendering, reached only when table and list find nothing.

        Asking an install for one calendar with ``typids`` can switch it from
        the server-rendered table to a Syncfusion scheduler whose appointments
        are embedded as ``ej.isJSON([...])``. Berndorf publishes its per-address
        waste rounds only that way, so before this the source fell back to the
        unfiltered table and merged four zones with fifteen wine taverns.
        """
        from waste_collection_schedule.service import RiSKommunalAT as R

        # 1785967200000 ms == 2026-08-05; 1786053600000 ms == 2026-08-06.
        page = (
            "<html><script>ej.isJSON(["
            '{"Subject":"<span class=\'fa fa-trash\'></span>'
            '<span> Abfuhrtermine Berndorf Biotonne</span>",'
            '"StartTime":"/Date(1785967200000)/"},'
            '{"Subject":"<span> Abfuhrtermine Berndorf Restmüll</span>",'
            '"StartTime":"/Date(1786053600000)/"}'
            "])</script></html>"
        )
        source = MagicMock()
        source.params = {}
        rows = list(R.RiSKommunalParser()([page, self._PAGE0], source))

        assert rows == [
            (datetime.date(2026, 8, 5), "Abfuhrtermine Berndorf Biotonne"),
            (datetime.date(2026, 8, 6), "Abfuhrtermine Berndorf Restmüll"),
        ]

    def test_grid_is_only_consulted_when_the_others_find_nothing(self):
        """So adding it cannot change a source that already worked."""
        from waste_collection_schedule.service import RiSKommunalAT as R

        page = self._PAGE0 + (
            '<script>ej.isJSON([{"Subject":"<span>Ignored</span>",'
            '"StartTime":"/Date(1785967200000)/"}])</script>'
        )
        source = MagicMock()
        source.params = {}
        rows = list(R.RiSKommunalParser()([page, self._EMPTY], source))
        assert [t for _, t in rows] == ["Restmüll", "Bioabfall"]

    def test_list_item_type_reads_the_last_span_not_the_first(self):
        """The category is the last annotation; an earlier one is free text.

        Gössendorf renders ``<a>Sperrmüll S1</a><span> (Sperrmüll S1: 8 - 13
        Uhr; ...)</span><span> (Sperrmüll S1)</span>``, so reading the first
        span made the opening hours the waste type. Items with a single span,
        which is every other list install, are unaffected.
        """
        from bs4 import BeautifulSoup
        from waste_collection_schedule.service import RiSKommunalAT as R

        two = BeautifulSoup(
            "<li><a>Sperrmüll S1</a><span> (Sperrmüll S1: 8 - 13 Uhr)</span>"
            "<span> (Sperrmüll S1)</span></li>",
            "html.parser",
        ).find("li")
        one = BeautifulSoup(
            "<li><a>Biomüll</a><span> (Biomüll)</span></li>", "html.parser"
        ).find("li")

        assert R.RiSKommunalSource._list_item_type(two) == "Sperrmüll S1"
        assert R.RiSKommunalSource._list_item_type(one) == "Biomüll"

    def test_retriever_lookahead_days_sets_vdatum_and_bdatum(self):
        """lookahead_days adds a dynamically computed vdatum/bdatum window."""
        from waste_collection_schedule.service import RiSKommunalAT as R

        outer = self
        captured: dict = {}

        class FakeSession:
            def get(self, url, params=None, headers=None, timeout=None):
                captured.update(params or {})
                return outer._response(outer._EMPTY)

        source = MagicMock()
        source.params = {}
        retriever = R.RiSKommunalRetriever(
            base_url="https://example.at",
            query_params={},
            lookahead_days=30,
            max_pages=1,
        )
        with patch.object(R.requests, "Session", return_value=FakeSession()):
            list(retriever(source))

        today = datetime.date.today()
        assert captured["vdatum"] == today.strftime("%d.%m.%Y")
        expected_bdatum = today + datetime.timedelta(days=30)
        assert captured["bdatum"] == expected_bdatum.strftime("%d.%m.%Y")

    def test_retriever_default_omits_vdatum_and_bdatum(self):
        """Default (lookahead_days=None) preserves current behaviour exactly."""
        from waste_collection_schedule.service import RiSKommunalAT as R

        outer = self
        captured: dict = {}

        class FakeSession:
            def get(self, url, params=None, headers=None, timeout=None):
                captured.update(params or {})
                return outer._response(outer._EMPTY)

        source = MagicMock()
        source.params = {}
        retriever = R.RiSKommunalRetriever(
            base_url="https://example.at", query_params={}, max_pages=1
        )
        with patch.object(R.requests, "Session", return_value=FakeSession()):
            list(retriever(source))

        assert "vdatum" not in captured
        assert "bdatum" not in captured

    def test_parser_paginate_list_keeps_paging(self):
        """paginate_list=True pages through list-style renderings across pages."""
        from waste_collection_schedule.service import RiSKommunalAT as R

        div_id = R._LIST_DIV_ID
        page1 = (
            f'<div id="{div_id}">'
            "<h2>01.07.2026</h2><ul><li><span>Restmüll</span></li></ul>"
            "</div>"
        )
        page2 = (
            f'<div id="{div_id}">'
            "<h2>08.07.2026</h2><ul><li><span>Bioabfall</span></li></ul>"
            "</div>"
        )
        source = MagicMock()
        source.params = {}
        parser = R.RiSKommunalParser(paginate_list=True)
        rows = list(parser([page1, page2, self._EMPTY], source))
        days = {d.isoformat() for d, _ in rows}
        assert days == {"2026-07-01", "2026-07-08"}

    def test_parser_default_stops_after_first_list_page(self):
        """Default behaviour (paginate_list=False) still stops after page one."""
        from waste_collection_schedule.service import RiSKommunalAT as R

        div_id = R._LIST_DIV_ID
        page1 = (
            f'<div id="{div_id}">'
            "<h2>01.07.2026</h2><ul><li><span>Restmüll</span></li></ul>"
            "</div>"
        )
        page2 = (
            f'<div id="{div_id}">'
            "<h2>08.07.2026</h2><ul><li><span>Bioabfall</span></li></ul>"
            "</div>"
        )
        source = MagicMock()
        source.params = {}
        parser = R.RiSKommunalParser()
        rows = list(parser([page1, page2, self._EMPTY], source))
        days = {d.isoformat() for d, _ in rows}
        assert days == {"2026-07-01"}  # second page never consumed

    def test_parser_lookahead_days_drops_rows_past_window_and_stops(self):
        """lookahead_days filters rows past the window even when the server
        doesn't honour bdatum as a hard filter (observed live for Saalfelden:
        the server kept returning rows years past the requested window)."""
        from waste_collection_schedule.service import RiSKommunalAT as R

        today = datetime.date.today()
        in_window = (today + datetime.timedelta(days=10)).strftime("%d.%m.%Y")
        past_window = (today + datetime.timedelta(days=400)).strftime("%d.%m.%Y")
        page = (
            '<table class="ris_table">'
            f"<tr><td>{in_window}</td><td><a>Restmüll</a></td></tr>"
            f"<tr><td>{past_window}</td><td><a>Bioabfall</a></td></tr>"
            "</table>"
        )
        source = MagicMock()
        source.params = {}
        parser = R.RiSKommunalParser(lookahead_days=365)
        # A second page proves pagination stopped: it must remain unconsumed
        # once the first page's last row runs past the window.
        pages = iter([page, self._EMPTY])
        rows = list(parser(pages, source))
        assert [t for _, t in rows] == ["Restmüll"]
        assert next(pages) == self._EMPTY  # second page was never pulled


class TestAbfallnaviComponents:
    """AbfallnaviDe (regio iT): multi-request retriever + cross-referencing parser."""

    # Canned regio iT REST responses keyed by request path.
    _RESPONSES: ClassVar[dict] = {
        "orte": [{"id": 1, "name": "Aachen"}],
        "orte/1/strassen": [{"id": 10, "name": "Abteiplatz"}],
        "strassen/10": {"hausNrList": [{"id": 100, "nr": "7"}]},
        "fraktionen": [
            {"id": 5, "name": "Restmüll"},
            {"id": 6, "name": "Bioabfall"},
        ],
        "hausnummern/100/termine": [
            {"datum": "2026-07-01", "bezirk": {"fraktionId": 5}},
            {"datum": "2026-07-02", "bezirk": {"fraktionId": 6}},
        ],
    }

    def _patched_client(self):
        from waste_collection_schedule.service import AbfallnaviDe as M

        responses = self._RESPONSES

        def fake_fetch_json(self, path, params=None):
            return responses[path]

        return patch.object(M.AbfallnaviDe, "_fetch_json", fake_fetch_json)

    def test_retriever_bundles_raw_termine_and_fraktionen(self):
        from waste_collection_schedule.service import AbfallnaviDe as M

        source = MagicMock()
        source.params = {
            "service": "aachen",
            "ort": "Aachen",
            "strasse": "Abteiplatz",
            "hausnummer": "7",
        }
        retriever = M.AbfallnaviRetriever(
            service="service", city="ort", street="strasse", house_number="hausnummer"
        )
        with self._patched_client():
            raw = retriever(source)
        assert set(raw) == {"termine", "fraktionen"}
        assert raw["fraktionen"] == {5: "Restmüll", 6: "Bioabfall"}
        assert len(raw["termine"]) == 2

    def test_retriever_uses_a_pinned_service_id(self):
        # A source bound to one service (tonnenticker_pro_de) pins it on the
        # retriever instead of declaring a service field the user never sees.
        from waste_collection_schedule.service import AbfallnaviDe as M

        seen = []
        original_init = M.AbfallnaviDe.__init__

        def spy_init(self, service_domain, *args, **kwargs):
            seen.append(service_domain)
            original_init(self, service_domain, *args, **kwargs)

        source = MagicMock()
        source.params = {"city": "Aachen", "street": "Abteiplatz", "house_number": "7"}
        retriever = M.AbfallnaviRetriever(service_id="krwaf")
        with self._patched_client(), patch.object(M.AbfallnaviDe, "__init__", spy_init):
            raw = retriever(source)
        assert seen == ["krwaf"]
        assert len(raw["termine"]) == 2

    def test_parser_cross_references_without_io(self):
        from waste_collection_schedule.service import AbfallnaviDe as M

        raw = {
            "fraktionen": {5: "Restmüll", 6: "Bioabfall"},
            "termine": [
                {"datum": "2026-07-01", "bezirk": {"fraktionId": 5}},
                {"datum": "2026-07-02", "bezirk": {"fraktionId": 6}},
            ],
        }
        # Standalone, no retriever / no network.
        rows = M.AbfallnaviParser()(raw)
        assert rows == [
            (datetime.date(2026, 7, 1), "Restmüll"),
            (datetime.date(2026, 7, 2), "Bioabfall"),
        ]

    def test_end_to_end_through_basesource(self):
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.service.AbfallnaviDe import (
            AbfallnaviParser,
            AbfallnaviRetriever,
        )
        from waste_collection_schedule.transformers import ICSTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE, ORGANIC

        class Src(BaseSource):
            retrieve = AbfallnaviRetriever(
                service="service",
                city="ort",
                street="strasse",
                house_number="hausnummer",
            )
            parse = AbfallnaviParser()
            transform = ICSTransformer(
                type_value_map={"Restmüll": GENERAL_WASTE, "Bioabfall": ORGANIC}
            )

            def __init__(self):
                super().__init__(
                    service="aachen", ort="Aachen", strasse="Abteiplatz", hausnummer="7"
                )

        with self._patched_client():
            cols = Src().fetch()
        by_date = {c.date.isoformat(): c.waste_type.id for c in cols}
        assert by_date == {"2026-07-01": "general_waste", "2026-07-02": "organic"}


class TestIntraMapsComponents:
    """IntraMaps: stateful-session retriever + panel parser, kept separate."""

    _RESPONSE: ClassVar[dict] = {
        "infoPanels": {
            "info1": {
                "feature": {
                    "fields": [
                        {
                            "value": {
                                "column": "Rubbish_Collection_Day",
                                "value": "Every Friday",
                            }
                        },
                        {
                            "value": {
                                "column": "Recycle_Collection",
                                "value": "Friday This Week",
                            }
                        },
                        {"value": {"column": "ignored", "value": "x"}},
                    ]
                }
            }
        }
    }

    def _fake_client(self, response=None, error=None):
        resp = self._RESPONSE if response is None else response

        class FakeClient:
            def __init__(self, cfg):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def select_address(self, address, suburb=None):
                if error is not None:
                    raise error
                return {"status": "success", "response": resp}

        return FakeClient

    def test_retriever_runs_handshake_and_returns_raw_panels(self):
        from waste_collection_schedule.service import IntraMaps

        source = MagicMock()
        source.params = {"address": "1 Test St"}
        retriever = IntraMaps.IntraMapsRetriever(
            IntraMaps.MapsClientConfig(base_url="https://x"), address="address"
        )
        with patch.object(IntraMaps, "MapsClient", self._fake_client()):
            raw = retriever(source)
        assert "infoPanels" in raw

    def test_retriever_maps_search_error_to_source_argument(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound
        from waste_collection_schedule.service import IntraMaps

        source = MagicMock()
        source.params = {"address": "nowhere"}
        retriever = IntraMaps.IntraMapsRetriever(
            IntraMaps.MapsClientConfig(base_url="https://x"), address="address"
        )
        err = IntraMaps.IntraMapsSearchError("no match")
        with patch.object(IntraMaps, "MapsClient", self._fake_client(error=err)):
            with pytest.raises(SourceArgumentNotFound):
                retriever(source)

    def test_panel_parser_extracts_column_value_records(self):
        from waste_collection_schedule.service import IntraMaps

        records = IntraMaps.IntraMapsPanelParser()(self._RESPONSE)
        assert {"column": "Rubbish_Collection_Day", "value": "Every Friday"} in records
        assert len(records) == 3

    def test_end_to_end_kwinana_projects_schedule(self):
        from waste_collection_schedule.service import IntraMaps
        from waste_collection_schedule.source import kwinana_wa_gov_au as K

        with patch.object(IntraMaps, "MapsClient", self._fake_client()):
            cols = K.Source(address="1 Chisham Avenue KWINANA TOWN CENTRE").fetch()

        types = {c.waste_type.id for c in cols}
        # weekly general waste (26) + fortnightly recycling (13); "ignored" dropped
        assert types == {"general_waste", "recyclables"}
        assert len(cols) == 26 + 13


class TestRecurrence:
    """Core recurrence helpers shared by projection-based sources/services."""

    def test_recurring_steps_by_delta(self):
        from waste_collection_schedule import recurrence

        dates = recurrence.recurring(datetime.date(2026, 1, 1), recurrence.WEEKLY, 3)
        assert dates == [
            datetime.date(2026, 1, 1),
            datetime.date(2026, 1, 8),
            datetime.date(2026, 1, 15),
        ]

    def test_recurring_from_anchor_rolls_forward(self):
        from waste_collection_schedule import recurrence

        anchor = datetime.date(2020, 1, 6)  # long in the past
        after = datetime.date(2026, 1, 1)
        dates = recurrence.recurring_from_anchor(
            anchor, recurrence.FORTNIGHTLY, 2, after=after
        )
        assert len(dates) == 2
        assert dates[0] >= after
        assert dates[0] - recurrence.FORTNIGHTLY < after  # first on/after `after`
        assert (dates[0] - anchor).days % 14 == 0  # still on the anchor's cycle
        assert dates[1] - dates[0] == recurrence.FORTNIGHTLY

    def test_next_weekday(self):
        from waste_collection_schedule import recurrence

        result = recurrence.next_weekday(4, on_or_after=datetime.date(2026, 6, 15))
        assert result.weekday() == 4
        assert result >= datetime.date(2026, 6, 15)
        assert (result - datetime.date(2026, 6, 15)).days < 7

    def test_most_recent_weekday(self):
        from waste_collection_schedule import recurrence

        result = recurrence.most_recent_weekday(
            0, on_or_before=datetime.date(2026, 6, 17)
        )
        assert result.weekday() == 0
        assert result <= datetime.date(2026, 6, 17)
        assert (datetime.date(2026, 6, 17) - result).days < 7

    def test_recurring_within_aligns_and_clips(self):
        from waste_collection_schedule import recurrence

        # Phase fixed to a Wednesday outside the window; weekly within October.
        start = datetime.date(2026, 1, 7)  # a Wednesday, well before the window
        dates = recurrence.recurring_within(
            start,
            recurrence.WEEKLY,
            not_before=datetime.date(2026, 10, 1),
            until=datetime.date(2026, 10, 31),
        )
        assert dates == [
            datetime.date(2026, 10, 7),
            datetime.date(2026, 10, 14),
            datetime.date(2026, 10, 21),
            datetime.date(2026, 10, 28),
        ]
        assert all(d.weekday() == 2 for d in dates)  # still Wednesdays

    def test_recurring_within_keeps_fortnightly_phase(self):
        from waste_collection_schedule import recurrence

        # Anchor pins which fortnight; only the in-window occurrences come back.
        anchor = datetime.date(2026, 5, 2)  # a Saturday
        dates = recurrence.recurring_within(
            anchor,
            recurrence.FORTNIGHTLY,
            not_before=datetime.date(2026, 6, 1),
            until=datetime.date(2026, 7, 31),
        )
        assert dates and all(d.weekday() == 5 for d in dates)
        assert all((d - anchor).days % 14 == 0 for d in dates)  # same fortnight cycle
        assert dates[0] >= datetime.date(2026, 6, 1)
        assert dates[0] - recurrence.FORTNIGHTLY < datetime.date(2026, 6, 1)

    def test_weekday_month_names_multilingual(self):
        from waste_collection_schedule import recurrence

        # Names we previously hand-maintained still resolve...
        assert recurrence.month("january") == 1
        assert recurrence.month("märz") == 3 and recurrence.month("maerz") == 3
        assert recurrence.month("février") == 2 and recurrence.month("fevrier") == 2
        # Polish genitive (format) and nominative (stand-alone) both resolve.
        assert recurrence.month("stycznia") == 1 and recurrence.month("styczeń") == 1
        assert recurrence.weekday("poniedziałek") == 0
        # ...and languages we never hand-added now come from Babel for free.
        assert recurrence.month("enero") == 1  # Spanish
        assert recurrence.month("dezembro") == 12  # Portuguese
        assert recurrence.weekday("maandag") == 0  # Dutch
        assert recurrence.weekday("torsdag") == 3  # Swedish/Danish Thursday
        # Japanese: the wide name and the single-kanji abbreviation both resolve.
        assert recurrence.weekday("火曜日") == 1 and recurrence.weekday("火") == 1
        assert recurrence.weekday("日") == 6
        assert recurrence.month("12月") == 12
        # Austrian German January.
        assert recurrence.month("Jänner") == 1 and recurrence.month("jaenner") == 1
        # Unknown input is still a clean miss.
        assert recurrence.month("not-a-month") is None

    def test_locale_scoped_abbreviations(self):
        from waste_collection_schedule import recurrence

        # Abbreviations resolve only inside one language...
        assert recurrence.month("Mär", "de", abbreviated=True) == 3
        assert recurrence.month("Okt.", "de", abbreviated=True) == 10
        assert recurrence.month("SEPT", "de", abbreviated=True) == 9
        assert recurrence.month("Juni", "de", abbreviated=True) == 6  # wide too
        assert recurrence.weekday("Mo", "de", abbreviated=True) == 0
        assert recurrence.weekday("So.", "de", abbreviated=True) == 6
        assert recurrence.weekday("mar", "fr", abbreviated=True) == 1
        assert recurrence.month("mar", "pl", abbreviated=True) == 3
        # ...never globally, where "mar" would be both Tuesday and March.
        assert recurrence.month("mär") is None and recurrence.weekday("mo") is None
        with pytest.raises(ValueError):
            recurrence.month("Mär", abbreviated=True)
        # A locale alone scopes the wide names to that language.
        assert recurrence.month("März", "de") == 3
        assert recurrence.month("Mär", "de") is None
        assert recurrence.month("enero", "de") is None
        assert recurrence.month("januarja", "sl") == 1  # extra inflected form

    def test_month_and_weekday_names(self):
        from waste_collection_schedule import recurrence

        assert recurrence.month_names("de", abbreviated=True) == (
            "Jan", "Feb", "Mär", "Apr", "Mai", "Jun",
            "Jul", "Aug", "Sep", "Okt", "Nov", "Dez",
        )  # fmt: skip
        assert recurrence.month_names("de")[2] == "März"
        assert recurrence.weekday_names("de") == (
            "Montag", "Dienstag", "Mittwoch", "Donnerstag",
            "Freitag", "Samstag", "Sonntag",
        )  # fmt: skip
        assert recurrence.weekday_names("de", abbreviated=True) == (
            "Mo", "Di", "Mi", "Do", "Fr", "Sa", "So",
        )  # fmt: skip
        assert recurrence.weekday_names("fr", abbreviated=True) == (
            "lun", "mar", "mer", "jeu", "ven", "sam", "dim",
        )  # fmt: skip

    def test_roman_numerals_are_opt_in(self):
        from waste_collection_schedule import recurrence

        assert [recurrence.roman(t) for t in ("I", "iv", " XII ", "XIX", "MMXXVI")] == [
            1, 4, 12, 19, 2026,
        ]  # fmt: skip
        for text in ("", "IIII", "IIV", "VX", "IC", "12", "Rejon I"):
            assert recurrence.roman(text) is None, text
        assert [recurrence.to_roman(n) for n in (1, 4, 9, 14, 20, 1994)] == [
            "I", "IV", "IX", "XIV", "XX", "MCMXCIV",
        ]  # fmt: skip
        assert all(recurrence.roman(recurrence.to_roman(n)) == n for n in range(1, 400))
        with pytest.raises(ValueError):
            recurrence.to_roman(0)
        # month() never reads a Roman numeral unless asked to.
        assert recurrence.month("I") is None and recurrence.month("V") is None
        assert recurrence.month("XII", roman=True) == 12
        assert recurrence.month("xiii", roman=True) is None
        assert recurrence.month("maj", "pl", roman=True) == 5  # names still work

    def test_recurring_within_empty_window(self):
        from waste_collection_schedule import recurrence

        dates = recurrence.recurring_within(
            datetime.date(2026, 1, 7),
            recurrence.WEEKLY,
            not_before=datetime.date(2026, 3, 1),
            until=datetime.date(2026, 2, 1),  # until before not_before
        )
        assert dates == []

    def test_monthly_nth_weekday_first_occurrence_in_month(self):
        from waste_collection_schedule import recurrence

        # July 2026: Tuesdays fall on 7, 14, 21, 28 -> 2nd Tuesday is the 14th.
        result = recurrence.monthly_nth_weekday(
            1, 2, on_or_after=datetime.date(2026, 7, 1)
        )
        assert result == datetime.date(2026, 7, 14)

    def test_monthly_nth_weekday_rolls_to_next_month_when_passed(self):
        from waste_collection_schedule import recurrence

        # Asking on/after the 15th means July's 2nd Tuesday (14th) has passed.
        result = recurrence.monthly_nth_weekday(
            1, 2, on_or_after=datetime.date(2026, 7, 15)
        )
        assert result == datetime.date(2026, 8, 11)

    def test_monthly_nth_weekday_on_the_day_itself_is_inclusive(self):
        from waste_collection_schedule import recurrence

        result = recurrence.monthly_nth_weekday(
            1, 2, on_or_after=datetime.date(2026, 7, 14)
        )
        assert result == datetime.date(2026, 7, 14)

    def test_monthly_nth_weekday_last_occurrence(self):
        from waste_collection_schedule import recurrence

        # Memorial Day: last Monday in May 2026 is the 25th (not the 4th Monday).
        result = recurrence.monthly_nth_weekday(
            0, -1, on_or_after=datetime.date(2026, 5, 1)
        )
        assert result == datetime.date(2026, 5, 25)

    def test_monthly_nth_weekday_skips_a_month_without_a_fifth_occurrence(self):
        from waste_collection_schedule import recurrence

        # February 2026 (28 days, starts on a Sunday) has only four Mondays
        # (2, 9, 16, 23): no 5th Monday, so this must roll to the next month
        # that has one (March 2026: Mondays 2, 9, 16, 23, 30).
        result = recurrence.monthly_nth_weekday(
            0, 5, on_or_after=datetime.date(2026, 2, 1)
        )
        assert result == datetime.date(2026, 3, 30)

    def test_monthly_nth_weekday_invalid_n_raises(self):
        from waste_collection_schedule import recurrence

        with pytest.raises(ValueError):
            recurrence.monthly_nth_weekday(0, 0, on_or_after=datetime.date(2026, 1, 1))

    def test_monthly_nth_weekdays_returns_one_per_consecutive_month(self):
        from waste_collection_schedule import recurrence

        dates = recurrence.monthly_nth_weekdays(
            1, 2, 3, on_or_after=datetime.date(2026, 7, 1)
        )
        assert dates == [
            datetime.date(2026, 7, 14),
            datetime.date(2026, 8, 11),
            datetime.date(2026, 9, 8),
        ]
        assert all(d.weekday() == 1 for d in dates)

    def test_us_federal_holidays_matches_known_2026_dates(self):
        from waste_collection_schedule import recurrence

        days = recurrence.us_federal_holidays(2026)
        assert datetime.date(2026, 1, 1) in days  # New Year's Day
        assert datetime.date(2026, 1, 19) in days  # MLK Day (3rd Mon Jan)
        assert datetime.date(2026, 5, 25) in days  # Memorial Day (last Mon May)
        assert datetime.date(2026, 9, 7) in days  # Labor Day (1st Mon Sep)
        assert datetime.date(2026, 10, 12) in days  # Columbus Day (2nd Mon Oct)
        assert datetime.date(2026, 11, 26) in days  # Thanksgiving (4th Thu Nov)

    def test_us_federal_holidays_observed_shift_for_weekend_dates(self):
        from waste_collection_schedule import recurrence

        # July 4 2026 falls on a Saturday; observed=True (default) also
        # yields the Friday-before as a no-collection day.
        with_observed = recurrence.us_federal_holidays(2026)
        assert datetime.date(2026, 7, 3) in with_observed
        assert datetime.date(2026, 7, 4) in with_observed

        without_observed = recurrence.us_federal_holidays(2026, observed=False)
        assert datetime.date(2026, 7, 3) not in without_observed
        assert datetime.date(2026, 7, 4) in without_observed

    def test_us_federal_holidays_subdiv_changes_the_calendar(self):
        from waste_collection_schedule import recurrence

        # Tennessee's calendar adds Good Friday and drops Columbus Day.
        tn = recurrence.us_federal_holidays(2026, subdiv="TN")
        assert datetime.date(2026, 4, 3) in tn  # Good Friday 2026
        assert datetime.date(2026, 10, 12) not in tn  # no Columbus Day

        default = recurrence.us_federal_holidays(2026)
        assert datetime.date(2026, 4, 3) not in default
        assert datetime.date(2026, 10, 12) in default

    def test_us_federal_holidays_accepts_a_year_range(self):
        from waste_collection_schedule import recurrence

        days = recurrence.us_federal_holidays(range(2026, 2028))
        assert datetime.date(2026, 12, 25) in days
        assert datetime.date(2027, 12, 25) in days


class TestPdfImageCalendarBoxMapping:
    """Grid box -> (year, month) mapping incl. financial-year calendars (Gap 4)."""

    def test_jan_dec_calendar(self):
        from waste_collection_schedule.service.PdfImageCalendar import box_year_month

        # start_month=1: box i is month i+1 of the base year, no rollover.
        assert box_year_month(2026, 1, 0) == (2026, 1)
        assert box_year_month(2026, 1, 11) == (2026, 12)

    def test_financial_year_calendar_rolls_over(self):
        from waste_collection_schedule.service.PdfImageCalendar import box_year_month

        # start_month=7 (Jul-Jun): Jul..Dec stay in base year, Jan..Jun roll over.
        assert box_year_month(2025, 7, 0) == (2025, 7)
        assert box_year_month(2025, 7, 5) == (2025, 12)
        assert box_year_month(2025, 7, 6) == (2026, 1)
        assert box_year_month(2025, 7, 11) == (2026, 6)


class TestResponseShape:
    """Typed response-shape validation (logs + raises on a provider change)."""

    def _shape(self):
        from typing import TypedDict

        class Field(TypedDict):
            name: str
            value: str

        return list[list[Field]]

    def test_matching_shape_passes_through(self):
        from waste_collection_schedule import response_shape

        data = [[{"name": "type", "value": "Red"}]]
        assert response_shape.validate(data, self._shape(), source_name="x") is data

    def test_wrong_container_raises(self):
        from waste_collection_schedule import response_shape

        with pytest.raises(response_shape.ResponseShapeError):
            response_shape.validate({"error": "moved"}, self._shape(), source_name="x")

    def test_missing_required_key_raises(self):
        from waste_collection_schedule import response_shape

        with pytest.raises(response_shape.ResponseShapeError):
            response_shape.validate(
                [[{"name": "type"}]], self._shape(), source_name="x"
            )

    def test_extra_keys_are_tolerated(self):
        from waste_collection_schedule import response_shape

        data = [[{"name": "type", "value": "Red", "caption": "type"}]]
        # An added key is not a breaking change, so validation passes.
        assert response_shape.validate(data, self._shape(), source_name="x") is data

    def _union_shape(self):
        from typing import TypedDict

        class Item(TypedDict):
            color: str | None

        return list[Item]

    def test_pep604_union_rejects_a_wrong_type(self):
        from waste_collection_schedule import response_shape

        # ``str | None`` is a types.UnionType, which used to skip the check.
        with pytest.raises(response_shape.ResponseShapeError, match=r"\$\[1\]\.color"):
            response_shape.validate(
                [{"color": None}, {"color": 2}], self._union_shape()
            )

    def test_pep604_union_accepts_its_members(self):
        from waste_collection_schedule import response_shape

        data = [{"color": "green"}, {"color": None}]
        assert response_shape.validate(data, self._union_shape()) is data


class TestToolkitParsers:
    """Phase-2 parser/param additions: CSV, XML, api_key."""

    class _Resp:
        def __init__(self, text):
            self.text = text
            self.content = text.encode("utf-8")

    def test_csv_parser_rows_and_shape(self):
        from waste_collection_schedule import parsers
        from waste_collection_schedule.response_shape import ResponseShapeError

        resp = self._Resp("date,type\n2026-06-24,Red\n2026-07-01,Yellow\n")
        rows = parsers.CsvParser(require=["date", "type"])(resp)
        assert rows == [
            {"date": "2026-06-24", "type": "Red"},
            {"date": "2026-07-01", "type": "Yellow"},
        ]
        with pytest.raises(ResponseShapeError):
            parsers.CsvParser(require=["date", "bin"])(self._Resp("date,type\nx,y\n"))

    @staticmethod
    def _xlsx(sheet_rows: str, *, date1904: bool = False) -> bytes:
        """A minimal one-sheet workbook; style 1 is a custom date format."""
        import io
        import zipfile

        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        rel_ns = (
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships"'
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "xl/workbook.xml",
                f"<workbook {ns} {rel_ns}>"
                f'<workbookPr date1904="{int(date1904)}"/>'
                '<sheets><sheet name="Plan" sheetId="1" r:id="rId1"/></sheets>'
                "</workbook>",
            )
            archive.writestr(
                "xl/_rels/workbook.xml.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
                '2006/relationships"><Relationship Id="rId1" '
                'Target="worksheets/sheet1.xml"/></Relationships>',
            )
            archive.writestr(
                "xl/sharedStrings.xml",
                f"<sst {ns}><si><t>Restmüll</t></si>"
                "<si><r><t>Gelber </t></r><r><t>Sack</t></r></si></sst>",
            )
            archive.writestr(
                "xl/styles.xml",
                f"<styleSheet {ns}><numFmts>"
                '<numFmt numFmtId="164" formatCode="[$-C07]ddd\\,\\ dd/\\ mm;@"/>'
                '</numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="164"/>'
                "</cellXfs></styleSheet>",
            )
            archive.writestr(
                "xl/worksheets/sheet1.xml",
                f"<worksheet {ns}><sheetData>{sheet_rows}</sheetData></worksheet>",
            )
        return buffer.getvalue()

    def test_xlsx_parser_reads_a_grid_with_dates(self):
        import datetime

        from waste_collection_schedule import parsers

        resp = self._Resp("")
        resp.content = self._xlsx(
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c>'
            "</row>"
            '<row r="3"><c r="A3" s="1"><v>46029</v></c><c r="B3"><v>7</v></c>'
            '<c r="C3" t="inlineStr"><is><t>Mo, 13.04.</t></is></c></row>'
        )
        assert parsers.XlsxParser()(resp) == [
            ["Restmüll", None, "Gelber Sack"],
            [None, None, None],
            [datetime.date(2026, 1, 7), 7, "Mo, 13.04."],
        ]
        assert parsers.XlsxParser(dates=False)(resp)[2][0] == 46029
        assert parsers.XlsxParser("Plan")(resp)[0][0] == "Restmüll"

    def test_xlsx_parser_read_returns_the_sheet_name_and_takes_bytes(self):
        from waste_collection_schedule import parsers

        content = self._xlsx('<row r="1"><c r="B1"><v>7</v></c></row>')
        resp = self._Resp("")
        resp.content = content
        sheet = parsers.XlsxParser().read(resp)
        assert sheet == parsers.XlsxSheet("Plan", [[None, 7]])
        assert sheet.name == "Plan"
        assert parsers.XlsxParser().read(content) == sheet
        assert parsers.XlsxParser()(resp) == sheet.rows
        assert parsers.XlsxParser().read(self._xlsx("")) == ("Plan", [])

    def test_xlsx_parser_honours_the_1904_date_system(self):
        import datetime

        from waste_collection_schedule import parsers

        resp = self._Resp("")
        resp.content = self._xlsx(
            '<row r="1"><c r="A1" s="1"><v>44567</v></c></row>', date1904=True
        )
        assert parsers.XlsxParser()(resp) == [[datetime.date(2026, 1, 7)]]

    def test_xlsx_parser_rejects_a_non_workbook(self):
        from waste_collection_schedule import parsers
        from waste_collection_schedule.response_shape import ResponseShapeError

        with pytest.raises(ResponseShapeError):
            parsers.XlsxParser()(self._Resp("<html>moved</html>"))
        resp = self._Resp("")
        resp.content = self._xlsx("")
        with pytest.raises(ResponseShapeError):
            parsers.XlsxParser(sheet=3)(resp)

    def test_xlsx_date_format_detection(self):
        from waste_collection_schedule.parsers import _xlsx_is_date_format

        assert _xlsx_is_date_format("dd/mm/yyyy")
        assert _xlsx_is_date_format("[$-C07]ddd\\,\\ dd/\\ mm;@")
        assert not _xlsx_is_date_format("0.00")
        assert not _xlsx_is_date_format('"days" 0')
        assert not _xlsx_is_date_format("[h]:mm:ss")

    def test_xml_parser_selects_and_shape(self):
        from waste_collection_schedule import parsers
        from waste_collection_schedule.response_shape import ResponseShapeError

        xml = "<root><event><d>1</d></event><event><d>2</d></event></root>"
        assert len(parsers.XmlParser("event", min_nodes=1)(self._Resp(xml))) == 2
        with pytest.raises(ResponseShapeError):
            parsers.XmlParser("missing", min_nodes=1)(self._Resp(xml))

    def test_api_key_param(self):
        from waste_collection_schedule.config_params import api_key

        assert "api_key" in api_key().fields

    def test_html_parser_from_json_key(self):
        from waste_collection_schedule import parsers

        class _JsonResp:
            text = ""

            def json(self):
                return {"responseContent": "<article><h3>Rubbish</h3></article>"}

        elements = parsers.HtmlParser("article", from_json_key="responseContent")(
            _JsonResp()
        )
        assert len(elements) == 1
        assert elements[0].h3.string == "Rubbish"

    @pytest.mark.parametrize(
        "payload, key",
        [
            ({"html": "<article>Unexpected calendar</article>"}, "html"),
            ([{"html": "<article>Unexpected calendar</article>"}], (0, "html")),
        ],
    )
    def test_html_parser_checks_required_shape_in_json_markup(
        self, payload, key, caplog
    ):
        from waste_collection_schedule import parsers
        from waste_collection_schedule.response_shape import ResponseShapeError

        parser = parsers.HtmlParser("article", from_json_key=key, require=("h3",))
        with pytest.raises(ResponseShapeError, match="required element 'h3' not found"):
            parser(payload)
        assert "<article>Unexpected calendar</article>" in caplog.text

    def test_html_labelled_dates_all_labels_from_json_key(self):
        import datetime

        from waste_collection_schedule import date_parsers, parsers

        html = (
            "<div><div><h3>Friday 2 October 2026</h3></div>"
            "<div><ul><li><span>Food waste</span></li>"
            "<li><span>Garden waste</span></li></ul></div></div>"
            "<div><div><h3>Friday 9 October 2026</h3></div>"
            "<div><ul><li><span>Refuse</span></li></ul></div></div>"
        )
        parser = parsers.HtmlLabelledDates(
            "div:has(> div):has(h3)",
            label="ul span",
            date="h3",
            all_labels=True,
            parse_date=date_parsers.for_format("%A %d %B %Y"),
            from_json_key=("rows", "0", "root"),
        )
        assert parser({"rows": {"0": {"root": html}}}) == [
            (datetime.date(2026, 10, 2), "Food waste"),
            (datetime.date(2026, 10, 2), "Garden waste"),
            (datetime.date(2026, 10, 9), "Refuse"),
        ]

    def test_html_parser_from_json_key_indexes_a_list(self):
        from waste_collection_schedule import parsers

        parse = parsers.HtmlParser("h3", from_json_key=(0, "Results"))
        elements = parse([{"Results": "<h2>Refuse</h2><h3>Friday</h3>"}])
        assert [e.string for e in elements] == ["Friday"]
        # An empty list is an empty result, so RAISE_ON_EMPTY can name the
        # argument rather than the lookup failing with an IndexError.
        assert parse([]) == []

    def test_date_parser_from_epoch(self):
        import datetime

        from waste_collection_schedule import date_parsers

        # Noon UTC so the calendar date is host-timezone independent.
        moment = datetime.datetime(2026, 6, 24, 12, 0, tzinfo=datetime.UTC)
        epoch_s = int(moment.timestamp())
        expected = datetime.date(2026, 6, 24)
        assert date_parsers.from_epoch()(epoch_s) == expected
        assert date_parsers.from_epoch(unit="ms")(epoch_s * 1000) == expected
        # Accepts a numeric string too (JSON APIs vary).
        assert date_parsers.from_epoch()(str(epoch_s)) == expected
        # A zone puts local midnight (22:00Z the day before) on its own day.
        import zoneinfo

        rome = date_parsers.from_epoch(unit="ms", tz=zoneinfo.ZoneInfo("Europe/Rome"))
        assert rome(1791842400000) == datetime.date(2026, 10, 13)

    def test_date_parser_in_timezone(self):
        import datetime

        from waste_collection_schedule import date_parsers

        parse = date_parsers.in_timezone("Europe/Copenhagen")
        # 22:00Z is already the next day in summer time (+02:00)...
        assert parse("2026-10-14T22:00:00Z") == datetime.date(2026, 10, 15)
        # ...and 23:00Z in winter time (+01:00).
        assert parse("2026-10-28T23:00:00Z") == datetime.date(2026, 10, 29)
        # No offset: already local.
        assert parse("2026-10-15T00:30:00") == datetime.date(2026, 10, 15)

    @freeze_time("2026-09-26")
    def test_date_parser_in_current_year(self):
        import datetime

        from waste_collection_schedule import date_parsers

        parse = date_parsers.in_current_year("%d/%m")
        # A past date stays in this year rather than rolling to the next.
        assert parse("6/2") == datetime.date(2026, 2, 6)
        assert parse(" 25/12 ") == datetime.date(2026, 12, 25)
        with pytest.raises(ValueError):
            date_parsers.in_current_year("%d/%m/%Y")

    @freeze_time("2028-01-10")
    def test_date_parser_in_current_year_leap_day(self):
        import datetime

        from waste_collection_schedule import date_parsers

        assert date_parsers.in_current_year("%d/%m")("29/2") == datetime.date(
            2028, 2, 29
        )

    @freeze_time("2026-12-28")
    def test_date_parser_nearest_year_crosses_the_new_year(self):
        import datetime

        from waste_collection_schedule import date_parsers

        parse = date_parsers.nearest_year("%a %d %B")
        # Yesterday stays yesterday, and January is next year's.
        assert parse("Sun 27 December") == datetime.date(2026, 12, 27)
        assert parse("Mon 4 January") == datetime.date(2027, 1, 4)
        with pytest.raises(ValueError):
            date_parsers.nearest_year("%d %B %Y")
        with pytest.raises(ValueError):
            parse("not a date")

    @freeze_time("2027-01-02")
    def test_date_parser_nearest_year_looks_back_across_the_new_year(self):
        import datetime

        from waste_collection_schedule import date_parsers

        parse = date_parsers.nearest_year("%d %b")
        assert parse("30 Dec") == datetime.date(2026, 12, 30)
        assert parse("08 Jan") == datetime.date(2027, 1, 8)

    @pytest.mark.parametrize(
        "today, months, dates",
        [
            # December lists January and February, which are next year's.
            (
                "2026-12-24",
                ("December", "January", "February"),
                ((2026, 12), (2027, 1), (2027, 2)),
            ),
            # In early January a December date still listed is last year's.
            (
                "2027-01-02",
                ("December", "January", "February"),
                ((2026, 12), (2027, 1), (2027, 2)),
            ),
            (
                "2027-06-15",
                ("June", "July", "August"),
                ((2027, 6), (2027, 7), (2027, 8)),
            ),
        ],
    )
    def test_plano_gov_dates_the_year_less_collections(self, today, months, dates):
        import datetime

        from waste_collection_schedule.source import plano_gov

        attrs = {}
        for suffix, month in zip(("CURR", "NEXT1", "NEXT2"), months, strict=True):
            attrs[f"BLKY_{suffix}"] = f"{month} 13"
            attrs[f"REC_{suffix}"] = f"{month} 11, 25"

        with freeze_time(today):
            source = plano_gov.Source(objectId="72866")
            found = sorted(source.preprocess([attrs], source))

        assert found == sorted(
            (datetime.date(year, month, day), key)
            for year, month in dates
            for day, key in ((13, "BULKY"), (11, "RECYCLE"), (25, "RECYCLE"))
        )

    def test_text_grouped_dates_reads_month_names(self):
        import datetime

        from waste_collection_schedule.preprocessors import TextGroupedDates

        rows = list(
            TextGroupedDates(
                keys=["Refuse:", "Food:"],
                date_pattern=r"(?P<day>\d{1,2}) (?P<month>[A-Za-z]+) (?P<year>\d{4})",
            )(
                "Refuse: Tuesday 06 October 2026, Tuesday 29 Sep 2026 "
                "Food: 3 Oktober 2026, 4 Smarch 2026",
                None,
            )
        )
        assert rows == [
            (datetime.date(2026, 10, 6), "Refuse:"),
            (datetime.date(2026, 9, 29), "Refuse:"),
            # A month name in another supported language; an unknown one is skipped.
            (datetime.date(2026, 10, 3), "Food:"),
        ]

    def test_html_transformer_can_skip_unparseable_dates(self):
        from bs4 import BeautifulSoup
        from waste_collection_schedule import date_parsers
        from waste_collection_schedule.transformers import HtmlTransformer

        rows = BeautifulSoup(
            "<tr><td></td><td>Food</td></tr><tr><td>01/10/26</td><td>Food</td></tr>",
            "html.parser",
        ).select("tr")

        def make(skip):
            return HtmlTransformer(
                date_getter=lambda row: row.select("td")[0].get_text(strip=True),
                type_getter=lambda row: row.select("td")[1].get_text(strip=True),
                parse_date=date_parsers.for_format("%d/%m/%y"),
                skip_unparseable_dates=skip,
            )

        assert make(True)(rows[0]) is None
        assert make(True)(rows[1]).date.isoformat() == "2026-10-01"
        # Off by default: an empty date still raises, as before.
        with pytest.raises(ValueError):
            make(False)(rows[0])

    def test_date_fields_split(self):
        import datetime

        from waste_collection_schedule import date_parsers, preprocessors

        rows = preprocessors.DateFields(
            fields={"karl1": "Bin 1", "karl2": "Bin 2"},
            parse_date=date_parsers.for_format("%d/%m/%Y"),
            split=",",
        )([{"karl1": "6/2/2026, 20/2/2026,\r\n", "karl2": None}])
        assert list(rows) == [
            (datetime.date(2026, 2, 6), "Bin 1"),
            (datetime.date(2026, 2, 20), "Bin 1"),
        ]


class TestLookups:
    """Normalised name lookup with suggestions-on-miss (Gap 5)."""

    def test_resolve_matches_case_insensitively(self):
        from waste_collection_schedule import lookups

        mapping = {"Glenden": 1, "Middlemount": 0}
        assert lookups.resolve(mapping, "  glenden ", argument="town") == 1

    def test_resolve_raises_with_suggestions(self):
        from waste_collection_schedule import lookups
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )

        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as exc:
            lookups.resolve({"Glenden": 1, "Nebo": 2}, "Moranbah", argument="town")
        # suggestions list the valid keys
        assert "Glenden" in str(exc.value) and "Nebo" in str(exc.value)

    def test_normalize_text_collapses_whitespace(self):
        from waste_collection_schedule import lookups

        assert lookups.normalize_text("  Main   Street ") == "main street"


class TestHtmlLabelledDatesLabelSeparator:
    """HtmlLabelledDates(label_separator=...): one cell naming several rounds."""

    def test_splits_the_label_cell_into_one_row_per_round(self):
        from waste_collection_schedule.parsers import HtmlLabelledDates

        html = (
            "<table><tr><th>Date</th></tr>"
            "<tr><td>Tuesday 29 September</td>"
            "<td>Household Rubbish<br/>Food Waste<br/></td></tr></table>"
        )
        rows = HtmlLabelledDates(
            "tr",
            label="td:nth-of-type(2)",
            date="td:nth-of-type(1)",
            label_separator="\n",
        )(SimpleNamespace(text=html))
        assert rows == [
            ("Tuesday 29 September", "Household Rubbish"),
            ("Tuesday 29 September", "Food Waste"),
        ]


class TestHtmlColumnDates:
    """HtmlColumnDates: a round per column, one date per cell."""

    def test_reads_dates_under_each_header_and_skips_blank_cells(self):
        import datetime

        from waste_collection_schedule.parsers import HtmlColumnDates

        payload = {
            "html": (
                "<table><thead><tr><th>BIO</th><th>papier</th></tr></thead>"
                "<tbody><tr><td>2026-10-16</td><td>2026-10-15</td></tr>"
                "<tr><td>2026-10-23</td><td></td></tr></tbody></table>"
            )
        }
        rows = HtmlColumnDates(from_json_key="html")(payload)
        assert rows == [
            (datetime.date(2026, 10, 16), "BIO"),
            (datetime.date(2026, 10, 15), "papier"),
            (datetime.date(2026, 10, 23), "BIO"),
        ]


class TestHtmlLabelledDatesAllDates:
    """HtmlLabelledDates(all_dates=True): several dates for one round."""

    def test_reads_every_date_in_the_date_element(self):
        from waste_collection_schedule.parsers import HtmlLabelledDates

        html = (
            "<ul><li><h2>Refuse</h2><strong>07/10/2026, and then 21/10/2026</strong>"
            "</li></ul>"
        )
        rows = HtmlLabelledDates(
            "li",
            label="h2",
            date="strong",
            date_pattern=r"\d{2}/\d{2}/\d{4}",
            all_dates=True,
        )(SimpleNamespace(text=html))
        assert rows == [("07/10/2026", "Refuse"), ("21/10/2026", "Refuse")]

    def test_scope_reads_the_block_itself(self):
        from waste_collection_schedule.parsers import HtmlLabelledDates

        html = (
            '<div class="d"><p><strong>Food</strong></p>'
            "<p>30/09/2026</p><p>07/10/2026</p></div>"
        )
        rows = HtmlLabelledDates(
            "div.d",
            label="strong",
            date=":scope",
            date_pattern=r"\d{2}/\d{2}/\d{4}",
            all_dates=True,
        )(SimpleNamespace(text=html))
        assert rows == [("30/09/2026", "Food"), ("07/10/2026", "Food")]

    def test_all_dates_needs_a_pattern(self):
        from waste_collection_schedule.parsers import HtmlLabelledDates

        with pytest.raises(ValueError):
            HtmlLabelledDates("li", label="h2", date="strong", all_dates=True)


class TestBatch5Components:
    """JsonParser BOM tolerance and FlattenGroups over a mapping of records."""

    def test_json_parser_reads_a_reply_with_a_byte_order_mark(self):
        from waste_collection_schedule.parsers import JsonParser

        body = '\ufeff{"Collections": [1, 2]}'.encode()

        def fail():
            raise ValueError("BOM")

        reply = SimpleNamespace(json=fail, content=body)
        assert JsonParser("Collections")(reply) == [1, 2]

    def test_json_parser_still_rejects_invalid_json(self):
        from waste_collection_schedule.parsers import JsonParser

        def fail():
            raise ValueError("bad")

        with pytest.raises(ValueError):
            JsonParser()(SimpleNamespace(json=fail, content=b"<html>"))

    def test_flatten_groups_reads_a_mapping_of_records(self):
        from waste_collection_schedule.preprocessors import FlattenGroups

        records = {"1": {"name": "Matavfall"}, "4": {"name": "Plast"}}
        assert list(FlattenGroups()(records)) == [
            {"name": "Matavfall"},
            {"name": "Plast"},
        ]


class TestExplodeList:
    """ExplodeList: one record per element of a list-valued field."""

    def _run(self, records, *keys, into=None):
        from waste_collection_schedule.preprocessors import ExplodeList

        return list(ExplodeList(*keys, into=into)(records, None))

    def test_writes_each_element_into_a_copy_of_the_record(self):
        rows = self._run(
            [{"Service": "Refuse", "collectionDate": ["01/10", "15/10"]}],
            "collectionDate",
            into="date",
        )
        assert [(r["Service"], r["date"]) for r in rows] == [
            ("Refuse", "01/10"),
            ("Refuse", "15/10"),
        ]

    def test_reads_several_keys_and_single_values_in_order(self):
        rows = self._run(
            [{"bin": "Grey", "next": "Fri 2", "later": ["Fri 9", "Fri 16"]}],
            "next",
            "later",
            into="date",
        )
        assert [r["date"] for r in rows] == ["Fri 2", "Fri 9", "Fri 16"]

    def test_yields_the_elements_themselves_without_into(self):
        rows = self._run({"records": [{"a": 1}, {"a": 2}]}, "records")
        assert rows == [{"a": 1}, {"a": 2}]

    def test_skips_missing_and_empty_values(self):
        rows = self._run(
            [{"next": "", "later": None}, {"later": []}], "next", "later", into="d"
        )
        assert rows == []


class TestFlattenGroups:
    """FlattenGroups: a mapping or a list of groups flattened into records."""

    def _run(self, records):
        from waste_collection_schedule.preprocessors import FlattenGroups

        return list(FlattenGroups()(records, None))

    def test_flattens_a_mapping_of_lists(self):
        assert self._run({"a": [1, 2], "b": [3]}) == [1, 2, 3]

    def test_flattens_a_list_of_lists_skipping_empty_slots(self):
        assert self._run([None, [1], [], [2, 3], None]) == [1, 2, 3]

    def test_an_empty_payload_yields_nothing(self):
        assert self._run(None) == []
        assert self._run([]) == []

    def test_with_key_pairs_each_record_with_its_group_key(self):
        from waste_collection_schedule.preprocessors import FlattenGroups

        rows = list(
            FlattenGroups(with_key=True)({"03.01.": ["RM1", "PPK"], "06.01.": ["WET"]})
        )
        assert rows == [("03.01.", "RM1"), ("03.01.", "PPK"), ("06.01.", "WET")]

    def test_json_parser_indexes_lists_and_reads_an_empty_one_as_no_records(self):
        from waste_collection_schedule.parsers import JsonParser

        def reply(payload):
            return SimpleNamespace(json=lambda: payload, raise_for_status=lambda: None)

        assert JsonParser(0, "a")(reply([{"a": [1]}, {"a": [2]}])) == [1]
        assert JsonParser(0)(reply([])) == []
        assert JsonParser(0)(reply(None)) == []


class TestNestedDateGroups:
    """NestedDateGroups: a year/month/day key tree flattened into dated rows."""

    def test_flattens_year_month_day_keys_into_rows(self):
        import datetime

        from waste_collection_schedule.preprocessors import NestedDateGroups

        rows = list(
            NestedDateGroups()(
                {"2026": {"1": {"3": ["HML", "LVP"], "5": ["BIO"]}, "2": {"2": []}}}
            )
        )
        assert rows == [
            (datetime.date(2026, 1, 3), "HML"),
            (datetime.date(2026, 1, 3), "LVP"),
            (datetime.date(2026, 1, 5), "BIO"),
        ]

    def test_order_and_empty_payload(self):
        import datetime

        import pytest
        from waste_collection_schedule.preprocessors import NestedDateGroups

        rows = list(
            NestedDateGroups(("day", "month", "year"))({"3": {"1": {"2026": ["X"]}}})
        )
        assert rows == [(datetime.date(2026, 1, 3), "X")]
        assert list(NestedDateGroups()(None)) == []
        with pytest.raises(ValueError):
            NestedDateGroups(("year", "month"))


class TestIWebAbfalldatenRows:
    """IWeb.AbfalldatenRows: i-web /abfalldaten records into (date, name) rows."""

    RECORDS: ClassVar[list] = [
        {
            "name": "Kehricht",
            "_anlassDate": "30.09.2026 7.00 Uhr 30.09.2026, 7.00 Uhr",
            "abfallkreisIds": ["190", "192"],
            "abfallkreisNameList": "Grafstal, Lindau",
        },
        {
            # A time span is not a date span.
            "name": "Sonderabfall",
            "_anlassDate": "30.09.2026 8.30 Uhr - 11.30 Uhr",
            "abfallkreisIds": ["193"],
            "abfallkreisNameList": "Tagelswangen",
        },
        {
            "name": "Häckseldienst",
            "_anlassDate": "26.10.2026 - 27.10.2026 26.10.2026 - 27.10.2026",
            "abfallkreisIds": ["190"],
            "abfallkreisNameList": "Grafstal",
        },
    ]

    def _run(self, area_value=None, **kwargs):
        from waste_collection_schedule.service.IWeb import AbfalldatenRows

        source = SimpleNamespace(params={"city": area_value})
        return list(AbfalldatenRows(**kwargs)(self.RECORDS, source))

    def test_keeps_every_record_without_an_area(self):
        assert [name for _day, name in self._run()] == [
            "Kehricht",
            "Sonderabfall",
            "Häckseldienst",
        ]

    def test_filters_by_district_id_or_name(self):
        by_id = self._run("190", area="city")
        by_name = self._run("grafstal", area="city")
        assert (
            by_id
            == by_name
            == [
                (datetime.date(2026, 9, 30), "Kehricht"),
                (datetime.date(2026, 10, 26), "Häckseldienst"),
            ]
        )

    def test_expands_date_spans_when_asked(self):
        rows = self._run("Grafstal", area="city", expand_ranges=True)
        assert rows[-2:] == [
            (datetime.date(2026, 10, 26), "Häckseldienst"),
            (datetime.date(2026, 10, 27), "Häckseldienst"),
        ]

    def test_parser_raises_on_an_http_error_status(self):
        """An error page is not reported as an empty (wrong-argument) schedule."""
        from requests import HTTPError
        from waste_collection_schedule.service.IWeb import abfalldaten_parser

        resp = MagicMock()
        resp.text = "<html><body>Service Unavailable</body></html>"
        resp.raise_for_status.side_effect = HTTPError("503 Server Error")
        with pytest.raises(HTTPError):
            abfalldaten_parser()(resp)


class TestWeekdayRecurrence:
    """WeekdayRecurrence: a named collection weekday projected into dates."""

    def _run(self, preprocessor, records):
        from freezegun import freeze_time

        with freeze_time("2026-09-23"):  # a Wednesday
            return list(preprocessor(records, None))

    def test_projects_each_named_weekday_from_the_next_one(self):
        from waste_collection_schedule.preprocessors import WeekdayRecurrence

        rows = self._run(
            WeekdayRecurrence(day="DAY", keys="Trash", count=2),
            [{"DAY": "Tuesday & Friday"}],
        )
        assert rows == [
            (datetime.date(2026, 9, 29), "Trash"),
            (datetime.date(2026, 10, 6), "Trash"),
            (datetime.date(2026, 9, 25), "Trash"),
            (datetime.date(2026, 10, 2), "Trash"),
        ]

    def test_today_counts_as_the_next_occurrence(self):
        from waste_collection_schedule.preprocessors import WeekdayRecurrence

        rows = self._run(
            WeekdayRecurrence(day="DAY", keys=("Trash", "Recycling"), count=1),
            [{"DAY": "wednesday"}],
        )
        assert rows == [
            (datetime.date(2026, 9, 23), "Trash"),
            (datetime.date(2026, 9, 23), "Recycling"),
        ]

    def test_a_field_mapping_names_the_key_and_duplicates_collapse(self):
        from waste_collection_schedule.preprocessors import WeekdayRecurrence

        rows = self._run(
            WeekdayRecurrence(
                day={"Trash1": "Trash", "Trash2": "Trash", "Yard": "Yard"}, count=1
            ),
            [{"Trash1": "Monday", "Trash2": "Monday", "Yard": "Call 311"}],
        )
        assert rows == [(datetime.date(2026, 9, 28), "Trash")]

    def test_a_record_naming_no_weekday_adds_nothing(self):
        from waste_collection_schedule.preprocessors import WeekdayRecurrence

        rows = self._run(
            WeekdayRecurrence(
                day=lambda record: record[1].get("DAY"),
                keys=lambda record: record[0],
            ),
            [("Garbage", {"DAY": None}), ("Yard", {})],
        )
        assert rows == []


class TestSeasonalSchedule:
    """Schedule windowing (Gap 1): season-bounded, per-window cadence."""

    def _expand(self, schedules):
        from waste_collection_schedule.preprocessors import RecurrenceExpander

        expander = RecurrenceExpander(lambda record, source: schedules)
        return list(expander([object()], None))

    def test_windowed_weekly_segment(self):
        from waste_collection_schedule import recurrence
        from waste_collection_schedule.preprocessors import Schedule

        rows = self._expand(
            [
                Schedule(
                    "yard",
                    datetime.date(2026, 1, 7),  # phase only (a Wednesday)
                    recurrence.WEEKLY,
                    not_before=datetime.date(2026, 10, 1),
                    until=datetime.date(2026, 10, 31),
                )
            ]
        )
        assert [d for d, _ in rows] == [
            datetime.date(2026, 10, 7),
            datetime.date(2026, 10, 14),
            datetime.date(2026, 10, 21),
            datetime.date(2026, 10, 28),
        ]
        assert {k for _, k in rows} == {"yard"}

    def test_no_collection_months_yield_nothing(self):
        # A season with no collection is modelled by issuing no Schedule.
        rows = self._expand([])
        assert rows == []

    def test_partial_month_until(self):
        from waste_collection_schedule import recurrence
        from waste_collection_schedule.preprocessors import Schedule

        # "December weeks Dec 1 until week of Dec 14" -> stop mid-month.
        rows = self._expand(
            [
                Schedule(
                    "yard",
                    datetime.date(2026, 12, 2),  # a Wednesday
                    recurrence.WEEKLY,
                    not_before=datetime.date(2026, 12, 1),
                    until=datetime.date(2026, 12, 14),
                )
            ]
        )
        assert [d for d, _ in rows] == [
            datetime.date(2026, 12, 2),
            datetime.date(2026, 12, 9),
        ]

    def test_not_before_clips_count_mode(self):
        from waste_collection_schedule import recurrence
        from waste_collection_schedule.preprocessors import Schedule

        # Without `until`, not_before just drops earlier count-based occurrences.
        rows = self._expand(
            [
                Schedule(
                    "general",
                    datetime.date(2026, 6, 1),
                    recurrence.WEEKLY,
                    count=4,
                    not_before=datetime.date(2026, 6, 15),
                )
            ]
        )
        assert [d for d, _ in rows] == [
            datetime.date(2026, 6, 15),
            datetime.date(2026, 6, 22),
        ]

    def test_iso_week_parity_selects_even_weeks(self):
        from waste_collection_schedule import recurrence
        from waste_collection_schedule.preprocessors import Schedule

        # A weekly window thinned to ISO-even weeks (an "A week / B week" cadence).
        rows = self._expand(
            [
                Schedule(
                    "blue",
                    datetime.date(2026, 1, 7),  # a Wednesday, ISO W02 (even)
                    recurrence.WEEKLY,
                    not_before=datetime.date(2026, 1, 5),
                    until=datetime.date(2026, 2, 1),
                    iso_week_parity="even",
                )
            ]
        )
        dates = [d for d, _ in rows]
        assert dates == [datetime.date(2026, 1, 7), datetime.date(2026, 1, 21)]
        assert all(d.isocalendar().week % 2 == 0 for d in dates)

    def test_iso_week_parity_correct_across_53_week_year(self):
        from waste_collection_schedule import recurrence
        from waste_collection_schedule.preprocessors import Schedule

        # 2026 is a 53-week ISO year. Naive fortnightly stepping from Dec 23
        # would land on Jan 6 (W01, odd) and drift; ISO parity recomputed per
        # date skips W53 and W01 and resumes on W02 — a 21-day gap, not 14.
        rows = self._expand(
            [
                Schedule(
                    "blue",
                    datetime.date(2026, 12, 23),  # Wednesday, W52 (even)
                    recurrence.WEEKLY,
                    not_before=datetime.date(2026, 12, 21),
                    until=datetime.date(2027, 1, 20),
                    iso_week_parity="even",
                )
            ]
        )
        dates = [d for d, _ in rows]
        assert dates == [datetime.date(2026, 12, 23), datetime.date(2027, 1, 13)]
        assert (dates[1] - dates[0]).days == 21
        assert all(d.isocalendar().week % 2 == 0 for d in dates)


class TestRetrievers:
    """Zero-config http_get/http_post (curl_cffi) and configured/legacy retrievers."""

    def test_http_get_uses_shared_session(self):
        """The zero-config http_get issues the request via the shared session."""
        from waste_collection_schedule.retrievers import http_get

        source = MagicMock()
        source.API_URL = "https://example.com/api"
        source._params = {"key": "val"}
        source._headers = {"X-Custom": "yes"}
        source.TIMEOUT = 15

        http_get(source)
        source.session.get.assert_called_once_with(
            "https://example.com/api",
            params={"key": "val"},
            headers={"X-Custom": "yes"},
            timeout=15,
        )

    def test_http_post_uses_shared_session(self):
        """The zero-config http_post issues the request via the shared session."""
        from waste_collection_schedule.retrievers import http_post

        source = MagicMock()
        source.API_URL = "https://example.com/api"
        source._params = None
        source._data = "body"
        source._json = None
        source._headers = None
        source.TIMEOUT = 30

        http_post(source)
        source.session.post.assert_called_once_with(
            "https://example.com/api",
            params=None,
            data="body",
            json=None,
            headers=None,
            timeout=30,
        )

    def test_base_source_session_impersonates_chrome(self):
        """The one place a curl_cffi session is built is BaseSource.session."""
        from waste_collection_schedule.base_source import BaseSource

        class _S(BaseSource):
            pass

        src = _S()
        with patch("curl_cffi.requests.Session", return_value=MagicMock()) as mk:
            _ = src.session
            mk.assert_called_once_with(impersonate="chrome")

    def test_configured_http_get_resolves_callable_url(self):
        """Resolve callable retriever args against source.params."""
        from waste_collection_schedule.retrievers import HttpGetRetriever

        source = MagicMock()
        source.params = {"uprn": "123"}

        retriever = HttpGetRetriever(
            url=lambda uprn: f"https://example.com/{uprn}",
            params={"key": "val"},
        )

        retriever(source)
        source.session.get.assert_called_once_with(
            "https://example.com/123",
            params={"key": "val"},
            headers=None,
            timeout=30,
        )

    def test_legacy_http_get_uses_plain_requests(self):
        from waste_collection_schedule.retrievers import LegacyHttpGetRetriever

        source = MagicMock()
        source.params = {}

        retriever = LegacyHttpGetRetriever(
            url="https://example.com/api", params={"key": "val"}
        )

        with patch("waste_collection_schedule.retrievers._plain_requests") as mock_req:
            retriever(source)
            mock_req.get.assert_called_once_with(
                "https://example.com/api",
                params={"key": "val"},
                headers=None,
                timeout=30,
            )

    def test_legacy_http_post_uses_plain_requests(self):
        from waste_collection_schedule.retrievers import LegacyHttpPostRetriever

        source = MagicMock()
        source.params = {}

        retriever = LegacyHttpPostRetriever(url="https://example.com/api", data="body")

        with patch("waste_collection_schedule.retrievers._plain_requests") as mock_req:
            retriever(source)
            mock_req.post.assert_called_once_with(
                "https://example.com/api",
                params=None,
                data="body",
                json=None,
                headers=None,
                timeout=30,
            )


class TestAthosWasteManagementRetriever:
    """Data-driven engine for the Athos "WasteManagementServlet" wizard."""

    def _source(self, **params):
        source = MagicMock()
        source.params = params
        return source

    def _hidden_input_page(self, **fields):
        inputs = "".join(
            f'<input type="hidden" name="{name}" value="{value}">'
            for name, value in fields.items()
        )
        return f"<html><body><form>{inputs}</form></body></html>"

    def test_scrapes_hidden_inputs_and_runs_steps(self):
        """Initial GET scraped for hidden inputs; each step merges its own
        fields, sets SubmitAction, and POSTs the accumulated state."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source(city="Adelsheim", street="Badstr.", house_number=1)

        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page(SessionId="abc123", FormToken="xyz")
        final = MagicMock()
        source.session.get.return_value = initial
        source.session.post.return_value = final

        retriever = AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            steps=[
                {
                    "submit_action": "CITYCHANGED",
                    "fields": lambda city, street, house_number, **_: {
                        "Ort": city,
                        "Strasse": street,
                        "Hausnummer": str(house_number),
                    },
                },
                {
                    "submit_action": "filedownload_ICAL",
                    "fields": lambda **_: {"ApplicationName": "x.y.z"},
                },
            ],
        )
        result = retriever(source)

        assert result is final
        source.session.get.assert_called_once_with(
            "https://example.com/Servlet",
            params={"SubmitAction": "wasteDisposalServices"},
            headers=None,
        )
        assert source.session.post.call_count == 2
        first_call, second_call = source.session.post.call_args_list
        # Step 1: scraped hidden state + step fields + SubmitAction.
        assert first_call.kwargs["data"] == {
            "SessionId": "abc123",
            "FormToken": "xyz",
            "Ort": "Adelsheim",
            "Strasse": "Badstr.",
            "Hausnummer": "1",
            "SubmitAction": "CITYCHANGED",
        }
        # Step 2: state accumulates across steps (Ort/Strasse/Hausnummer carry
        # forward) and gains this step's own field + new SubmitAction.
        assert second_call.kwargs["data"] == {
            "SessionId": "abc123",
            "FormToken": "xyz",
            "Ort": "Adelsheim",
            "Strasse": "Badstr.",
            "Hausnummer": "1",
            "ApplicationName": "x.y.z",
            "SubmitAction": "filedownload_ICAL",
        }

    def test_iterate_field_runs_all_steps_for_each_value(self):
        """Each discovered period runs the complete wizard and returns its
        final response."""
        from waste_collection_schedule.retrievers import (
            AthosWasteManagementRetriever,
        )

        source = self._source()
        initial = MagicMock()
        initial.status_code = 200
        initial.text = """
            <html><body><form>
                <input type="hidden" name="SessionId" value="abc123">
                <input type="radio" name="Zeitraum" value="2026">
                <input type="radio" name="Zeitraum" value="2027">
            </form></body></html>
        """
        first_intermediate = MagicMock()
        first_final = MagicMock()
        second_intermediate = MagicMock()
        second_final = MagicMock()
        source.session.get.return_value = initial
        source.session.post.side_effect = [
            first_intermediate,
            first_final,
            second_intermediate,
            second_final,
        ]

        responses = AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            iterate_field="Zeitraum",
            steps=[
                {"submit_action": "forward"},
                {"submit_action": "filedownload_ICAL"},
            ],
        )(source)

        assert responses == [first_final, second_final]
        assert source.session.post.call_count == 4
        assert [
            call.kwargs["data"]["Zeitraum"]
            for call in source.session.post.call_args_list
        ] == ["2026", "2026", "2027", "2027"]

    def test_step_remove_drops_fields_before_posting(self):
        """A step's `remove` list drops fields from the running state (the
        bmv_at variant's final step, which must not resend the address)."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source(ort="Wien")
        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page()
        source.session.get.return_value = initial
        source.session.post.return_value = MagicMock()

        retriever = AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            steps=[
                {
                    "submit_action": "changedEvent",
                    "fields": lambda ort, **_: {"Ort": ort, "Focus": "Ort"},
                },
                {
                    "submit_action": "filedownload_ICAL",
                    "fields": lambda **_: {"IsLastPage": "true"},
                    "remove": ("Ort",),
                },
            ],
        )
        retriever(source)

        final_call = source.session.post.call_args_list[-1]
        assert "Ort" not in final_call.kwargs["data"]
        assert final_call.kwargs["data"]["IsLastPage"] == "true"

    def test_fallback_url_retried_on_404(self):
        """A 404 on the primary URL retries the fallback URL for the GET."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source()
        not_found = MagicMock()
        not_found.status_code = 404
        found = MagicMock()
        found.status_code = 200
        found.text = self._hidden_input_page()
        source.session.get.side_effect = [not_found, found]
        source.session.post.return_value = MagicMock()

        retriever = AthosWasteManagementRetriever(
            url="https://old.example.com/Servlet",
            fallback_url="https://new.example.com/Servlet",
            steps=[{"submit_action": "forward"}],
        )
        retriever(source)

        assert source.session.get.call_count == 2
        urls_called = [c.args[0] for c in source.session.get.call_args_list]
        assert urls_called == [
            "https://old.example.com/Servlet",
            "https://new.example.com/Servlet",
        ]
        # The POST goes to the fallback URL that actually resolved.
        assert (
            source.session.post.call_args.args[0] == "https://new.example.com/Servlet"
        )

    def test_requires_at_least_one_step(self):
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        with pytest.raises(ValueError):
            AthosWasteManagementRetriever(url="https://example.com/Servlet", steps=[])

    def test_rejects_unknown_state_mode(self):
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        with pytest.raises(ValueError):
            AthosWasteManagementRetriever(
                url="https://example.com/Servlet",
                steps=[{"submit_action": "forward"}],
                state="carry",
            )

    def test_rescrape_state_reseeds_from_each_response(self):
        """state="rescrape" posts the inputs of the page just received, not
        the state the wizard started with (the awg_de deployment)."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source()
        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page(PageName="Lageadresse", Step="1")
        second = MagicMock()
        second.text = self._hidden_input_page(PageName="Terminliste", Step="2")
        source.session.get.return_value = initial
        source.session.post.side_effect = [second, MagicMock()]

        AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            state="rescrape",
            steps=[
                {"submit_action": "CITYCHANGED"},
                {"submit_action": "filedownload_ICAL"},
            ],
        )(source)

        first_call, second_call = source.session.post.call_args_list
        assert first_call.kwargs["data"] == {
            "PageName": "Lageadresse",
            "Step": "1",
            "SubmitAction": "CITYCHANGED",
        }
        # The second step carries the *second* page's inputs, so PageName has
        # moved on instead of repeating the first page's value.
        assert second_call.kwargs["data"] == {
            "PageName": "Terminliste",
            "Step": "2",
            "SubmitAction": "filedownload_ICAL",
        }

    def test_state_none_ignores_the_pages_hidden_inputs(self):
        """state="none" posts only what the steps declare, for a wizard
        embedded in a CMS page whose hidden inputs belong to that page."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source()
        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page(__RequestToken="tokenvalue")
        source.session.get.return_value = initial
        source.session.post.return_value = MagicMock()

        AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            state="none",
            steps=[
                {"submit_action": "forward", "fields": lambda **_: {"Ort": "Rimbach"}}
            ],
        )(source)

        assert source.session.post.call_args.kwargs["data"] == {
            "Ort": "Rimbach",
            "SubmitAction": "forward",
        }

    def test_step_reset_empties_the_state_before_its_own_fields(self):
        """A step's `reset` posts a fresh payload rather than the accumulated
        form (the zakb_de download step)."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source()
        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page(SessionId="abc123")
        source.session.get.return_value = initial
        source.session.post.return_value = MagicMock()

        AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            steps=[
                {"submit_action": "CITYCHANGED", "fields": lambda **_: {"Ort": "x"}},
                {
                    "submit_action": "filedownload_ICAL",
                    "reset": True,
                    "fields": lambda **_: {"pageName": "Terminliste"},
                },
            ],
        )(source)

        assert source.session.post.call_args_list[-1].kwargs["data"] == {
            "pageName": "Terminliste",
            "SubmitAction": "filedownload_ICAL",
        }

    def test_submit_action_field_can_be_renamed(self):
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source()
        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page()
        source.session.get.return_value = initial
        source.session.post.return_value = MagicMock()

        AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            submit_action_field="submitAction",
            steps=[{"submit_action": "nextPage"}],
        )(source)

        assert source.session.post.call_args.kwargs["data"] == {
            "submitAction": "nextPage"
        }

    def test_verify_is_passed_through_to_every_request(self):
        """A deployment whose server omits its issuing intermediate needs the
        verification setting on the GET and every POST alike (awg_de)."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source()
        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page()
        source.session.get.return_value = initial
        source.session.post.return_value = MagicMock()

        AthosWasteManagementRetriever(
            url="https://example.com/Servlet",
            verify=False,
            steps=[{"submit_action": "forward"}],
        )(source)

        assert source.session.get.call_args.kwargs["verify"] is False
        assert source.session.post.call_args.kwargs["verify"] is False

    def test_forces_utf8_encoding_by_default(self):
        """Every response's encoding is forced to utf-8 (umlaut safety) unless
        the source explicitly opts out with encoding=None."""
        from waste_collection_schedule.retrievers import AthosWasteManagementRetriever

        source = self._source()
        initial = MagicMock()
        initial.status_code = 200
        initial.text = self._hidden_input_page()
        final = MagicMock()
        source.session.get.return_value = initial
        source.session.post.return_value = final

        retriever = AthosWasteManagementRetriever(
            url="https://example.com/Servlet", steps=[{"submit_action": "forward"}]
        )
        retriever(source)

        assert initial.encoding == "utf-8"
        assert final.encoding == "utf-8"


class TestAthosNoticeFilter:
    """The Athos platform's preprocess half: drop the calendar's notice events.

    bielefeld_de is the deployment that needs it and cannot be recorded
    (anwendungen.bielefeld.de is unreachable, #7051), so these are the only
    executable evidence for that behaviour: they exercise the component with
    synthetic records instead of a cassette.
    """

    def test_drops_the_notice_event_and_keeps_the_collections(self):
        import datetime

        from waste_collection_schedule.retrievers import AthosNoticeFilter

        records = [
            (datetime.date(2026, 8, 12), "Restabfallbehaelter"),
            (datetime.date(2026, 8, 16), "Die neue ICal-Datei steht bereit"),
            (datetime.date(2026, 8, 17), "Bioabfallbehaelter"),
        ]

        kept = list(AthosNoticeFilter()(records))

        assert kept == [records[0], records[2]]

    def test_keeps_every_record_when_no_notice_is_present(self):
        import datetime

        from waste_collection_schedule.retrievers import AthosNoticeFilter

        records = [
            (datetime.date(2026, 8, 12), "Papierbehaelter"),
            (datetime.date(2026, 8, 26), "Wertstofftonne"),
        ]

        assert list(AthosNoticeFilter()(records)) == records

    def test_matches_the_title_of_an_ics_event_record(self):
        """Index 1 is the title of an IcsEvent as well as of a (date, summary)
        tuple, so the filter works with either ICS parser."""
        import datetime

        from waste_collection_schedule.retrievers import AthosNoticeFilter
        from waste_collection_schedule.service.ICS import IcsEvent

        collection = IcsEvent(
            datetime.date(2026, 8, 12), "Restabfallbehaelter", "Eckendorfer Str. 57", ""
        )
        notice = IcsEvent(
            datetime.date(2026, 8, 16), "Die neue ICal-Datei steht bereit", "", ""
        )

        assert list(AthosNoticeFilter()([collection, notice])) == [collection]

    def test_marker_is_configurable_for_another_deployment_wording(self):
        import datetime

        from waste_collection_schedule.retrievers import AthosNoticeFilter

        records = [
            (datetime.date(2026, 8, 12), "Restabfallbehaelter"),
            (datetime.date(2026, 8, 16), "Hinweis zum Kalender"),
        ]

        kept = list(AthosNoticeFilter(marker="Hinweis")(records))

        assert kept == [records[0]]


class TestPollingIcsRetriever:
    """GET a property page, poll an async job, then GET the finished .ics."""

    def _source(self):
        source = MagicMock()
        source.params = {"uprn": "12345"}
        return source

    def test_polls_until_ready_then_returns_response(self):
        from waste_collection_schedule.retrievers import PollingIcsRetriever

        source = self._source()
        property_page = MagicMock()
        not_ready = MagicMock()
        not_ready.text = "pending..."
        ready = MagicMock()
        ready.text = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nEND:VEVENT\nEND:VCALENDAR"
        source.session.get.side_effect = [property_page, not_ready, not_ready, ready]

        with patch("waste_collection_schedule.retrievers.time.sleep") as mock_sleep:
            retriever = PollingIcsRetriever(
                url=lambda uprn, **_: f"https://example.com/waste/{uprn}",
                max_attempts=15,
                delay=2,
            )
            result = retriever(source)

        assert result is ready
        assert mock_sleep.call_count == 2
        mock_sleep.assert_called_with(2)
        # 1 property-page GET + 3 calendar polls.
        assert source.session.get.call_count == 4
        calendar_calls = source.session.get.call_args_list[1:]
        for call in calendar_calls:
            assert call.args[0] == "https://example.com/waste/12345/calendar.ics"

    def test_gives_up_after_max_attempts_returns_last_response(self):
        """If the job never becomes ready, the last (unready) response is
        still returned — a parser's min_events catches the exhausted poll."""
        from waste_collection_schedule.retrievers import PollingIcsRetriever

        source = self._source()
        property_page = MagicMock()
        never_ready = MagicMock()
        never_ready.text = "still pending"
        source.session.get.side_effect = [property_page] + [never_ready] * 3

        with patch("waste_collection_schedule.retrievers.time.sleep"):
            retriever = PollingIcsRetriever(
                url=lambda uprn, **_: f"https://example.com/waste/{uprn}",
                max_attempts=3,
                delay=1,
            )
            result = retriever(source)

        assert result is never_ready
        # 1 property-page GET + exactly max_attempts calendar polls, no more.
        assert source.session.get.call_count == 4

    def test_custom_calendar_suffix(self):
        from waste_collection_schedule.retrievers import PollingIcsRetriever

        source = self._source()
        property_page = MagicMock()
        ready = MagicMock()
        ready.text = "BEGIN:VEVENT"
        source.session.get.side_effect = [property_page, ready]

        retriever = PollingIcsRetriever(
            url=lambda uprn, **_: f"https://example.com/waste/{uprn}",
            calendar_suffix="/export.ics",
        )
        retriever(source)

        assert (
            source.session.get.call_args_list[1].args[0]
            == "https://example.com/waste/12345/export.ics"
        )

    def test_custom_is_ready_predicate(self):
        """A source may supply its own readiness check instead of the
        BEGIN:VEVENT default (e.g. a status code or header check)."""
        from waste_collection_schedule.retrievers import PollingIcsRetriever

        source = self._source()
        property_page = MagicMock()
        pending = MagicMock(status_code=202)
        done = MagicMock(status_code=200)
        source.session.get.side_effect = [property_page, pending, done]

        with patch("waste_collection_schedule.retrievers.time.sleep"):
            retriever = PollingIcsRetriever(
                url=lambda uprn, **_: f"https://example.com/waste/{uprn}",
                is_ready=lambda response: response.status_code == 200,
            )
            result = retriever(source)

        assert result is done


# =====================================================================
# 3. Configuration
# =====================================================================


class TestConfigParams:
    """ConfigParam declarations for source configuration."""

    def test_coords(self):
        from waste_collection_schedule.config_params import coords

        p = coords(lat="latitude", lon="longitude")
        assert p.widget == "map"
        assert "latitude" in p.fields
        assert "longitude" in p.fields
        assert p.labels["en"]["latitude"] == "Latitude"

    def test_coords_default_names(self):
        from waste_collection_schedule.config_params import coords

        p = coords()
        assert "lat" in p.fields
        assert "lon" in p.fields

    def test_uprn(self):
        from waste_collection_schedule.config_params import uprn

        p = uprn()
        assert p.widget == "uprn_lookup"
        assert "uprn" in p.fields

    def test_postcode_with_house(self):
        from waste_collection_schedule.config_params import postcode

        p = postcode(house_field="house")
        assert "postcode" in p.fields
        assert "house" in p.fields
        assert p.labels["en"]["house"] == "House Number"

    def test_postcode_without_house(self):
        from waste_collection_schedule.config_params import postcode

        p = postcode()
        assert "postcode" in p.fields
        assert len(p.fields) == 1

    def test_address(self):
        from waste_collection_schedule.config_params import address

        p = address(city_field="city")
        assert "street" in p.fields
        assert "house_number" in p.fields
        assert "postcode" in p.fields
        assert "city" in p.fields
        # Standard term labels are now multilingual (incl. nl).
        assert p.labels["nl"]["street"] == "Straat"

    def test_municipality(self):
        from waste_collection_schedule.config_params import district, municipality

        p = municipality(field="f_id_kommune")
        assert "f_id_kommune" in p.fields
        assert p.labels["de"]["f_id_kommune"] == "Gemeinde"

        d = district(field="f_id_bezirk")
        assert "f_id_bezirk" in d.fields
        assert d.labels["fr"]["f_id_bezirk"] == "Quartier"

    def test_dropdown(self):
        from waste_collection_schedule.config_params import dropdown

        p = dropdown("region", ["North", "South"])
        assert p.widget == "select"
        assert "region" in p.fields
        # Options are stored so the config flow can render the dropdown; a
        # select that dropped them rendered as a free-text field instead.
        assert p.options == ["North", "South"]

    def test_text_field(self):
        from waste_collection_schedule.config_params import text_field

        p = text_field("api_key", label="API Key")
        assert p.widget == "text"
        assert p.fields["api_key"] == "API Key"

    def test_integer(self):
        from waste_collection_schedule.config_params import integer, validate

        # Optional by default (no default value): not required, no defaults.
        p = integer("offset", label="Offset")
        assert p.widget == "integer"
        assert p.fields["offset"] == "Offset"
        assert p.required is False
        assert p.defaults == {}
        validate([p], {})  # optional field absent from values still passes

        # A default makes it optional and pre-fills the value.
        d = integer("offset", default=3)
        assert d.required is False
        assert d.defaults == {"offset": 3}
        assert d.labels["en"]["offset"] == "Offset"

        # optional=False with no default is a genuinely mandatory count.
        from waste_collection_schedule.exceptions import SourceArgumentRequired

        m = integer("count", optional=False)
        assert m.required is True
        with pytest.raises(SourceArgumentRequired):
            validate([m], {})
        validate([m], {"count": 5})

    def test_boolean(self):
        from waste_collection_schedule.config_params import (
            apply_defaults,
            boolean,
            validate,
        )

        p = boolean("verify_ssl", label="Verify SSL", default=True)
        assert p.widget == "boolean"
        assert p.fields["verify_ssl"] == "Verify SSL"
        # Always optional: a BooleanSelector always submits a concrete value.
        assert p.required is False
        assert p.defaults == {"verify_ssl": True}
        assert apply_defaults([p], {}) == {"verify_ssl": True}
        assert apply_defaults([p], {"verify_ssl": False}) == {"verify_ssl": False}
        validate([p], {})  # never raises: required is always False

        # No default => no pre-filled value, still optional.
        no_default = boolean("flag")
        assert no_default.required is False
        assert no_default.defaults == {}

    def test_raw_object(self):
        from waste_collection_schedule.config_params import raw_object, validate

        p = raw_object("params", label="Parameters")
        assert p.widget == "object"
        assert p.fields["params"] == "Parameters"
        assert p.required is False
        validate([p], {})  # optional, absent value passes

        m = raw_object("headers", optional=False)
        assert m.required is True
        from waste_collection_schedule.exceptions import SourceArgumentRequired

        with pytest.raises(SourceArgumentRequired):
            validate([m], {})
        validate([m], {"headers": {"X-Test": "1"}})

    def test_multilingual_labels(self):
        from waste_collection_schedule.config_params import coords

        p = coords()
        for lang in ["en", "de", "fr", "it"]:
            assert lang in p.labels, f"Missing {lang} labels for coords"

    def test_cascading_select_declares_ordered_levels(self):
        from waste_collection_schedule.config_params import cascading_select

        p = cascading_select(
            ("f_id_kommune", "Kommune"),
            ("f_id_bezirk", "Bezirk"),
            "f_id_strasse",
        )
        assert p.widget == "cascading_select"
        # Ordered levels; a bare name gets a title-cased label.
        assert list(p.fields) == ["f_id_kommune", "f_id_bezirk", "f_id_strasse"]
        assert p.fields["f_id_kommune"] == "Kommune"
        assert p.fields["f_id_strasse"] == "F Id Strasse"
        # Levels are individually optional (the cascade shape is data-dependent).
        assert p.required is False


class TestRegions:
    """The structure-plus-regions model (Region / region() / legacy adapter)."""

    def test_region_factory_collects_params(self):
        from waste_collection_schedule.regions import Region, region

        r = region("Mulhouse", commune="Mulhouse", quartier="Centre Ville")
        assert isinstance(r, Region)
        assert r.title == "Mulhouse"
        assert r.params == {"commune": "Mulhouse", "quartier": "Centre Ville"}
        assert r.url is None and r.country is None

    def test_region_display_overrides(self):
        from waste_collection_schedule.regions import region

        r = region("Somewhere", url="https://x.example", country="fr", code="42")
        assert r.url == "https://x.example"
        assert r.country == "fr"
        assert r.params == {"code": "42"}

    def test_from_extra_info_adapts_legacy_dicts(self):
        from waste_collection_schedule.regions import Region, from_extra_info

        regions = from_extra_info(
            [
                {"title": "A", "default_params": {"city": "A"}},
                {"title": "B", "url": "https://b.example", "country": "de"},
            ]
        )
        assert regions == [
            Region(title="A", params={"city": "A"}),
            Region(title="B", params={}, url="https://b.example", country="de"),
        ]
        # Accepts a callable (legacy EXTRA_INFO could be a function) and empties.
        assert from_extra_info(list) == []
        assert from_extra_info(None) == []


class TestDisplayLanguage:
    """Collection.type localises to the language bound to it, never to a
    process-wide setting (#7025)."""

    def test_collection_type_follows_bound_display_language(self):
        from waste_collection_schedule import waste_types as w
        from waste_collection_schedule.collection import Collection

        day = datetime.date(2026, 1, 1)
        c = Collection(date=day, waste_type=w.GENERAL_WASTE)
        # Default is English.
        assert c.display_language == "en"
        assert c.type == "General Waste"
        # A French instance sees the French canonical name.
        c.set_display_language("fr")
        assert c.type == "Ordures ménagères"
        # A full locale falls back to the base language.
        c.set_display_language("de-DE")
        assert c.display_language == "de"
        assert c.type == "Restmüll"
        # An unsupported language falls back to English, as does None.
        c.set_display_language("cs")
        assert c.type == "General Waste"
        c.set_display_language(None)
        assert c.type == "General Waste"
        # Binding one collection leaves every other one alone.
        assert Collection(date=day, waste_type=w.GENERAL_WASTE).type == (
            "General Waste"
        )

    def test_display_name_takes_the_language_explicitly(self):
        from waste_collection_schedule import waste_types as w

        assert w.display_name(w.PAPER) == w.PAPER.names["en"]
        assert w.display_name(w.PAPER, "de") == w.PAPER.names["de"]
        assert w.display_name(w.PAPER, "fr-CA") == w.PAPER.names["fr"]
        assert w.display_name(w.PAPER, "cs") == w.PAPER.names["en"]
        assert w.display_name(w.PAPER, None) == w.PAPER.names["en"]
        nameless = w.WasteType(id="x", icon="mdi:x", color="#000000", names={})
        assert w.display_name(nameless, "de") == "x"

    def test_no_process_wide_display_language(self):
        """The module-global and its setter are gone; nothing can leak a
        language across entries or threads through waste_types."""
        from waste_collection_schedule import waste_types as w

        assert not hasattr(w, "_display_language")
        assert not hasattr(w, "set_display_language")

    def test_waste_type_ui_name_matches_collection_type(self):
        """The name the config flow offers for a WASTE_TYPE must match the
        label its Collections carry at runtime, in the same language.

        Hardcoding the English name instead (the pre-fix behaviour) meant a
        non-English instance was offered an English duplicate of a type already
        fetched under its localised name, which then became an empty extra
        sensor (v3 beta feedback, #6561).
        """
        from waste_collection_schedule import waste_types as w
        from waste_collection_schedule.collection import Collection

        day = datetime.date(2026, 1, 1)
        for wt in (w.GENERAL_WASTE, w.RECYCLABLES, w.PAPER):
            offered = w.display_name(wt, "de")  # what the config flow offers
            fetched = Collection(date=day, waste_type=wt)
            fetched.set_display_language("de")
            assert offered == fetched.type
            assert offered != wt.names["en"]

    @staticmethod
    def _shell(language=None, barrier=None):
        from waste_collection_schedule import waste_types as w
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import SourceShell

        class _Source:
            def fetch(self):
                if barrier is not None:
                    # both fetches are in flight at once
                    barrier.wait(timeout=5)
                return [
                    Collection(date=datetime.date(2026, 1, 1), waste_type=wt)
                    for wt in (w.GENERAL_WASTE, w.PAPER)
                ]

        kwargs = {} if language is None else {"display_language": language}
        return SourceShell(
            source=_Source(),
            customize={},
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id=f"test-{language}",
            day_offset=0,
            **kwargs,
        )

    def test_concurrent_shells_keep_their_own_language(self):
        """Two entries with different languages fetched at the same time on
        worker threads each get their own labels."""
        import threading
        from concurrent.futures import ThreadPoolExecutor

        from waste_collection_schedule import waste_types as w

        for _ in range(20):
            barrier = threading.Barrier(2)
            de = self._shell("de", barrier)
            fr = self._shell("fr", barrier)
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert all(pool.map(lambda s: s.fetch(), (de, fr)))
            assert [e.type for e in de._entries] == [
                w.GENERAL_WASTE.names["de"],
                w.PAPER.names["de"],
            ]
            assert [e.type for e in fr._entries] == [
                w.GENERAL_WASTE.names["fr"],
                w.PAPER.names["fr"],
            ]
            assert [e.type for e in de._sensor_entries] == [e.type for e in de._entries]

    def test_executor_fetch_uses_the_configured_language(self):
        """Home Assistant sets the language on the event loop and fetches via
        run_in_executor, which does not carry context into the worker thread
        (why a ContextVar would not do); the shell attribute does."""
        import asyncio

        from waste_collection_schedule import waste_types as w

        async def setup_and_fetch():
            shell = self._shell()
            shell.set_display_language("de")  # event loop, like init_ui
            loop = asyncio.get_running_loop()
            assert await loop.run_in_executor(None, shell.fetch)
            return shell

        shell = asyncio.run(setup_and_fetch())
        assert shell.display_language == "de"
        assert [e.type for e in shell._entries] == [
            w.GENERAL_WASTE.names["de"],
            w.PAPER.names["de"],
        ]
        assert shell.get_collection_type_name("paper") == w.PAPER.names["de"]

    def test_shell_defaults_to_english_and_relabels_on_language_change(self):
        from waste_collection_schedule import waste_types as w

        shell = self._shell()
        assert shell.display_language == "en"
        assert shell.fetch()
        assert shell._entries[0].type == "General Waste"
        shell_cs = self._shell("cs")
        assert shell_cs.fetch()
        assert shell_cs._entries[0].type == "General Waste"  # English fallback
        # A reload after the UI language changed re-renders without a fetch.
        shell.set_display_language("nl-BE")
        assert shell._entries[0].type == w.GENERAL_WASTE.names["nl"]
        assert shell._sensor_entries[0].type == w.GENERAL_WASTE.names["nl"]

    def test_customize_matches_the_name_in_the_shell_language(self):
        """The config flow stores customize keys as localised names; the shell
        matches them in its own language even when fetching on a thread."""
        import threading

        from waste_collection_schedule import waste_types as w
        from waste_collection_schedule.source_shell import Customize

        shell = self._shell("de")
        key = w.PAPER.names["de"]
        shell._customize = {key: Customize(key, alias="Blaue Tonne")}
        worker = threading.Thread(target=shell.fetch)
        worker.start()
        worker.join()
        assert [e.type for e in shell._entries] == [
            w.GENERAL_WASTE.names["de"],
            "Blaue Tonne",
        ]

    def test_raw_label_matching_the_display_name_is_hidden_per_language(self):
        """carry_raw_label hides a label that repeats the canonical name in the
        bound language, decided at render time since the transformer runs in
        fetch() without a language."""
        from waste_collection_schedule import waste_types as w
        from waste_collection_schedule.collection import Collection

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=w.GENERAL_WASTE)
        c.set_description_from_raw_label("Restmüll")
        assert c.description == "Restmüll"  # English UI: worth showing
        assert c.as_dict()["description"] == "Restmüll"
        c.set_display_language("de")
        assert c.description is None  # German UI: repeats the label
        assert "description" not in c.as_dict()
        # A source's own description is never hidden.
        c.set_description("Restmüll")
        assert c.description == "Restmüll"

    @pytest.mark.parametrize("genuine_first", [False, True])
    def test_equal_genuine_description_survives_language_change(self, genuine_first):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        fallback = Collection(datetime.date(2026, 1, 1), GENERAL_WASTE)
        fallback.set_description_from_raw_label("Restmüll")
        genuine = Collection(datetime.date(2026, 1, 1), GENERAL_WASTE)
        genuine.set_description("Restmüll")
        kept, other = (genuine, fallback) if genuine_first else (fallback, genuine)
        kept._merge_description(other)
        kept.set_display_language("de")
        assert kept.description == "Restmüll"
        assert not kept.description_is_raw_label_fallback

    @pytest.mark.parametrize("initial,changed", [("en", "de"), ("de", "en")])
    def test_language_change_rebuilds_merged_descriptions(self, initial, changed):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        def fetch():
            entries = []
            for label in ("Restmüll", "Spartonne Restmüll"):
                entry = Collection(datetime.date(2026, 1, 1), GENERAL_WASTE)
                entry.set_description_from_raw_label(label)
                entries.append(entry)
            return entries

        shell = self._shell(initial)
        shell._source = SimpleNamespace(fetch=fetch)
        shell._ignore_duplicates = True
        assert shell.fetch()
        shell.set_display_language(changed)
        rebound = [e.as_dict() for e in shell._entries]
        assert shell.fetch()
        assert [e.as_dict() for e in shell._entries] == rebound
        assert len(shell._sensor_entries) == 2

    def test_language_change_waits_for_fetch_publication(self, monkeypatch):
        import threading
        from concurrent.futures import ThreadPoolExecutor

        from waste_collection_schedule.collection import Collection

        binding = threading.Event()
        release = threading.Event()
        changing = threading.Event()
        changed = threading.Event()
        original = Collection.set_display_language
        shell = self._shell("en")

        def bind(entry, language):
            if not binding.is_set():
                binding.set()
                assert release.wait(5)
            original(entry, language)

        def change():
            changing.set()
            shell.set_display_language("de")
            changed.set()

        monkeypatch.setattr(Collection, "set_display_language", bind)
        with ThreadPoolExecutor(max_workers=2) as pool:
            fetched = pool.submit(shell.fetch)
            try:
                assert binding.wait(5)
                setter = pool.submit(change)
                assert changing.wait(5)
                assert not changed.wait(0.1)
            finally:
                release.set()
            assert fetched.result(timeout=5)
            setter.result(timeout=5)
        assert shell.display_language == "de"
        assert all(
            e.display_language == "de"
            for e in [*shell._entries, *shell._sensor_entries]
        )

    def test_language_can_change_while_provider_is_blocked(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor

        fetching = threading.Event()
        release = threading.Event()
        shell = self._shell("en")
        original = shell._source.fetch

        def fetch():
            fetching.set()
            assert release.wait(5)
            return original()

        shell._source = SimpleNamespace(fetch=fetch)
        with ThreadPoolExecutor(max_workers=2) as pool:
            fetched = pool.submit(shell.fetch)
            try:
                assert fetching.wait(5)
                pool.submit(shell.set_display_language, "de").result(timeout=2)
            finally:
                release.set()
            assert fetched.result(timeout=5)
        assert all(e.display_language == "de" for e in shell._entries)


class TestAwbEsDeCadence:
    """awb_es_de keeps only the resident's Restmüll cadence (#6926).

    The Esslingen calendar carries both the 2-weekly and the 4-weekly
    general-waste series; a household follows one. The optional
    ``restmuell_cadence`` argument drops the other so the general-waste sensor
    is not the two cadences merged.
    """

    def test_helper_drops_only_the_other_cadence(self):
        from waste_collection_schedule.source.awb_es_de import (
            _is_unselected_restmuell,
        )

        assert _is_unselected_restmuell("Restmüll 2-wöchentlich", "4-wöchentlich")
        assert not _is_unselected_restmuell("Restmüll 4-wöchentlich", "4-wöchentlich")
        # A plain Restmüll line and every non-Restmüll type are always kept.
        assert not _is_unselected_restmuell("Restmüll", "4-wöchentlich")
        assert not _is_unselected_restmuell("Biotonne", "4-wöchentlich")

    def test_cadence_is_an_optional_dropdown(self):
        from waste_collection_schedule.source.awb_es_de import Source

        cadence = next(p for p in Source.PARAMS if "restmuell_cadence" in p.fields)
        assert cadence.widget == "select"
        assert cadence.options == ["2-wöchentlich", "4-wöchentlich"]
        assert cadence.required is False


class TestMpdcGovtNzCalendarFiltering:
    """MPDC's town calendars must publish only their two collection events."""

    def test_normalises_known_variants_filters_community_events_and_fans_out(self):
        from waste_collection_schedule import waste_types as wt
        from waste_collection_schedule.source.mpdc_govt_nz import Source

        day = datetime.date(2026, 1, 2)
        rows = [
            (day, "Rubbish and food scraps collection"),
            (day, "Recycling, glass, and food scraps collection*"),
            (day, "Recycling, glass and food scraps collection"),
            (day, "Hapori Hauora - Morrinsville"),
            (day, "Rubbish collection changed"),
        ]

        processed = list(Source.preprocess(rows, None))
        assert processed == [
            (day, "Rubbish and food scraps collection"),
            (day, "Recycling, glass, and food scraps collection"),
            (day, "Recycling, glass, and food scraps collection"),
        ]

        transformed = [
            collection for row in processed for collection in Source.transform(row)
        ]
        assert [collection.waste_type for collection in transformed] == [
            wt.GENERAL_WASTE,
            wt.FOOD_WASTE,
            wt.RECYCLABLES,
            wt.GLASS,
            wt.FOOD_WASTE,
            wt.RECYCLABLES,
            wt.GLASS,
            wt.FOOD_WASTE,
        ]


class TestToulouseStreetSections:
    @staticmethod
    def _record(flux, schedule, lat, start=1.435, end=1.437):
        return {
            "flux": flux,
            "infobulle_pdi": schedule,
            "geo_shape": {
                "geometry": {
                    "type": "MultiLineString",
                    "coordinates": [[[start, lat], [end, lat]]],
                }
            },
        }

    def _source(
        self, *, latitude=43.6137, conflicting=False, garden_sectors=(), **args
    ):
        from waste_collection_schedule.source.toulouse_metropole_fr import Source

        household = "Ordure ménagère"
        recycling = "Collecte sélective"
        source = Source(location={"longitude": 1.436, "latitude": latitude}, **args)
        source._session = MagicMock()
        source._session.get.side_effect = [
            MagicMock(
                **{
                    "json.return_value": {
                        "results": [
                            self._record(household, "Jeudi", 43.5884),
                            self._record(household, "Mardi", 43.6138, 1.436, 1.437),
                            self._record(household, "Lundi", 43.6137),
                            self._record(
                                household,
                                "Vendredi" if conflicting else "Le lundi",
                                43.6137,
                            ),
                        ]
                    }
                }
            ),
            MagicMock(
                **{
                    "json.return_value": {
                        "results": [
                            self._record(recycling, "Vendredi", 43.5884),
                            self._record(recycling, "Jeudi", 43.61372),
                        ]
                    }
                }
            ),
            MagicMock(**{"json.return_value": {"results": list(garden_sectors)}}),
        ]
        return source

    @pytest.mark.parametrize(
        ("schedule", "expected"),
        [
            # Saint-Jean, Blagnac sector 3 and Blagnac sector 1 calendars.
            (
                "Jeudi semaine paire",
                ["2027-01-07", "2027-01-21", "2027-02-04", "2027-02-18"],
            ),
            (
                "Mercredi semaine paire",
                ["2027-01-06", "2027-01-20", "2027-02-03", "2027-02-17"],
            ),
            (
                "Mercredi semaine impaire",
                ["2026-12-30", "2027-01-13", "2027-01-27", "2027-02-10"],
            ),
        ],
    )
    @freeze_time("2026-12-27")
    def test_fortnightly_rounds_continue_across_the_53_week_year(
        self, schedule, expected
    ):
        from waste_collection_schedule.source.toulouse_metropole_fr import Source

        source = Source(street_name="Rue Fernand Léger")
        source._session = MagicMock()
        source._session.get.return_value.json.return_value = {
            "results": [{"flux": "Collecte sélective", "infobulle_pdi": schedule}]
        }
        assert [entry.date.isoformat() for entry in source.fetch()] == expected

    def test_selects_closest_line_for_each_collection_type(self):
        source = self._source()
        entries = source.fetch()
        assert {(e.waste_type.id, e.date.weekday()) for e in entries} == {
            ("general_waste", 0),
            ("recyclables", 3),
        }
        assert len(entries) == 16
        *street_requests, garden_request = source._session.get.call_args_list
        assert len(street_requests) == 2
        for request in street_requests:
            assert request.args[0].endswith("/records")
            assert request.kwargs["params"] == {
                "where": ("within_distance(geo_shape,geom'POINT(1.436 43.6137)',100m)"),
                "limit": 100,
                "select": "libelle_voie,geo_shape,infobulle_pdi,flux",
            }
        assert garden_request.args[0].endswith("/dppd_collecte_dv/records")
        assert garden_request.kwargs["params"]["where"] == (
            "intersects(geo_shape,geom'POINT(1.436 43.6137)')"
        )

    @staticmethod
    def _garden_sector():
        return {
            "forfait_payant_jours_collecte": "Lundi semaine paire",
            "forfait_payant_sans_collecte": "Semaines 32 - 33 - 51 et 52",
            "forfait_gratuit_mars": "11/03/2027",
            "forfait_gratuit_avril": "08/04/2027",
            "forfait_gratuit_mai": "06/05/2027",
            "forfait_gratuit_juin": "03/06/2027",
            "forfait_gratuit_octobre": "07/10/2027",
            "forfait_gratuit_novembre": "04/11/2027",
        }

    @freeze_time("2027-01-01")
    def test_free_garden_plan_uses_all_six_published_dates(self):
        sector = self._garden_sector()
        source = self._source(garden_sectors=[sector, sector])
        assert [
            entry.date.isoformat()
            for entry in source.fetch()
            if entry.waste_type.id == "garden_waste"
        ] == [
            "2027-03-11",
            "2027-04-08",
            "2027-05-06",
            "2027-06-03",
            "2027-10-07",
            "2027-11-04",
        ]

    @freeze_time("2026-07-26")
    def test_paid_garden_plan_respects_parity_and_skips_cancelled_weeks(self):
        source = self._source(
            garden_sectors=[self._garden_sector()], garden_waste_plan="paid"
        )
        assert [
            entry.date.isoformat()
            for entry in source.fetch()
            if entry.waste_type.id == "garden_waste"
        ] == ["2026-08-17", "2026-08-31", "2026-09-14"]

    def test_disabled_garden_plan_does_not_fetch_garden_data(self):
        source = self._source(garden_waste_plan="none")
        assert {entry.waste_type.id for entry in source.fetch()} == {
            "general_waste",
            "recyclables",
        }
        assert source._session.get.call_count == 2

    def test_rejects_overlapping_garden_sectors_with_different_dates(self):
        from waste_collection_schedule.exceptions import SourceArgumentException

        sector = self._garden_sector()
        source = self._source(
            garden_sectors=[sector, {**sector, "forfait_gratuit_mars": "15/03/2027"}]
        )
        with pytest.raises(SourceArgumentException, match="Garden waste sectors"):
            source.fetch()

    def test_legacy_street_name_still_fetches_only_the_original_calendars(self):
        from waste_collection_schedule.source.toulouse_metropole_fr import Source

        source = Source(street_name="Rue de la Paix")
        source._session = MagicMock()
        source._session.get.side_effect = [
            MagicMock(
                **{
                    "json.return_value": {
                        "results": [{"flux": flux, "infobulle_pdi": day}]
                    }
                }
            )
            for flux, day in [
                ("Ordure ménagère", "Lundi"),
                ("Collecte sélective", "Jeudi"),
            ]
        ]
        assert {(e.waste_type.id, e.date.weekday()) for e in source.fetch()} == {
            ("general_waste", 0),
            ("recyclables", 3),
        }
        assert source._session.get.call_count == 2
        assert all(
            request.kwargs["params"]["refine"] == 'libelle_voie:"Rue de la Paix"'
            for request in source._session.get.call_args_list
        )

    @pytest.mark.parametrize(
        ("latitude", "conflicting", "message"),
        [(43.62, False, "within 100 m"), (43.6137, True, "different schedules")],
    )
    def test_rejects_unresolvable_map_point(self, latitude, conflicting, message):
        from waste_collection_schedule.exceptions import SourceArgumentException

        with pytest.raises(SourceArgumentException, match=message) as error:
            self._source(latitude=latitude, conflicting=conflicting).fetch()
        assert error.value.argument == "location"


class TestKriftelDeYearChange:
    """Around New Year the Kriftel page lists two years of calendars at once."""

    @staticmethod
    def _calendar(*events):
        rows = "".join(
            f"BEGIN:VEVENT\nDTSTART;VALUE=DATE:{day}\nSUMMARY:{title}\nEND:VEVENT\n"
            for day, title in events
        )
        return f"BEGIN:VCALENDAR\nVERSION:2.0\n{rows}END:VCALENDAR\n"

    @freeze_time("2027-12-20")
    def test_every_year_of_the_district_is_merged(self):
        from waste_collection_schedule.source.kriftel_de import Source

        page = "https://www.kriftel.de/rathaus-politik/verwaltung/abfall/"
        files = {
            "2027-1-3": self._calendar(("20271222", "Hausmüll")),
            "2028-1-3": self._calendar(
                ("20280104", "Hausmüll"), ("20280107", "Christbaumsammlung")
            ),
            "2027-2": self._calendar(("20271223", "Biomüll")),
        }
        links = [  # the 2028 file is listed twice, under a second access token
            ("2027-1-3", "Abfallkalender 2027 (1+3).ics", "cid=a"),
            ("2028-1-3", "Abfallkalender 2028 (1 + 3).ics", "cid=b"),
            ("2028-1-3", "Abfallkalender 2028 (1 + 3).ics", "cid=c"),
            ("2027-2", "Abfallkalender 2027 (2).ics", "cid=d"),
        ]
        html = "".join(
            f'<a href="{name}.ics?{cid}" title="iCalendar-Datei „{title}“">x</a>'
            for name, title, cid in links
        )
        responses = {page: html}
        responses.update({f"{page}{n}.ics?{c}": files[n] for n, _, c in links})

        def get(url, **_):
            return MagicMock(text=responses[url], raise_for_status=MagicMock())

        source = Source(district="3")
        source._session = MagicMock(get=get)
        entries = source.fetch()

        assert [(e.date.isoformat(), e.waste_type.id) for e in entries] == [
            ("2027-12-22", "general_waste"),
            ("2028-01-04", "general_waste"),
            ("2028-01-07", "garden_waste"),
        ]


class TestConfigParamValidation:
    """Defaults, alternatives, and validate() rules for ConfigParam."""

    def test_text_field_default_makes_optional(self):
        from waste_collection_schedule.config_params import api_key, text_field

        p = text_field("key", default="EMBEDDED")
        assert p.required is False
        assert p.defaults == {"key": "EMBEDDED"}
        # No default => required, no defaults recorded.
        assert text_field("key").required is True
        assert text_field("key").defaults == {}
        # api_key wraps text_field with the same default behaviour.
        assert api_key(default="X").defaults == {"api_key": "X"}

    def test_optional_without_default(self):
        from waste_collection_schedule.config_params import (
            dropdown,
            text_field,
            validate,
        )

        # optional=True makes a field optional with no pre-filled value.
        p = text_field("strasse", optional=True)
        assert p.required is False
        assert p.defaults == {}
        assert dropdown("day", ["Mon"], optional=True).required is False
        # An optional field absent from the values passes validation.
        validate([p], {})

    def test_apply_defaults_fills_only_missing(self):
        from waste_collection_schedule.config_params import apply_defaults, text_field

        params = [text_field("key", default="EMBEDDED")]
        # Missing/empty fields get the default; a supplied value is kept.
        assert apply_defaults(params, {}) == {"key": "EMBEDDED"}
        assert apply_defaults(params, {"key": ""}) == {"key": "EMBEDDED"}
        assert apply_defaults(params, {"key": "mine"}) == {"key": "mine"}

    def test_apply_defaults_fills_optional_fields_with_none(self):
        """Every declared field is a key, so an unset optional one reads as None."""
        from waste_collection_schedule.config_params import (
            apply_defaults,
            city,
            street,
        )

        params = [city(), street(optional=True)]
        assert apply_defaults(params, {"city": "Perth"}) == {
            "city": "Perth",
            "street": None,
        }
        # An empty string counts as unset for an optional field too.
        assert apply_defaults(params, {"city": "Perth", "street": ""}) == {
            "city": "Perth",
            "street": None,
        }
        # A supplied value survives.
        assert apply_defaults(params, {"city": "Perth", "street": "Hay St"}) == {
            "city": "Perth",
            "street": "Hay St",
        }

    def test_apply_defaults_keeps_a_declared_empty_string(self):
        """A declared default survives the None-filling pass, even when it is "".

        The two passes disagreed about what ``""`` means. The None-filling pass
        reads it as "the config flow submitted an empty text box", which is
        right for a field with no default and wrong for one that was handed
        ``""`` on purpose a moment earlier. ``text_field(..., default="")`` was
        therefore unreachable, and 15 sources meaning "send an empty field" sent
        no field at all, because ``requests`` drops a None form value (#7138).
        """
        from waste_collection_schedule.config_params import (
            apply_defaults,
            house_number,
            text_field,
        )

        params = [
            text_field("address_suffix", "Address suffix", default=""),
            house_number(optional=True),
        ]
        prepared = apply_defaults(params, {})
        assert prepared["address_suffix"] == ""
        # A field with no declared default still reads as None.
        assert prepared["house_number"] is None
        # An empty submission reads as the default, not as None.
        assert apply_defaults(params, {"address_suffix": ""})["address_suffix"] == ""
        assert apply_defaults(params, {"address_suffix": "a"})["address_suffix"] == "a"

    def test_coercion_comes_from_the_concept(self):
        """A term's coerce reaches params without the source asking for it."""
        from waste_collection_schedule.config_params import (
            apply_coercions,
            house_number,
            street_address,
            uprn,
        )

        params = [uprn(), street_address(), house_number()]
        prepared = apply_coercions(
            params,
            # YAML types an unquoted UPRN as an int, and a pasted address keeps
            # its whitespace.
            {"uprn": 100012345678, "address": "  1 High St  ", "house_number": 4},
        )
        assert prepared == {
            "uprn": "100012345678",
            "address": "1 High St",
            "house_number": "4",
        }

    def test_coercion_skips_none(self):
        """An unset optional field stays None rather than becoming "None"."""
        from waste_collection_schedule.config_params import (
            apply_coercions,
            apply_defaults,
            house_number,
        )

        params = [house_number(optional=True)]
        prepared = apply_coercions(params, apply_defaults(params, {}))
        assert prepared == {"house_number": None}

    def test_text_field_coerce_is_the_escape_hatch(self):
        """A provider-specific normalisation can live on the one field."""
        from waste_collection_schedule.config_params import apply_coercions, text_field

        params = [text_field("ref", "Reference", coerce=lambda v: str(v).zfill(12))]
        assert apply_coercions(params, {"ref": 42}) == {"ref": "000000000042"}

    def test_district_and_county_are_distinguishable_in_english(self):
        """They are opposite ends of one hierarchy, so the labels must differ."""
        from waste_collection_schedule.field_terms import COUNTY, DISTRICT

        assert DISTRICT.labels["en"] != COUNTY.labels["en"]
        # and each still means what its other languages say it means
        assert DISTRICT.labels["de"] == "Ortsteil"
        assert COUNTY.labels["de"] == "Landkreis"

    def test_apply_defaults_does_not_invent_required_fields(self):
        """A required field stays absent, so validate() can still catch it."""
        from waste_collection_schedule.config_params import apply_defaults, city

        assert apply_defaults([city()], {}) == {}

    def test_apply_defaults_fills_alternatives_groups_with_none(self):
        """An alternatives param is non-required, so every member becomes a key.

        validate() still rejects a filled-in None, because None is not a provided
        value for the purpose of choosing a group.
        """
        from waste_collection_schedule.config_params import (
            alternatives,
            apply_defaults,
            postcode,
            uprn,
            validate,
        )
        from waste_collection_schedule.exceptions import (
            SourceArgumentExceptionMultiple,
        )

        params = [alternatives([uprn()], [postcode()])]
        prepared = apply_defaults(params, {"uprn": "100012345678"})
        assert prepared["uprn"] == "100012345678"
        assert prepared["postcode"] is None
        validate(params, prepared)  # exactly one group provided

        with pytest.raises(SourceArgumentExceptionMultiple):
            validate(params, apply_defaults(params, {}))

    def test_validate_required_raises_when_missing(self):
        from waste_collection_schedule.config_params import uprn, validate
        from waste_collection_schedule.exceptions import SourceArgumentRequired

        with pytest.raises(SourceArgumentRequired):
            validate([uprn()], {})

    def test_alternatives_declares_union_and_groups(self):
        from waste_collection_schedule.config_params import (
            alternatives,
            postcode,
            text_field,
            uprn,
        )

        p = alternatives([uprn()], [postcode(), text_field("house")])
        assert p.widget == "alternatives"
        assert p.required is False
        # Every field of every group is declared (so __init__ accepts them).
        assert set(p.fields) == {"uprn", "postcode", "house"}
        assert p.groups == (("uprn",), ("postcode", "house"))

    def test_validate_alternatives_requires_exactly_one_full_group(self):
        from waste_collection_schedule.config_params import (
            alternatives,
            postcode,
            text_field,
            uprn,
            validate,
        )
        from waste_collection_schedule.exceptions import (
            SourceArgumentExceptionMultiple,
        )

        params = [alternatives([uprn()], [postcode(), text_field("house")])]
        # One full group satisfies validation.
        validate(params, {"uprn": "123"})
        validate(params, {"postcode": "AB1", "house": "5"})
        # No group, or only a partial group, fails.
        with pytest.raises(SourceArgumentExceptionMultiple):
            validate(params, {})
        with pytest.raises(SourceArgumentExceptionMultiple):
            validate(params, {"postcode": "AB1"})


# =====================================================================
# 4. Pipeline orchestration (BaseSource)
# =====================================================================


class TestBaseSourcePipeline:
    """BaseSource fetch → retrieve → parse → classify orchestration."""

    def _make_source_class(self, records, classify_fn):
        """Create a BaseSource subclass with mocked retrieve/parse."""
        from waste_collection_schedule.base_source import BaseSource

        class TestSource(BaseSource):
            TITLE = "Test"
            COUNTRY = "au"

            def __init__(self):
                pass

            def retrieve(self, source):
                return MagicMock()  # mock response

            def parse(self, response, source=None):
                return records

            classify = classify_fn

        return TestSource

    def test_full_pipeline(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        def classify(self, record):
            return Collection(
                date=datetime.date(2026, 1, int(record["day"])),
                waste_type=GENERAL_WASTE,
            )

        Source = self._make_source_class([{"day": "1"}, {"day": "15"}], classify)
        results = Source().fetch()
        assert len(results) == 2
        assert all(isinstance(r, Collection) for r in results)
        assert results[0].date == datetime.date(2026, 1, 1)
        assert results[1].date == datetime.date(2026, 1, 15)

    def test_classify_returning_none_skips_record(self):
        def classify(self, record):
            if record.get("skip"):
                return None
            from waste_collection_schedule.collection import Collection
            from waste_collection_schedule.waste_types import GENERAL_WASTE

            return Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)

        Source = self._make_source_class([{"skip": True}, {"skip": False}], classify)
        results = Source().fetch()
        assert len(results) == 1

    def test_empty_records_returns_empty(self):
        Source = self._make_source_class([], lambda self, r: None)
        assert Source().fetch() == []

    def test_none_records_returns_empty(self):
        Source = self._make_source_class(None, lambda self, r: None)
        assert Source().fetch() == []

    def test_single_dict_record_wrapped_in_list(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import RECYCLABLES

        def classify(self, record):
            return Collection(date=datetime.date(2026, 3, 1), waste_type=RECYCLABLES)

        Source = self._make_source_class({"single": "record"}, classify)
        results = Source().fetch()
        assert len(results) == 1

    def test_override_retrieve(self):
        """Source can override retrieve to use a different HTTP method."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        call_log = []

        class CustomSource(BaseSource):
            TITLE = "Custom"

            def __init__(self):
                pass

            def retrieve(self, source):
                call_log.append("custom_retrieve")
                return MagicMock()

            def parse(self, response, source=None):
                return [{"date": "2026-01-01"}]

            def classify(self, record):
                return Collection(
                    date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE
                )

        CustomSource().fetch()
        assert "custom_retrieve" in call_log

    def test_override_parse(self):
        """Source can override parse to handle custom response formats."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        class CustomSource(BaseSource):
            TITLE = "Custom"

            def __init__(self):
                pass

            def retrieve(self, source):
                return "raw,csv,data"

            def parse(self, response, source=None):
                return [{"val": v} for v in response.split(",")]

            def classify(self, record):
                return Collection(
                    date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE
                )

        results = CustomSource().fetch()
        assert len(results) == 3

    def test_override_parse_date(self):
        """Source can override parse_date for custom date formats."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.date_parsers import for_format
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        class CustomSource(BaseSource):
            TITLE = "Custom"
            parse_date = for_format("%d.%m.%Y")

            def __init__(self):
                pass

            def retrieve(self, source):
                return MagicMock()

            def parse(self, response, source=None):
                return [{"date": "10.04.2026"}]

            def classify(self, record):
                date = self.parse_date(record["date"])
                return Collection(date=date, waste_type=GENERAL_WASTE)

        results = CustomSource().fetch()
        assert results[0].date == datetime.date(2026, 4, 10)

    def test_transformer_used_when_set(self):
        """When transformer is declared, fetch() uses it instead of classify()."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        class TestSource(BaseSource):
            transform = JsonTransformer(
                date_key="date",
                type_key="bin",
                type_value_map={"refuse": GENERAL_WASTE},
            )

            def __init__(self):
                pass

            def retrieve(self, source):
                return MagicMock()

            def parse(self, response, source=None):
                return [{"date": "2026-03-01", "bin": "refuse"}]

        results = TestSource().fetch()
        assert len(results) == 1
        assert results[0].date == datetime.date(2026, 3, 1)
        assert results[0].waste_type is GENERAL_WASTE

    def test_fetch_flattens_transformer_list_into_separate_collections(self):
        """A list-valued mapping (combined round) becomes several collections."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GLASS, PAPER, RECYCLABLES

        class TestSource(BaseSource):
            transform = JsonTransformer(
                date_key="date",
                type_key="type",
                type_value_map={"V / PC": [GLASS, PAPER], "PMC": RECYCLABLES},
            )

            def __init__(self):
                pass

            def retrieve(self, source):
                return MagicMock()

            def parse(self, response, source=None):
                return [
                    {"date": "2026-03-01", "type": "V / PC"},
                    {"date": "2026-03-08", "type": "PMC"},
                ]

        results = TestSource().fetch()
        # One combined row -> two collections; one scalar row -> one. Total 3.
        assert len(results) == 3
        by_date = {}
        for c in results:
            by_date.setdefault(c.date.isoformat(), []).append(c.waste_type.id)
        assert by_date["2026-03-01"] == ["glass", "paper"]
        assert by_date["2026-03-08"] == ["recyclables"]

    def test_fetch_flattens_classify_list(self):
        """classify() may also return a list, which fetch flattens."""
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.waste_types import GLASS, PAPER

        def classify(self, record):
            d = datetime.date(2026, 1, int(record["day"]))
            return [
                Collection(date=d, waste_type=GLASS),
                Collection(date=d, waste_type=PAPER),
            ]

        Source = self._make_source_class([{"day": "1"}], classify)
        results = Source().fetch()
        assert [c.waste_type.id for c in results] == ["glass", "paper"]

    def test_waste_types_derived_from_transformer(self):
        """WASTE_TYPES is auto-derived from transformer.waste_types."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        class TestSource(BaseSource):
            transform = JsonTransformer(
                date_key="date",
                type_key="bin",
                type_value_map={"refuse": GENERAL_WASTE, "recycling": RECYCLABLES},
            )

        assert TestSource.WASTE_TYPES == [GENERAL_WASTE, RECYCLABLES]

    def test_waste_types_derived_includes_combined_round_members(self):
        """A list-valued mapping contributes each of its types to WASTE_TYPES."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GLASS, PAPER, RECYCLABLES

        class TestSource(BaseSource):
            transform = JsonTransformer(
                date_key="date",
                type_key="type",
                type_value_map={"V / PC": [GLASS, PAPER], "PMC": RECYCLABLES},
            )

        assert TestSource.WASTE_TYPES == [GLASS, PAPER, RECYCLABLES]

    def test_waste_types_derived_empty_for_a_bare_transformer(self):
        """A transformer with no map derives an empty list, not the catalogue.

        It used to derive ``list(ALL_TYPES)``, so a source that typed purely
        through the shared vocabulary silently claimed every canonical type.
        Claiming everything declares nothing, and the only consumer (the
        config-flow waste-type dropdown) then offered the whole catalogue for
        a provider that collects two. Empty is the honest answer (#7028).
        """
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.transformers import ICSTransformer

        class TestSource(BaseSource):
            transform = ICSTransformer()

        assert TestSource.WASTE_TYPES == []

    def test_waste_types_explicit_overrides_transformer(self):
        """Explicit WASTE_TYPES declaration takes precedence over transformer derivation."""
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import (
            GENERAL_WASTE,
            OTHER,
            RECYCLABLES,
        )

        class TestSource(BaseSource):
            transform = JsonTransformer(
                date_key="date",
                type_key="bin",
                type_value_map={"refuse": GENERAL_WASTE},
            )
            WASTE_TYPES: ClassVar[list] = [GENERAL_WASTE, RECYCLABLES, OTHER]

        assert TestSource.WASTE_TYPES == [GENERAL_WASTE, RECYCLABLES, OTHER]


# =====================================================================
# 4b. Transformers
# =====================================================================


class TestTransformers:
    """JsonTransformer, KeyValueTransformer, ICSTransformer, HtmlTransformer."""

    def test_json_transformer_basic(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer("date", "bin", {"refuse": GENERAL_WASTE})
        record = {"date": "2026-01-15", "bin": "refuse"}
        result = t(record)
        assert result is not None
        assert result.date == datetime.date(2026, 1, 15)
        assert result.waste_type is GENERAL_WASTE

    def test_json_transformer_case_insensitive(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer("date", "bin", {"Refuse": GENERAL_WASTE})
        result = t({"date": "2026-01-15", "bin": "REFUSE"})
        assert result is not None
        assert result.waste_type is GENERAL_WASTE

    def test_json_transformer_missing_date_returns_none(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer("date", "bin", {"refuse": GENERAL_WASTE})
        assert t({"bin": "refuse"}) is None

    def test_json_transformer_unknown_type_is_preserved_not_other(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE, OTHER

        t = JsonTransformer("date", "bin", {"refuse": GENERAL_WASTE})
        result = t({"date": "2026-01-15", "bin": "Frobnitz-Tonne"})
        assert result is not None
        # Unknown labels are preserved verbatim, never collapsed to OTHER.
        assert result.waste_type is not OTHER
        assert result.waste_type.id.startswith("preserved:")
        assert result.type == "Frobnitz-Tonne"

    def test_json_transformer_resolves_known_type_without_map_entry(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import RECYCLABLES

        # No map entry for "Wertstofftonne", but the shared vocabulary resolves it.
        t = JsonTransformer("date", "bin")
        result = t({"date": "2026-01-15", "bin": "Wertstofftonne"})
        assert result is not None
        assert result.waste_type is RECYCLABLES

    def test_json_transformer_unknown_type_emits_warning(self, caplog):
        import logging

        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer("date", "bin", {"refuse": GENERAL_WASTE})
        with caplog.at_level(logging.WARNING):
            t({"date": "2026-01-15", "bin": "mystery_bin"})
        assert any("mystery_bin" in r.message for r in caplog.records)
        assert any("preserving" in r.message for r in caplog.records)

    def test_known_type_does_not_warn(self, caplog):
        import logging

        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer("date", "bin", {"refuse": GENERAL_WASTE})
        with caplog.at_level(logging.WARNING):
            t({"date": "2026-01-15", "bin": "refuse"})
        assert not any("type_value_map" in r.message for r in caplog.records)

    def test_json_transformer_parse_date(self):
        from waste_collection_schedule import date_parsers
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer(
            "date",
            "bin",
            {"refuse": GENERAL_WASTE},
            parse_date=date_parsers.for_format("%d/%m/%Y"),
        )
        result = t({"date": "15/01/2026", "bin": "refuse"})
        assert result.date == datetime.date(2026, 1, 15)

    def test_json_transformer_waste_types_property(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        t = JsonTransformer(
            "date", "bin", {"refuse": GENERAL_WASTE, "recycling": RECYCLABLES}
        )
        assert t.waste_types == [GENERAL_WASTE, RECYCLABLES]

    def test_json_transformer_waste_types_deduplicated(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer(
            "date", "bin", {"black": GENERAL_WASTE, "grey": GENERAL_WASTE}
        )
        assert t.waste_types == [GENERAL_WASTE]

    def test_json_transformer_list_value_yields_multiple_collections(self):
        # A combined round: one raw label -> several types on the same date.
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GLASS, PAPER

        t = JsonTransformer("date", "type", {"V / PC": [GLASS, PAPER]})
        result = t({"date": "2026-01-15", "type": "V / PC"})
        assert isinstance(result, list)
        assert [c.waste_type for c in result] == [GLASS, PAPER]
        # Same date on every emitted collection.
        assert all(c.date == datetime.date(2026, 1, 15) for c in result)

    def test_json_transformer_scalar_value_still_yields_single_collection(self):
        # The scalar path is unchanged: a single Collection, not a list.
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import RECYCLABLES

        t = JsonTransformer("date", "type", {"PMC": RECYCLABLES})
        result = t({"date": "2026-01-15", "type": "PMC"})
        assert isinstance(result, Collection)
        assert result.waste_type is RECYCLABLES

    def test_waste_types_flattens_list_values(self):
        # waste_types reports each member of a combined round, in order, deduped.
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GLASS, PAPER, RECYCLABLES

        t = JsonTransformer(
            "date", "type", {"V / PC": [GLASS, PAPER], "PMC": RECYCLABLES}
        )
        assert t.waste_types == [GLASS, PAPER, RECYCLABLES]

    def test_ics_transformer_list_value_yields_multiple_collections(self):
        from waste_collection_schedule.transformers import ICSTransformer
        from waste_collection_schedule.waste_types import GLASS, PAPER

        t = ICSTransformer({"glass and paper": [GLASS, PAPER]})
        result = t((datetime.date(2026, 3, 1), "Glass and Paper"))
        assert isinstance(result, list)
        assert [c.waste_type for c in result] == [GLASS, PAPER]
        assert all(c.date == datetime.date(2026, 3, 1) for c in result)

    def test_key_value_transformer_basic(self):
        from waste_collection_schedule.transformers import KeyValueTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = KeyValueTransformer("date", "type", {"red": GENERAL_WASTE})
        record = [
            {"name": "date", "value": "2026-01-15"},
            {"name": "type", "value": "red"},
        ]
        result = t(record)
        assert result is not None
        assert result.date == datetime.date(2026, 1, 15)
        assert result.waste_type is GENERAL_WASTE

    def test_key_value_transformer_normalises_whitespace(self):
        from waste_collection_schedule.transformers import KeyValueTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = KeyValueTransformer("date", "type", {"red": GENERAL_WASTE})
        record = [
            {"name": "date", "value": "15  Jan  2026"},
            {"name": "type", "value": "red"},
        ]
        result = t(record)
        assert result is not None
        assert result.date == datetime.date(2026, 1, 15)

    def test_key_value_transformer_missing_date_returns_none(self):
        from waste_collection_schedule.transformers import KeyValueTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = KeyValueTransformer("date", "type", {"red": GENERAL_WASTE})
        assert t([{"name": "type", "value": "red"}]) is None

    def test_ics_transformer_basic(self):
        from waste_collection_schedule.transformers import ICSTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = ICSTransformer({"general waste": GENERAL_WASTE})
        record = (datetime.date(2026, 3, 1), "General Waste")
        result = t(record)
        assert result is not None
        assert result.date == datetime.date(2026, 3, 1)
        assert result.waste_type is GENERAL_WASTE

    def test_html_transformer_basic(self):
        from waste_collection_schedule.transformers import HtmlTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = HtmlTransformer(
            date_getter=lambda el: el["date"],
            type_getter=lambda el: el["type"],
            type_value_map={"refuse": GENERAL_WASTE},
        )
        result = t({"date": "2026-01-15", "type": "refuse"})
        assert result is not None
        assert result.date == datetime.date(2026, 1, 15)

    def test_html_transformer_getter_exception_returns_none(self):
        from waste_collection_schedule.transformers import HtmlTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = HtmlTransformer(
            date_getter=lambda el: el["missing_key"],
            type_getter=lambda el: "refuse",
            type_value_map={"refuse": GENERAL_WASTE},
        )
        assert t({}) is None

    def test_html_transformer_accepts_date_object_directly(self):
        from waste_collection_schedule.transformers import HtmlTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = HtmlTransformer(
            date_getter=lambda el: datetime.date(2026, 6, 1),
            type_getter=lambda el: "refuse",
            type_value_map={"refuse": GENERAL_WASTE},
        )
        result = t({})
        assert result.date == datetime.date(2026, 6, 1)

    # --- location/description metadata (declarative, #6819) ---

    def test_json_transformer_carries_location_and_description(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer(
            "date",
            "bin",
            {"refuse": GENERAL_WASTE},
            location_key="zone",
            description_key="note",
        )
        result = t(
            {
                "date": "2026-01-15",
                "bin": "refuse",
                "zone": "Zone A",
                "note": "Kerbside by 6am",
            }
        )
        assert result is not None
        assert result.location == "Zone A"
        assert result.description == "Kerbside by 6am"

    def test_json_transformer_location_key_callable(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer(
            "date",
            "bin",
            {"refuse": GENERAL_WASTE},
            location_key=lambda r: r["addr"]["suburb"],
        )
        result = t(
            {"date": "2026-01-15", "bin": "refuse", "addr": {"suburb": "Fremantle"}}
        )
        assert result.location == "Fremantle"

    def test_metadata_absent_leaves_collection_unchanged(self):
        # No location_key/description_key: byte-identical to before.
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = JsonTransformer("date", "bin", {"refuse": GENERAL_WASTE})
        result = t({"date": "2026-01-15", "bin": "refuse"})
        assert result.location is None
        assert result.description is None

    def test_metadata_copied_to_each_collection_of_combined_round(self):
        from waste_collection_schedule.transformers import JsonTransformer
        from waste_collection_schedule.waste_types import GLASS, PAPER

        t = JsonTransformer(
            "date",
            "type",
            {"V / PC": [GLASS, PAPER]},
            location_key="zone",
        )
        result = t({"date": "2026-01-15", "type": "V / PC", "zone": "Zone A"})
        assert isinstance(result, list)
        assert [c.waste_type for c in result] == [GLASS, PAPER]
        assert all(c.location == "Zone A" for c in result)

    def test_key_value_transformer_carries_metadata(self):
        from waste_collection_schedule.transformers import KeyValueTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = KeyValueTransformer(
            "date",
            "type",
            {"red": GENERAL_WASTE},
            location_key="zone",
        )
        record = [
            {"name": "date", "value": "2026-01-15"},
            {"name": "type", "value": "red"},
            {"name": "zone", "value": "North"},
        ]
        result = t(record)
        assert result.location == "North"

    def test_html_transformer_metadata_getters(self):
        from waste_collection_schedule.transformers import HtmlTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = HtmlTransformer(
            date_getter=lambda el: el["date"],
            type_getter=lambda el: el["type"],
            type_value_map={"refuse": GENERAL_WASTE},
            location_getter=lambda el: el.get("loc"),
            description_getter=lambda el: el.get("desc"),
        )
        result = t(
            {"date": "2026-01-15", "type": "refuse", "loc": "Depot 2", "desc": "AM"}
        )
        assert result.location == "Depot 2"
        assert result.description == "AM"

    def test_ics_transformer_preserves_event_location_and_description(self):
        # The standard IcsEventsParser -> ICSTransformer combination carries
        # ICS LOCATION/DESCRIPTION through with no extra config.
        from waste_collection_schedule.service.ICS import IcsEvent
        from waste_collection_schedule.transformers import ICSTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = ICSTransformer({"general waste": GENERAL_WASTE})
        event = IcsEvent(
            date=datetime.date(2026, 3, 1),
            title="General Waste",
            location="Route 7",
            description="Present bin the night before",
        )
        result = t(event)
        assert result is not None
        assert result.date == datetime.date(2026, 3, 1)
        assert result.waste_type is GENERAL_WASTE
        assert result.location == "Route 7"
        assert result.description == "Present bin the night before"

    def test_ics_transformer_tuple_still_has_no_metadata(self):
        # The plain (date, summary) tuple path is unchanged.
        from waste_collection_schedule.transformers import ICSTransformer
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        t = ICSTransformer({"general waste": GENERAL_WASTE})
        result = t((datetime.date(2026, 3, 1), "General Waste"))
        assert result.location is None
        assert result.description is None

    def test_ics_transformer_event_metadata_copied_to_combined_round(self):
        from waste_collection_schedule.service.ICS import IcsEvent
        from waste_collection_schedule.transformers import ICSTransformer
        from waste_collection_schedule.waste_types import GLASS, PAPER

        t = ICSTransformer({"glass and paper": [GLASS, PAPER]})
        event = IcsEvent(
            date=datetime.date(2026, 3, 1),
            title="Glass and Paper",
            location="Route 7",
            description=None,
        )
        result = t(event)
        assert isinstance(result, list)
        assert all(c.location == "Route 7" for c in result)


# =====================================================================
# 5. Customisation (source_shell)
# =====================================================================


class TestSourceShellCustomize:
    """source_shell filter, customize, and day offset functions."""

    def test_customize_key_new_style(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import _get_customize_key
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        assert _get_customize_key(c) == "general_waste"

    def test_customize_key_legacy(self):
        from waste_collection_schedule.collection import LegacyCollection
        from waste_collection_schedule.source_shell import _get_customize_key

        c = LegacyCollection(date=datetime.date(2026, 1, 1), t="Refuse")
        assert _get_customize_key(c) == "Refuse"

    def test_filter_hides_matching(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import Customize, filter_function
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {"general_waste": Customize("general_waste", show=False)}
        assert filter_function(c, customize) is False

    def test_filter_shows_when_not_hidden(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import Customize, filter_function
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {"general_waste": Customize("general_waste", show=True)}
        assert filter_function(c, customize) is True

    def test_filter_shows_when_no_customize(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import filter_function
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        assert filter_function(c, {}) is True

    def test_customize_applies_alias(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {"general_waste": Customize("general_waste", alias="Bin Day")}
        customize_function(c, customize)
        assert c.type == "Bin Day"

    def test_customize_applies_icon(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {"general_waste": Customize("general_waste", icon="mdi:custom-bin")}
        customize_function(c, customize)
        assert c.icon == "mdi:custom-bin"

    def test_customize_applies_picture(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {
            "general_waste": Customize(
                "general_waste", picture="https://example.com/bin.jpg"
            )
        }
        customize_function(c, customize)
        assert c.picture == "https://example.com/bin.jpg"

    def test_customize_no_match_leaves_unchanged(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {"recyclables": Customize("recyclables", alias="Recycle")}
        customize_function(c, customize)
        assert c.type == "General Waste"  # unchanged

    def test_customize_legacy_by_display_string(self):
        from waste_collection_schedule.collection import LegacyCollection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )

        c = LegacyCollection(date=datetime.date(2026, 1, 1), t="Refuse")
        customize = {"Refuse": Customize("Refuse", alias="General Bin")}
        customize_function(c, customize)
        assert c.type == "General Bin"

    # --- Regression tests for #6936 -----------------------------------------
    # The config flow presents, stores and builds sensors from the display
    # labels a user sees, so every customize key written by the UI for a
    # pipeline source is a display name, never a WasteType.id. Customisation
    # keyed by the display name must therefore apply to new-style sources.

    def test_customize_applies_alias_by_display_name_6936(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        # Keyed by the display label ("General Waste"), not the id.
        customize = {"General Waste": Customize("General Waste", alias="Bin Day")}
        customize_function(c, customize)
        assert c.type == "Bin Day"

    def test_customize_applies_icon_by_display_name_6936(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {"General Waste": Customize("General Waste", icon="mdi:custom-bin")}
        customize_function(c, customize)
        assert c.icon == "mdi:custom-bin"

    def test_filter_hides_by_display_name_6936(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import Customize, filter_function
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        customize = {"General Waste": Customize("General Waste", show=False)}
        assert filter_function(c, customize) is False

    def test_customize_glob_matches_display_name_6936(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        # Globs are typed by the user against the labels shown in the UI.
        customize = {"General *": Customize("General *", alias="Rubbish")}
        customize_function(c, customize)
        assert c.type == "Rubbish"

    def test_customize_exact_id_still_wins_over_glob_6936(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        # An exact key (the canonical id) must win over a glob on another key.
        customize = {
            "*": Customize("*", alias="Catch-all"),
            "general_waste": Customize("general_waste", alias="Exact"),
        }
        customize_function(c, customize)
        assert c.type == "Exact"

    def test_customize_legacy_ignores_ad_hoc_id_6936(self):
        from waste_collection_schedule.collection import LegacyCollection
        from waste_collection_schedule.source_shell import (
            Customize,
            customize_function,
        )

        # Legacy entries must only be matched by their display string, never by
        # the internal ad-hoc "legacy_..." id.
        c = LegacyCollection(date=datetime.date(2026, 1, 1), t="Refuse")
        customize = {"legacy_Refuse": Customize("legacy_Refuse", alias="Wrong")}
        customize_function(c, customize)
        assert c.type == "Refuse"  # unchanged

    def test_shell_fetch_applies_display_name_customisation_6936(self):
        """End-to-end: a pipeline source with customisation stored by display
        name has its alias applied and its hidden type filtered out."""
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import Customize, SourceShell
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        class _FakeSource:
            def fetch(self):
                return [
                    Collection(
                        date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE
                    ),
                    Collection(date=datetime.date(2026, 1, 2), waste_type=RECYCLABLES),
                ]

        customize = {
            "General Waste": Customize("General Waste", alias="Rubbish Bin"),
            "Recycling": Customize("Recycling", show=False),
        }
        shell = SourceShell(
            source=_FakeSource(),
            customize=customize,
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=0,
        )
        shell.fetch()
        types = [e.type for e in shell._entries]
        assert types == ["Rubbish Bin"]  # aliased, and Recycling hidden

    def test_shell_fetch_applies_customisation_legacy_6936(self):
        """The same end-to-end path still works for legacy sources keyed by the
        display string."""
        from waste_collection_schedule.collection import LegacyCollection
        from waste_collection_schedule.source_shell import Customize, SourceShell

        class _FakeLegacySource:
            def fetch(self):
                return [
                    LegacyCollection(date=datetime.date(2026, 1, 1), t="Refuse"),
                    LegacyCollection(date=datetime.date(2026, 1, 2), t="Recycling"),
                ]

        customize = {
            "Refuse": Customize("Refuse", alias="General Bin"),
            "Recycling": Customize("Recycling", show=False),
        }
        shell = SourceShell(
            source=_FakeLegacySource(),
            customize=customize,
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=0,
        )
        shell.fetch()
        types = [e.type for e in shell._entries]
        assert types == ["General Bin"]

    def test_day_offset(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import apply_day_offset
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
        apply_day_offset(c, 3)
        assert c.date == datetime.date(2026, 1, 4)

    def test_day_offset_negative(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import apply_day_offset
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        c = Collection(date=datetime.date(2026, 1, 10), waste_type=GENERAL_WASTE)
        apply_day_offset(c, -2)
        assert c.date == datetime.date(2026, 1, 8)

    # --- Per-type day_offset in customize (#7968) ---------------------------

    @staticmethod
    def _per_type_shell(customize, day_offset=0, entries=None, **kwargs):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import SourceShell
        from waste_collection_schedule.waste_types import GENERAL_WASTE, RECYCLABLES

        if entries is None:
            entries = [
                (datetime.date(2026, 1, 6), GENERAL_WASTE),
                (datetime.date(2026, 1, 8), RECYCLABLES),
            ]

        class _FakeSource:
            def fetch(self):
                return [Collection(date=d, waste_type=t) for d, t in entries]

        shell = SourceShell(
            source=_FakeSource(),
            customize=customize,
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=day_offset,
            **kwargs,
        )
        assert shell.fetch()
        return shell

    @staticmethod
    def _dates_by_type(entries):
        return {e.waste_type.id: e.date for e in entries}

    def test_customize_day_offset_property_defaults_to_none(self):
        from waste_collection_schedule.source_shell import Customize

        assert Customize("general_waste").day_offset is None
        assert Customize("general_waste", day_offset=-1).day_offset == -1
        assert "day_offset=-1" in repr(Customize("general_waste", day_offset=-1))

    def test_per_type_day_offset_shifts_only_matched_type(self):
        from waste_collection_schedule.source_shell import Customize

        shell = self._per_type_shell(
            {"general_waste": Customize("general_waste", day_offset=-1)}
        )
        expected = {
            "general_waste": datetime.date(2026, 1, 5),
            "recyclables": datetime.date(2026, 1, 8),
        }
        # Calendar entries and the pre-merge sensor entries both see the shift.
        assert self._dates_by_type(shell._entries) == expected
        assert self._dates_by_type(shell._sensor_entries) == expected

    def test_per_type_day_offset_replaces_global_offset(self):
        """A per-type value replaces the source-level offset, it is not added."""
        from waste_collection_schedule.source_shell import Customize

        shell = self._per_type_shell(
            {"general_waste": Customize("general_waste", day_offset=-1)},
            day_offset=2,
        )
        assert self._dates_by_type(shell._entries) == {
            "general_waste": datetime.date(2026, 1, 5),  # -1, not 2 + (-1)
            "recyclables": datetime.date(2026, 1, 10),  # global +2
        }

    def test_per_type_day_offset_zero_overrides_global(self):
        """An explicit 0 keeps that type on its original date."""
        from waste_collection_schedule.source_shell import Customize

        shell = self._per_type_shell(
            {"general_waste": Customize("general_waste", day_offset=0)},
            day_offset=2,
        )
        assert self._dates_by_type(shell._entries) == {
            "general_waste": datetime.date(2026, 1, 6),
            "recyclables": datetime.date(2026, 1, 10),
        }

    def test_per_type_day_offset_applies_with_global_zero(self):
        from waste_collection_schedule.source_shell import Customize

        shell = self._per_type_shell(
            {"recyclables": Customize("recyclables", day_offset=3)}, day_offset=0
        )
        assert self._dates_by_type(shell._entries) == {
            "general_waste": datetime.date(2026, 1, 6),
            "recyclables": datetime.date(2026, 1, 11),
        }

    def test_per_type_day_offset_none_falls_back_to_global(self):
        """A customize entry without day_offset (e.g. alias only) keeps the
        source-level offset for that type."""
        from waste_collection_schedule.source_shell import Customize

        shell = self._per_type_shell(
            {"general_waste": Customize("general_waste", alias="Bin")},
            day_offset=1,
        )
        assert self._dates_by_type(shell._entries) == {
            "general_waste": datetime.date(2026, 1, 7),
            "recyclables": datetime.date(2026, 1, 9),
        }
        assert shell._entries[0].type == "Bin"

    def test_per_type_day_offset_matched_by_display_name_and_alias_kept(self):
        """Matching uses the same keys as customize (display name for
        UI-stored customisation), resolved before the alias renames it."""
        from waste_collection_schedule.source_shell import Customize

        shell = self._per_type_shell(
            {"General Waste": Customize("General Waste", alias="Rest", day_offset=-1)}
        )
        by_type = {e.type: e.date for e in shell._entries}
        assert by_type == {
            "Rest": datetime.date(2026, 1, 5),
            "Recycling": datetime.date(2026, 1, 8),
        }

    def test_per_type_day_offset_glob_key(self):
        from waste_collection_schedule.source_shell import Customize

        shell = self._per_type_shell({"Gen*": Customize("Gen*", day_offset=-2)})
        assert self._dates_by_type(shell._entries) == {
            "general_waste": datetime.date(2026, 1, 4),
            "recyclables": datetime.date(2026, 1, 8),
        }

    def test_per_type_day_offset_legacy_source(self):
        from waste_collection_schedule.collection import LegacyCollection
        from waste_collection_schedule.source_shell import Customize, SourceShell

        class _FakeLegacySource:
            def fetch(self):
                return [
                    LegacyCollection(date=datetime.date(2026, 1, 6), t="Restmüll"),
                    LegacyCollection(date=datetime.date(2026, 1, 8), t="Gelber Sack"),
                ]

        shell = SourceShell(
            source=_FakeLegacySource(),
            customize={"Restmüll": Customize("Restmüll", day_offset=-1)},
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=0,
        )
        shell.fetch()
        assert {e.type: e.date for e in shell._entries} == {
            "Restmüll": datetime.date(2026, 1, 5),
            "Gelber Sack": datetime.date(2026, 1, 8),
        }

    def _colliding_shell(self, ignore_duplicates):
        """Two provider variants of one canonical type; only the second is
        shifted (via its raw label in description) onto the first's day."""
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import Customize, SourceShell
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        class _FakeSource:
            def fetch(self):
                a = Collection(date=datetime.date(2026, 1, 6), waste_type=GENERAL_WASTE)
                a.set_description("Restmülltonne")
                b = Collection(date=datetime.date(2026, 1, 7), waste_type=GENERAL_WASTE)
                b.set_description("Spartonne")
                return [a, b]

        shell = SourceShell(
            source=_FakeSource(),
            customize={"Spartonne": Customize("Spartonne", day_offset=-1)},
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=0,
            ignore_duplicates=ignore_duplicates,
        )
        shell.fetch()
        return shell

    def test_per_type_day_offset_collision_merged_with_ignore_duplicates(self):
        shell = self._colliding_shell(ignore_duplicates=True)
        # Calendar: one merged event, the shifted variant's label folded in.
        assert len(shell._entries) == 1
        assert shell._entries[0].date == datetime.date(2026, 1, 6)
        assert shell._entries[0].description == "Restmülltonne, Spartonne"
        # Sensors still see both distinct bins on the shifted date.
        assert [e.date for e in shell._sensor_entries] == [
            datetime.date(2026, 1, 6),
            datetime.date(2026, 1, 6),
        ]

    def test_per_type_day_offset_collision_kept_without_ignore_duplicates(self):
        shell = self._colliding_shell(ignore_duplicates=False)
        assert [(e.date, e.description) for e in shell._entries] == [
            (datetime.date(2026, 1, 6), "Restmülltonne"),
            (datetime.date(2026, 1, 6), "Spartonne"),
        ]

    # --- Regression tests for #6942 -----------------------------------------
    # SourceShell.fetch() used to call Collection.set_type() unconditionally on
    # every fetched entry (to strip incidental whitespace), which set
    # Collection._type_override on pipeline-sourced entries too. That made
    # Collection._identity_key (equality/hashing/dedup) fall back to the
    # localised display string instead of the locale-independent
    # WasteType.id, so the same collection compared unequal to itself across
    # display languages.

    def test_shell_fetch_keeps_identity_locale_independent_6942(self):
        from waste_collection_schedule.collection import Collection
        from waste_collection_schedule.source_shell import SourceShell
        from waste_collection_schedule.waste_types import GENERAL_WASTE

        class _FakeSource:
            def fetch(self):
                return [
                    Collection(date=datetime.date(2026, 1, 1), waste_type=GENERAL_WASTE)
                ]

        def fetch_one(language):
            shell = SourceShell(
                source=_FakeSource(),
                customize={},
                title="Test",
                description="",
                url=None,
                calendar_title=None,
                unique_id="test",
                day_offset=0,
                display_language=language,
            )
            shell.fetch()
            return shell._entries[0]

        entry_en = fetch_one("en")
        entry_de = fetch_one("de")

        # Identity must be the locale-independent WasteType.id, never the
        # localised display string. Before #6942, SourceShell.fetch() called
        # set_type() on every entry, freezing _type_override to the display
        # name at fetch time and so making identity locale-dependent (the
        # de-fetched entry would key on "Restmüll", the en one on "General
        # Waste", and the two compared unequal).
        assert entry_en._identity_key == "general_waste"
        assert entry_de._identity_key == "general_waste"
        assert entry_en == entry_de
        assert hash(entry_en) == hash(entry_de)

        # Display still localises: .type is resolved under the bound display
        # language at read time, not frozen at fetch time.
        assert entry_de.type == "Restmüll"
        entry_de.set_display_language("en")
        assert entry_de.type == "General Waste"

    def test_shell_fetch_still_strips_legacy_whitespace_6942(self):
        """The whitespace-stripping behaviour the loop existed for is kept,
        scoped to legacy (raw-string) sources only."""
        from waste_collection_schedule.collection import LegacyCollection
        from waste_collection_schedule.source_shell import SourceShell

        class _FakeLegacySource:
            def fetch(self):
                return [LegacyCollection(date=datetime.date(2026, 1, 1), t=" Refuse ")]

        shell = SourceShell(
            source=_FakeLegacySource(),
            customize={},
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=0,
        )
        shell.fetch()
        assert shell._entries[0].type == "Refuse"


class TestSourceShellDedicatedCalendars:
    """Customize dedicated calendar settings."""

    def test_dedicated_calendar_types(self):
        from waste_collection_schedule.source_shell import Customize, SourceShell

        customize = {
            "general_waste": Customize(
                "general_waste", show=True, use_dedicated_calendar=True
            ),
            "recyclables": Customize(
                "recyclables", show=True, use_dedicated_calendar=False
            ),
        }
        shell = SourceShell(
            source=MagicMock(),
            customize=customize,
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=0,
        )
        types = shell.get_dedicated_calendar_types()
        assert "general_waste" in types
        assert "recyclables" not in types

    def test_dedicated_calendar_title(self):
        from waste_collection_schedule.source_shell import Customize, SourceShell

        customize = {
            "general_waste": Customize(
                "general_waste",
                use_dedicated_calendar=True,
                dedicated_calendar_title="My Bins",
            ),
        }
        shell = SourceShell(
            source=MagicMock(),
            customize=customize,
            title="Test",
            description="",
            url=None,
            calendar_title=None,
            unique_id="test",
            day_offset=0,
        )
        assert shell.get_calendar_title_for_type("general_waste") == "My Bins"


# =====================================================================
# 6. Source validation — auto-discover and test new-style sources
# =====================================================================


def _discover_new_style_sources():
    """Find all new-style source modules (those subclassing ``BaseSource``).

    Membership is the base class, never ``PARAMS`` truthiness. A zero-parameter
    pipeline source declares ``PARAMS = ()``, which is falsy, so the old test
    hid 21 of the 266 pipeline sources from every gate in this section.
    """
    from pathlib import Path

    from waste_collection_schedule.base_source import BaseSource

    source_dir = Path(__file__).resolve().parent.parent / (
        "custom_components/waste_collection_schedule/waste_collection_schedule/source"
    )
    sources = []
    for py_file in source_dir.glob("*.py"):
        if py_file.stem == "__init__":
            continue
        try:
            module = __import__(
                f"waste_collection_schedule.source.{py_file.stem}",
                fromlist=["Source"],
            )
        except Exception:
            continue

        source_cls = getattr(module, "Source", None)
        if source_cls is None:
            continue
        if not (isinstance(source_cls, type) and issubclass(source_cls, BaseSource)):
            continue
        sources.append((py_file.stem, source_cls))
    return sources


_NEW_STYLE_SOURCES = _discover_new_style_sources()


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
class TestNewStyleSourceMetadata:
    """Validate metadata declarations on all discovered new-style sources."""

    @pytest.fixture(params=_NEW_STYLE_SOURCES, ids=[s[0] for s in _NEW_STYLE_SOURCES])
    def source_info(self, request):
        return request.param

    def test_has_title(self, source_info):
        name, cls = source_info
        if name in _GENERIC_ENGINE_SOURCES:
            pytest.skip(f"{name}: generic engine, TITLE lives at module level")
        assert getattr(cls, "TITLE", ""), f"{name}: missing TITLE"

    def test_has_country(self, source_info):
        name, cls = source_info
        if name in _GENERIC_ENGINE_SOURCES:
            pytest.skip(f"{name}: generic engine, no single provider COUNTRY")
        assert getattr(cls, "COUNTRY", ""), f"{name}: missing COUNTRY"

    def test_has_url(self, source_info):
        name, cls = source_info
        if name in _GENERIC_ENGINE_SOURCES:
            pytest.skip(f"{name}: generic engine, no single provider URL")
        assert getattr(cls, "URL", ""), f"{name}: missing URL"

    def test_has_waste_types(self, source_info):
        """A source declares the canonical types it emits, or nothing at all.

        Empty is allowed for one shape only: a bare pass-through transformer,
        one with no ``type_value_map``. Everything such a source emits comes
        from the shared multilingual vocabulary (or is preserved verbatim), and
        neither can be enumerated statically, so there is nothing to derive.
        Until #7028 the derivation filled that gap with the whole ``ALL_TYPES``
        catalogue, which claimed every canonical type and so declared nothing. An empty list says the same thing honestly, and the config
        flow already handles it (it only widens a dropdown offer).

        Anything else must declare. A ``classify()``-based source has no
        derivation at all, and a transformer with a map derives from that map,
        so an empty list there is an oversight rather than a statement.
        """
        name, cls = source_info
        if name in _GENERIC_ENGINE_SOURCES:
            pytest.skip(f"{name}: generic engine, arbitrary passthrough titles")
        wt = getattr(cls, "WASTE_TYPES", [])
        if wt:
            return
        transform = getattr(cls, "transform", None)
        assert transform is not None and not getattr(transform, "waste_types", None), (
            f"{name}: WASTE_TYPES is empty and the source is not a bare "
            f"pass-through transformer — declare the types it produces"
        )

    def test_waste_types_are_valid(self, source_info):
        from waste_collection_schedule.waste_types import WasteType

        name, cls = source_info
        for wt in cls.WASTE_TYPES:
            assert isinstance(wt, WasteType), f"{name}: {wt} is not a WasteType"

    def test_params_are_config_params(self, source_info):
        from waste_collection_schedule.config_params import ConfigParam

        name, cls = source_info
        for p in cls.PARAMS:
            assert isinstance(p, ConfigParam), f"{name}: {p} is not a ConfigParam"

    def test_params_fields_match_init(self, source_info):
        """PARAMS field names must match __init__ parameter names.

        Sources that rely on BaseSource.__init__(**kwargs) instead of declaring
        their own __init__ accept exactly the PARAMS fields as keyword args, so
        the check is vacuously satisfied for them.
        """
        import inspect

        name, cls = source_info
        signature = inspect.signature(cls.__init__)
        # A source using the inherited base __init__ exposes only **kwargs.
        if any(
            p.kind is inspect.Parameter.VAR_KEYWORD
            for p in signature.parameters.values()
        ):
            return
        init_params = set(signature.parameters.keys()) - {"self"}
        param_fields = set()
        for p in cls.PARAMS:
            param_fields.update(p.fields.keys())
        assert param_fields == init_params, (
            f"{name}: PARAMS fields {param_fields} don't match "
            f"__init__ params {init_params}"
        )

    def test_has_test_cases(self, source_info):
        name, cls = source_info
        tc = getattr(cls, "TEST_CASES", {})
        assert len(tc) > 0, f"{name}: no TEST_CASES defined"

    def test_classify_or_transformer_is_implemented(self, source_info):
        """Source must either declare a transformer or override classify()."""
        from waste_collection_schedule.base_source import BaseSource

        name, cls = source_info
        has_transform = getattr(cls, "transform", None) is not None
        has_classify = cls.classify is not BaseSource.classify
        assert has_transform or has_classify, (
            f"{name}: must declare a transform or implement classify()"
        )


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.live
class TestNewStyleSourceTestCases:
    """Run each new-style source's TEST_CASES through the full pipeline.

    This exercises: retrieve → parse → classify → Collection for each
    test case, validating every step produces the correct types.

    Marked ``live`` because it fetches from real provider endpoints, so it is
    excluded from the gating CI run (``-m "not live"``) to keep CI deterministic
    and offline. An offline fixture-replay harness will supersede the live
    fetch; run locally with ``-m live`` against real providers when needed.
    """

    @staticmethod
    def _get_test_cases():
        cases = []
        for name, cls in _NEW_STYLE_SOURCES:
            for tc_name, tc_args in getattr(cls, "TEST_CASES", {}).items():
                cases.append((name, cls, tc_name, tc_args))
        return cases

    _CASES = _get_test_cases()

    @pytest.fixture(params=_CASES, ids=[f"{c[0]}::{c[2]}" for c in _CASES])
    def test_case(self, request):
        return request.param

    def test_fetch_returns_collections(self, test_case):
        """Full pipeline: instantiate → fetch → validate output types."""
        from waste_collection_schedule.collection import Collection

        name, cls, tc_name, tc_args = test_case
        source = cls(**tc_args)
        results = source.fetch()

        assert isinstance(results, list), f"{name}::{tc_name}: fetch() must return list"

        for i, r in enumerate(results):
            assert isinstance(r, Collection), (
                f"{name}::{tc_name}: result[{i}] is {type(r).__name__}, "
                f"expected Collection"
            )
            assert isinstance(r.date, datetime.date), (
                f"{name}::{tc_name}: result[{i}].date is {type(r.date).__name__}"
            )
            assert r.type, f"{name}::{tc_name}: result[{i}].type is empty"
            assert r.icon, f"{name}::{tc_name}: result[{i}].icon is empty"
            assert r.waste_type is not None, (
                f"{name}::{tc_name}: result[{i}].waste_type is None"
            )

    def test_fetch_returns_non_empty(self, test_case):
        """Test cases should return at least one collection."""
        name, cls, tc_name, tc_args = test_case
        source = cls(**tc_args)
        results = source.fetch()
        assert len(results) > 0, (
            f"{name}::{tc_name}: fetch() returned empty — "
            f"source may be down or test case invalid"
        )

    def test_waste_types_are_declared(self, test_case):
        """All waste types returned by fetch() should be in WASTE_TYPES."""
        name, cls, tc_name, tc_args = test_case
        declared = {wt.id for wt in getattr(cls, "WASTE_TYPES", [])}
        if not declared:
            pytest.skip(f"{name}: no WASTE_TYPES declared")

        source = cls(**tc_args)
        results = source.fetch()
        returned = {r.waste_type.id for r in results}
        # `preserved:` types are intentional: the multilingual resolver keeps an
        # unmapped label verbatim (never collapsing it to OTHER), so it is
        # legitimately absent from the declared set. Only flag other types.
        undeclared = {
            wid for wid in (returned - declared) if not wid.startswith("preserved:")
        }
        assert not undeclared, (
            f"{name}::{tc_name}: returned undeclared waste types: {undeclared}"
        )


class TestPdfLinkRetriever:
    """PdfLinkRetriever finds the current PDF on an index page and downloads it."""

    @staticmethod
    def _index(html):
        resp = MagicMock()
        resp.text = html
        resp.raise_for_status.return_value = None
        return resp

    def _run(self, retriever, html):
        from waste_collection_schedule import retrievers

        source = MagicMock()
        source.params = {}
        index_resp = self._index(html)
        pdf_resp = MagicMock()
        calls = []

        def fake_get(url, headers=None, timeout=None):
            calls.append(url)
            return index_resp if len(calls) == 1 else pdf_resp

        source.session.get.side_effect = fake_get
        with patch.object(retrievers.datetime, "date") as fake_date:
            fake_date.today.return_value.year = 2026
            result = retriever(source)
        return result, pdf_resp, calls

    def test_picks_newest_current_year_and_resolves_relative_href(self):
        from waste_collection_schedule import retrievers

        html = (
            '<a href="/f/cal-2024.pdf">old</a>'
            '<a href="/f/cal-2026.pdf">this year</a>'
            '<a href="/f/cal-2025.pdf">last year</a>'
        )
        retriever = retrievers.PdfLinkRetriever(
            index_url="https://x.example/index", pattern=r"cal-(\d{4})\.pdf"
        )
        result, pdf_resp, calls = self._run(retriever, html)
        assert result is pdf_resp
        assert calls[0] == "https://x.example/index"
        # Relative href resolved against the index URL; 2026 (current) chosen.
        assert calls[1] == "https://x.example/f/cal-2026.pdf"

    def test_newest_current_prefers_future_over_current(self):
        from waste_collection_schedule import retrievers

        html = '<a href="cal-2026.pdf">a</a><a href="cal-2028.pdf">b</a>'
        retriever = retrievers.PdfLinkRetriever(
            index_url="https://x.example/i", pattern=r"cal-(\d{4})\.pdf"
        )
        _, _, calls = self._run(retriever, html)
        assert calls[1] == "https://x.example/cal-2028.pdf"

    def test_newest_current_falls_back_when_none_current(self):
        from waste_collection_schedule import retrievers

        html = '<a href="cal-2023.pdf">a</a><a href="cal-2024.pdf">b</a>'
        retriever = retrievers.PdfLinkRetriever(
            index_url="https://x.example/i", pattern=r"cal-(\d{4})\.pdf"
        )
        _, _, calls = self._run(retriever, html)
        assert calls[1] == "https://x.example/cal-2024.pdf"

    def test_select_first(self):
        from waste_collection_schedule import retrievers

        html = '<a href="cal-2020.pdf">a</a><a href="cal-2030.pdf">b</a>'
        retriever = retrievers.PdfLinkRetriever(
            index_url="https://x.example/i",
            pattern=r"cal-(\d{4})\.pdf",
            select="first",
        )
        _, _, calls = self._run(retriever, html)
        assert calls[1] == "https://x.example/cal-2020.pdf"

    def test_no_matching_link_raises(self):
        from waste_collection_schedule import retrievers

        retriever = retrievers.PdfLinkRetriever(
            index_url="https://x.example/i", pattern=r"cal-(\d{4})\.pdf"
        )
        with pytest.raises(ValueError, match="no link matching"):
            self._run(retriever, "<a href='other.html'>x</a>")


class TestPdfTableParser:
    """PdfTableParser clusters positioned text runs into rows (pdfminer stubbed)."""

    class _FakeLine:
        def __init__(self, text, x0, x1, y1):
            self._text, self.x0, self.x1, self.y1 = text, x0, x1, y1

        def get_text(self):
            return self._text

    class _FakeContainer(list):
        pass

    def _pages(self, *pages):
        # Each page is a list of (text, x0, x1, y1); wrap into one container/page.
        out = []
        for lines in pages:
            container = self._FakeContainer(
                self._FakeLine(t, x0, x1, y1) for t, x0, x1, y1 in lines
            )
            out.append([container])
        return out

    def _run(self, pages, **kwargs):
        from waste_collection_schedule.parsers import PdfTableParser

        with (
            patch(
                "waste_collection_schedule.service.PdfPages.extract_pages",
                return_value=pages,
            ),
            patch("pdfminer.layout.LTTextContainer", self._FakeContainer),
            patch("pdfminer.layout.LTTextLineHorizontal", self._FakeLine),
        ):
            return PdfTableParser(**kwargs)(SimpleNamespace(content=b"%PDF-"))

    def test_clusters_rows_by_y_and_sorts_by_x(self):
        pages = self._pages(
            [("B", 50, 60, 100.0), ("A", 10, 20, 101.0), ("C", 30, 40, 80.0)],
        )
        rows = self._run(pages, y_tolerance=3.0)
        assert len(rows) == 2
        # First row: the two runs within y-tolerance, sorted left-to-right.
        assert [w.text for w in rows[0].words] == ["A", "B"]
        assert rows[0].page == 0
        # Second row is the lower line on the page.
        assert [w.text for w in rows[1].words] == ["C"]

    def test_rows_do_not_merge_across_pages(self):
        pages = self._pages(
            [("P0", 10, 20, 100.0)],
            [("P1", 10, 20, 100.0)],
        )
        rows = self._run(pages)
        assert [(r.page, r.words[0].text) for r in rows] == [(0, "P0"), (1, "P1")]

    def test_min_words_flags_image_only_pdf(self):
        from waste_collection_schedule.response_shape import ResponseShapeError

        pages = self._pages([("only", 10, 20, 100.0)])
        with pytest.raises(ResponseShapeError):
            self._run(pages, min_words=5)

    def test_decode_and_x_range(self):
        pages = self._pages(
            [
                ("(cid:53)(cid:48)", 10, 30, 100.0),
                ("Legende", 700, 760, 100.0),
            ]
        )
        rows = self._run(
            pages,
            decode=lambda text: text.replace("(cid:53)(cid:48)", "RM"),
            x_range=(0.0, 650.0),
        )
        assert [[w.text for w in row.words] for row in rows] == [["RM"]]

    def test_char_margin_reaches_pdfminer(self):
        from waste_collection_schedule.parsers import PdfTableParser

        with (
            patch(
                "waste_collection_schedule.service.PdfPages.extract_pages",
                return_value=[],
            ) as extract,
            patch("pdfminer.layout.LTTextContainer", self._FakeContainer),
            patch("pdfminer.layout.LTTextLineHorizontal", self._FakeLine),
        ):
            PdfTableParser(char_margin=1.0)(SimpleNamespace(content=b"%PDF-"))
            PdfTableParser()(SimpleNamespace(content=b"%PDF-"))
        assert extract.call_args_list[0].kwargs["laparams"].char_margin == 1.0
        assert extract.call_args_list[1].kwargs["laparams"].char_margin == 2.0

    def test_figure_text_reads_form_xobjects_inside_the_page(self):
        from waste_collection_schedule.parsers import PdfTableParser

        class FakeFigure(list):
            pass

        class FakePage(list):
            bbox = (0.0, 0.0, 800.0, 600.0)

        def line(text, y):
            fake = self._FakeLine(text, 10, 30, y)
            fake.y0 = y - 8
            return fake

        figure = FakeFigure(
            [
                self._FakeContainer([line("inside", 100.0)]),
                # Drawn below the page box: not visible, dropped.
                self._FakeContainer([line("outside", -50.0)]),
            ]
        )
        page = FakePage([figure])

        def run(**kwargs):
            with (
                patch(
                    "waste_collection_schedule.service.PdfPages.extract_pages",
                    return_value=[page],
                ),
                patch("pdfminer.layout.LTTextContainer", self._FakeContainer),
                patch("pdfminer.layout.LTTextLineHorizontal", self._FakeLine),
                patch("pdfminer.layout.LTFigure", FakeFigure),
            ):
                return PdfTableParser(**kwargs)(SimpleNamespace(content=b"%PDF-"))

        assert run() == []
        rows = run(figure_text=True)
        assert [[w.text for w in row.words] for row in rows] == [["inside"]]


class TestPdfMonthColumns:
    """PdfMonthColumns bins day rows into the month columns named above them."""

    @staticmethod
    def _row(y, *words):
        from waste_collection_schedule.parsers import PdfRow, PdfWord

        return PdfRow(page=0, y=y, words=tuple(PdfWord(t, x, x + 20) for t, x in words))

    def test_two_header_bands_on_one_page(self):
        import datetime

        from waste_collection_schedule.preprocessors import PdfMonthColumns

        rows = [
            self._row(800, ("Kalender 2026", 10)),
            # codespell:ignore-next-line februar
            self._row(780, ("Januar", 20), ("Februar", 120)),
            self._row(770, ("5 Mo", 10), ("Kehricht", 40), ("2 Mo", 110)),
            self._row(400, ("Juli", 20), ("August", 120)),  # codespell:ignore juli
            self._row(390, ("6 Mo", 10), ("Kehricht", 40), ("4 Di", 110)),
            self._row(380, ("7 Di", 10), ("4 Di", 110), ("Grüngut", 140)),
        ]
        records = list(
            PdfMonthColumns(
                labels=["Kehricht", "Grüngut"],
                day_pattern=r"(\d{1,2})\s+[a-z]{2}\b",
                year_pattern=r"Kalender (\d{4})",
            )(rows)
        )
        assert records == [
            (datetime.date(2026, 1, 5), "Kehricht"),
            (datetime.date(2026, 7, 6), "Kehricht"),
            (datetime.date(2026, 8, 4), "Grüngut"),
        ]

    def test_headings_that_print_their_year(self):
        import datetime

        from waste_collection_schedule.preprocessors import PdfMonthColumns

        rows = [
            self._row(800, ("Abfuhrkalender Gelbe Tonne 2027", 10)),
            # codespell:ignore-next-line februar
            self._row(780, ("Januar 2027", 20), ("Februar 2027", 120)),
            self._row(
                770, ("Do", 10), ("7", 30), ("🟡 1", 50), ("Do", 110), ("4", 130)
            ),
        ]
        records = list(
            PdfMonthColumns(
                read_cell=lambda cell, source: ["Gelbe Tonne"] if "🟡" in cell else [],
                day_pattern=r"\b(?:mo|di|mi|do|fr|sa|so)\s+(\d{1,2})\b",
                year_pattern=r"Gelbe Tonne (\d{4})",
            )(rows)
        )
        assert records == [(datetime.date(2027, 1, 7), "Gelbe Tonne")]


class TestPdfLayoutParser:
    """PdfLayoutParser exposes positioned pypdf text and pdfminer vectors."""

    class _FakePdfPage:
        def get(self, _key):
            return None

        def extract_text(self, visitor_text=None):
            if visitor_text is not None:
                visitor_text(" January 2026 ", None, [1, 0, 0, 1, 12, 34], None, 10)
            return "January 2026"

    class _FakeReader:
        def __init__(self, _stream):
            self.pages = [TestPdfLayoutParser._FakePdfPage()]

    class _FakeContainer(list):
        pass

    class _FakeCurve:
        x0, y0, x1, y1 = 10, 20, 19, 29
        stroking_color = (0.1, 0.2, 0.3)
        non_stroking_color = (0.4, 0.5, 0.6, 0.7)

    def _run(self, **kwargs):
        from waste_collection_schedule.parsers import PdfLayoutParser

        layout = self._FakeContainer([self._FakeCurve()])
        with (
            patch("pypdf.PdfReader", self._FakeReader),
            patch(
                "waste_collection_schedule.service.PdfPages.extract_pages",
                return_value=[layout],
            ),
            patch("pdfminer.layout.LTContainer", self._FakeContainer),
            patch("pdfminer.layout.LTCurve", self._FakeCurve),
        ):
            return PdfLayoutParser(**kwargs)(SimpleNamespace(content=b"%PDF-"))

    def test_returns_text_fragments_and_vector_geometry(self):
        layout = self._run(min_fragments=1, min_vectors=1)
        assert layout.text == "January 2026"
        assert layout.fragments[0] == (0, "January 2026", 12.0, 34.0)
        assert layout.vectors[0] == (
            0,
            10.0,
            20.0,
            19.0,
            29.0,
            (0.1, 0.2, 0.3),
            (0.4, 0.5, 0.6, 0.7),
        )

    def test_minimum_counts_flag_changed_pdf(self):
        from waste_collection_schedule.response_shape import ResponseShapeError

        with pytest.raises(ResponseShapeError):
            self._run(min_vectors=2)


class TestPdfWordLayoutParser:
    """Exercise shared word coordinates and colour handling with a tiny PDF."""

    @staticmethod
    def response():
        from io import BytesIO

        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        writer = PdfWriter()
        page = writer.add_blank_page(width=200, height=100)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(b"0.5 g 10 10 60 30 re f\nBT /F1 12 Tf 20 20 Td (12 13) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        output = BytesIO()
        writer.write(output)
        return SimpleNamespace(content=output.getvalue(), status_code=200)

    def test_words_keep_individual_positions_and_greyscale_fill(self):
        from waste_collection_schedule.parsers import EachResponse, PdfWordLayoutParser

        layouts = EachResponse(PdfWordLayoutParser(min_words=2, min_vectors=1))(
            [self.response(), self.response()]
        )
        assert len(layouts) == 2
        layout = layouts[0]
        assert [line.text for line in layout.lines] == ["12 13"]
        assert [word.text for word in layout.words] == ["12", "13"]
        assert 20 < layout.words[0].x < layout.words[1].x < 70
        assert layout.words[0].y == layout.words[1].y
        assert layout.vectors[0].fill_color == (0.5, 0.5, 0.5)

    def test_include_strokes_keeps_painted_area_of_stroked_lines(self):
        from io import BytesIO

        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        writer = PdfWriter()
        page = writer.add_blank_page(width=200, height=100)
        stream = DecodedStreamObject()
        # A calendar cell painted as a 12 pt wide horizontal stroke, as Latrobe's.
        stream.set_data(b"0.2 0.4 0.6 RG 12 w 10 50 m 40 50 l S")
        page[NameObject("/Contents")] = writer._add_object(stream)
        output = BytesIO()
        writer.write(output)
        response = SimpleNamespace(content=output.getvalue(), status_code=200)

        assert PdfWordLayoutParser(min_words=0)(response)[0].vectors == []
        (vector,) = PdfWordLayoutParser(min_words=0, include_strokes=True)(response)[
            0
        ].vectors
        assert (vector.x0, vector.x1) == pytest.approx((10, 40))
        assert (vector.y0, vector.y1) == pytest.approx((44, 56))
        assert vector.stroke_color == pytest.approx((0.2, 0.4, 0.6))
        assert vector.fill_color is None

    def test_visible_only_drops_clipped_and_painted_over_text(self):
        from io import BytesIO

        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        writer = PdfWriter(clone_from=PdfReader(BytesIO(self.response().content)))
        stream = DecodedStreamObject()
        stream.set_data(
            # "11" is covered by a later fill, "22" is outside the clip that
            # ends with Q, "33" is inside it and "44" follows it.
            b"BT /F1 12 Tf 20 20 Td (11) Tj ET 0.5 g 10 10 40 30 re f 0 g "
            b"q 60 0 40 100 re W n BT /F1 12 Tf 120 20 Td (22) Tj ET "
            b"BT /F1 12 Tf 70 20 Td (33) Tj ET Q "
            b"BT /F1 12 Tf 160 20 Td (44) Tj ET"
        )
        writer.pages[0][NameObject("/Contents")] = writer._add_object(stream)
        output = BytesIO()
        writer.write(output)
        response = SimpleNamespace(content=output.getvalue(), status_code=200)

        def words(**options):
            layout = PdfWordLayoutParser(min_words=0, **options)(response)[0]
            return sorted(word.text for word in layout.words)

        assert words() == ["11", "22", "33", "44"]
        assert words(visible_only=True) == ["33", "44"]

    @staticmethod
    def image_response(
        data, *, width=4, height=4, space="/DeviceRGB", bits=8, filt=None
    ):
        """A page whose only content is one 40 x 40 pt image XObject."""
        from io import BytesIO

        from pypdf import PdfWriter
        from pypdf.generic import (
            ArrayObject,
            DecodedStreamObject,
            DictionaryObject,
            NameObject,
            NumberObject,
        )

        writer = PdfWriter()
        page = writer.add_blank_page(width=200, height=100)
        image = DecodedStreamObject()
        image.set_data(data)
        image.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(width),
                NameObject("/Height"): NumberObject(height),
                NameObject("/ColorSpace"): NameObject(space),
                NameObject("/BitsPerComponent"): NumberObject(bits),
            }
        )
        if filt:
            image[NameObject("/Filter")] = ArrayObject([NameObject(filt)])
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/XObject"): DictionaryObject(
                    {NameObject("/Im1"): writer._add_object(image)}
                )
            }
        )
        content = DecodedStreamObject()
        content.set_data(b"q 40 0 0 40 10 10 cm /Im1 Do Q")
        page[NameObject("/Contents")] = writer._add_object(content)
        output = BytesIO()
        writer.write(output)
        return SimpleNamespace(content=output.getvalue(), status_code=200)

    BLUE = (10, 70, 112)
    YELLOW = (250, 176, 64)

    def test_images_are_ignored_unless_asked_for(self):
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        response = self.image_response(bytes(self.BLUE) * 16)
        assert PdfWordLayoutParser(min_words=0)(response)[0].vectors == []
        assert (
            PdfWordLayoutParser(min_words=0, include_images=False)(response)[0].vectors
            == []
        )

    def test_include_images_reports_a_one_colour_image_once(self):
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        response = self.image_response(bytes(self.BLUE) * 16)
        (vector,) = PdfWordLayoutParser(min_words=0, include_images=True)(response)[
            0
        ].vectors
        assert (vector.x0, vector.x1) == pytest.approx((10, 50))
        assert (vector.y0, vector.y1) == pytest.approx((10, 50))
        assert vector.fill_color == pytest.approx(
            tuple(c / 255 for c in self.BLUE), abs=0.02
        )
        assert vector.stroke_color is None

    def test_include_images_reports_each_colour_of_a_split_image(self):
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        # 4 x 4 pixels, the left half blue and the right half yellow.
        row = bytes(self.BLUE) * 2 + bytes(self.YELLOW) * 2
        response = self.image_response(row * 4)
        vectors = PdfWordLayoutParser(min_words=0, include_images=True)(response)[
            0
        ].vectors
        assert len(vectors) == 2
        assert {tuple(round(c * 255) for c in v.fill_color) for v in vectors} == {
            self.BLUE,
            self.YELLOW,
        }
        assert {(v.x0, v.y0, v.x1, v.y1) for v in vectors} == {(10, 10, 50, 50)}

    def test_include_images_reads_grey_and_cmyk_rasters(self):
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        parser = PdfWordLayoutParser(min_words=0, include_images=True)
        (grey,) = parser(self.image_response(b"\x80" * 16, space="/DeviceGray"))[
            0
        ].vectors
        assert grey.fill_color == pytest.approx((0.5, 0.5, 0.5), abs=0.02)
        # Pure cyan, with no black.
        (cyan,) = parser(
            self.image_response(bytes((255, 0, 0, 0)) * 16, space="/DeviceCMYK")
        )[0].vectors
        assert cyan.fill_color[0] < 0.1 < 0.5 < cyan.fill_color[2]

    def test_include_images_ignores_a_stray_edge_colour(self):
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        # One stray pixel in 16 is below a fifth of the image.
        data = bytes(self.BLUE) * 15 + bytes(self.YELLOW)
        response = self.image_response(data)
        vectors = PdfWordLayoutParser(min_words=0, include_images=True)(response)[
            0
        ].vectors
        assert len(vectors) == 1

    def test_include_images_skips_an_image_above_the_size_cap(self, monkeypatch):
        from waste_collection_schedule import parsers
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        parser = PdfWordLayoutParser(min_words=0, include_images=True)
        response = self.image_response(bytes(self.BLUE) * 16)
        # The declared 4 x 4 pixels decide, before any pixel is decoded.
        monkeypatch.setattr(parsers, "_MAX_IMAGE_PIXELS", 16)
        assert len(parser(response)[0].vectors) == 1
        monkeypatch.setattr(parsers, "_MAX_IMAGE_PIXELS", 15)
        assert parser(response)[0].vectors == []

    @pytest.mark.parametrize(
        "kwargs",
        [
            # Not a JPEG although it says so.
            {"data": b"not a jpeg", "filt": "/DCTDecode"},
            # Pixel data of the wrong length for the declared size.
            {"data": b"\x00" * 5},
            # 16 bits per component is not read.
            {"data": b"\x00" * 96, "bits": 16},
            # An encoding PIL cannot read as a raster.
            {"data": b"garbage", "filt": "/CCITTFaxDecode"},
        ],
    )
    def test_include_images_skips_an_unreadable_image(self, kwargs):
        from waste_collection_schedule.parsers import PdfWordLayoutParser

        response = self.image_response(**kwargs)
        assert (
            PdfWordLayoutParser(min_words=0, include_images=True)(response)[0].vectors
            == []
        )

    def test_minimum_counts_reject_incomplete_layout(self):
        from waste_collection_schedule.parsers import PdfWordLayoutParser
        from waste_collection_schedule.response_shape import ResponseShapeError

        for kwargs in ({"min_words": 3}, {"min_vectors": 2}):
            with pytest.raises(ResponseShapeError, match="too few positioned words"):
                PdfWordLayoutParser(**kwargs)(self.response())

    @pytest.mark.parametrize(
        "value,expected",
        [
            (0.5, (0.5, 0.5, 0.5)),
            ([0.5], (0.5, 0.5, 0.5)),
            ((0.1, 0.2, 0.3), (0.1, 0.2, 0.3)),
            ((0.1, 0.2, 0.3, 0.4), (0.1, 0.2, 0.3, 0.4)),
            ((0.5, "Pattern1"), None),
            ("Pattern1", None),
            (None, None),
        ],
    )
    def test_shared_colour_validation(self, value, expected):
        from waste_collection_schedule.parsers import _pdf_color

        assert _pdf_color(value, grayscale_to_rgb=True) == expected
        # Existing callers retain the original greyscale representation.
        assert _pdf_color(0.5) == (0.5,)


class TestGermanBinLabelCleaner:
    """Rhythm and size leave a label only when the rest is a known stream."""

    @pytest.mark.parametrize(
        "label,expected",
        [
            ("Restabfall -2 wö.-", "general_waste"),
            ("Restmüll 2W", "general_waste"),
            ("Restmülltonne 60 l - 1.100 l, 2 wö", "general_waste"),
            ("Restabfall 2wö 1100", "general_waste"),
            ("Restmüll Tonnen und Container 14-täglich", "general_waste"),
            ("Restmüll 1.100l, wöchentliche Abfuhr -", "general_waste"),
            ("Restmülltonne 4-wöchentliche Leerung", "general_waste"),
            ("Großbehälter Papier 1x/Wo.", "paper"),
            ("Gelbe Tonne (verlegt)", "recyclables"),
            ("Kunststoffe & Metalle (verlegt)", "recyclables"),
            ("Papier & Pappe (verlegt)", "paper"),
            ("Bioabfälle (verlegt)", "organic"),
            ("Grüne Tonne plus 4-Radbehälter wöchentlich", "recyclables"),
            ("Restabfall 2-Rad Behaelter 02-woechentl.", "general_waste"),
            ("Papierabfuhr 4-Rad Container 04-woechentl.", "paper"),
        ],
    )
    def test_qualifier_is_dropped(self, label, expected):
        from waste_collection_schedule import waste_types as wt
        from waste_collection_schedule.transformers import (
            ICSTransformer,
            german_bin_label_cleaner,
        )

        known = {"Grüne Tonne plus": wt.RECYCLABLES}
        transform = ICSTransformer(
            type_value_map=known,
            clean=german_bin_label_cleaner(known),
            carry_raw_label=True,
        )
        collection = transform((datetime.date(2026, 1, 5), label))
        assert collection.waste_type.id == expected
        assert collection.original_label == label

    @pytest.mark.parametrize(
        "label", ["Gelbe Tonne (entfällt)", "Flohmarkt 2wö", "Gelbe Großbehälter", ""]
    )
    def test_anything_else_is_returned_whole(self, label):
        from waste_collection_schedule.transformers import german_bin_label_cleaner

        assert german_bin_label_cleaner()(label) == label


class TestIcsRepairs:
    """Unconditional repairs applied to every feed before it is converted."""

    def _repair(self, ics_data):
        from waste_collection_schedule.service.ICS import _repair_ics_data

        return _repair_ics_data(ics_data)

    def test_repeated_summary_keeps_the_first_and_spares_the_alarm(self):
        """A repeated SUMMARY reached the title as the repr of a list."""
        repaired = self._repair(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Papier\r\n"
            "DTSTART;VALUE=DATE:20260709\r\n"
            "SUMMARY: Entsorgung\r\n  Papier\r\nDESCRIPTION:eins\r\n"
            "BEGIN:VALARM\r\nSUMMARY:Alarm\r\nDESCRIPTION:Erinnerung\r\n"
            "END:VALARM\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nSUMMARY:Bio\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        assert re.findall(r"SUMMARY:(.*)\r", repaired) == ["Papier", "Alarm", "Bio"]
        assert "Entsorgung" not in repaired
        assert "DESCRIPTION:eins" in repaired and "DESCRIPTION:Erinnerung" in repaired

    def test_empty_vtimezone_and_its_references_are_dropped(self):
        """A VTIMEZONE with no STANDARD/DAYLIGHT defines no offset at all."""
        repaired = self._repair(
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VTIMEZONE\r\nTZID:W. Europe Standard Time\r\nEND:VTIMEZONE\r\n"
            "BEGIN:VEVENT\r\n"
            "DTSTART;TZID=W. Europe Standard Time;VALUE=DATE:20260709\r\n"
            "SUMMARY:Restmüll\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        assert "VTIMEZONE" not in repaired
        assert "DTSTART;VALUE=DATE:20260709\r\n" in repaired
        assert "SUMMARY:Restmüll" in repaired

    def test_populated_vtimezone_is_left_alone(self):
        ics_data = (
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VTIMEZONE\r\nTZID:Europe/Berlin\r\n"
            "BEGIN:STANDARD\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\n"
            "DTSTART:19701025T030000\r\nEND:STANDARD\r\n"
            "END:VTIMEZONE\r\n"
            "BEGIN:VEVENT\r\n"
            "DTSTART;TZID=Europe/Berlin:20260709T060000\r\n"
            "SUMMARY:Restmüll\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        assert self._repair(ics_data) == ics_data

    def test_bare_until_is_expanded_against_a_floating_dtstart(self):
        repaired = self._repair(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            "DTSTART:20260729T070000\r\n"
            "RRULE:FREQ=WEEKLY;INTERVAL=4;UNTIL=20310724\r\n"
            "SUMMARY:BLUE\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        assert "UNTIL=20310724T000000\r\n" in repaired

    def test_bare_until_is_expanded_to_utc_against_an_aware_dtstart(self):
        repaired = self._repair(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            "DTSTART;TZID=Europe/London:20260729T070000\r\n"
            "RRULE:FREQ=WEEKLY;UNTIL=20310724\r\n"
            "SUMMARY:BLUE\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        assert "UNTIL=20310724T000000Z\r\n" in repaired

    def test_until_left_alone_when_dtstart_is_date_only(self):
        """A date-only DTSTART wants the date-only UNTIL it already has."""
        ics_data = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            "DTSTART;VALUE=DATE:20260729\r\n"
            "RRULE:FREQ=WEEKLY;UNTIL=20310724\r\n"
            "SUMMARY:BLUE\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        assert self._repair(ics_data) == ics_data

    def test_until_that_already_has_a_time_is_left_alone(self):
        ics_data = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
            "DTSTART:20260729T070000\r\n"
            "RRULE:FREQ=WEEKLY;UNTIL=20310724T235959\r\n"
            "SUMMARY:BLUE\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        assert self._repair(ics_data) == ics_data


class TestIcsYearRetrieverOptionalUrls:
    """Extra per-contractor feeds merged into a year, best effort."""

    def _source(self):
        source = MagicMock()
        source.params = {"district": "Ruesting"}
        return source

    def _feed(self, populated=True):
        response = MagicMock()
        response.status_code = 200
        response.text = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20260709\r\n"
            "SUMMARY:Restmüll\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
            if populated
            else "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
        )
        return response

    # The feeds above are dated, so the clock is pinned rather than left to
    # drift past them.
    frozen = staticmethod(lambda: freeze_time("2026-07-01"))

    def test_optional_feeds_are_merged_and_failures_skipped(self):
        from waste_collection_schedule.service.ICS import IcsYearRetriever

        source = self._source()
        main, extra = self._feed(), self._feed()
        source.session.get.side_effect = [main, OSError("404"), extra]

        retriever = IcsYearRetriever(
            url="https://example.com/main.ics",
            optional_urls=lambda year, **_: [
                f"https://example.com/{year}/gone.ics",
                "https://example.com/extra.ics",
            ],
            lookahead_month=None,
        )
        with self.frozen():
            assert retriever(source) == [main, extra]

    def test_fallback_url_list_is_tried_in_order(self):
        from waste_collection_schedule.service.ICS import IcsYearRetriever

        source = self._source()
        found = self._feed()
        source.session.get.side_effect = [OSError("404"), OSError("404"), found]

        retriever = IcsYearRetriever(
            url="https://example.com/a.ics",
            fallback_url=lambda year, **_: [
                "https://example.com/b.ics",
                "https://example.com/c.ics",
            ],
            lookahead_month=None,
        )
        with self.frozen():
            assert retriever(source) == [found]
        assert source.session.get.call_args.args[0] == "https://example.com/c.ics"

    def test_a_required_year_still_raises_when_nothing_comes_back(self):
        from waste_collection_schedule.service.ICS import IcsYearRetriever

        source = self._source()
        source.session.get.side_effect = OSError("404")

        retriever = IcsYearRetriever(url="https://example.com/main.ics")
        with self.frozen(), pytest.raises(ValueError):
            retriever(source)

    def test_require_lookahead_false_tolerates_the_extra_year(self):
        from waste_collection_schedule.service.ICS import IcsYearRetriever

        source = self._source()
        main = self._feed()
        source.session.get.side_effect = [main, OSError("not published yet")]

        retriever = IcsYearRetriever(
            url=lambda year, **_: f"https://example.com/{year}.ics",
            lookahead_month=1,  # always looks ahead, whatever today is
            require_lookahead=False,
        )
        with self.frozen():
            assert retriever(source) == [main]

    def test_require_lookahead_defaults_to_insisting_on_every_year(self):
        from waste_collection_schedule.service.ICS import IcsYearRetriever

        source = self._source()
        source.session.get.side_effect = [self._feed(), OSError("not published yet")]

        retriever = IcsYearRetriever(
            url=lambda year, **_: f"https://example.com/{year}.ics",
            lookahead_month=1,
        )
        with self.frozen(), pytest.raises(ValueError):
            retriever(source)

    def _year_end_retriever(self):
        from waste_collection_schedule.service.ICS import IcsYearRetriever

        return IcsYearRetriever(
            url=lambda year, **_: f"https://example.com/{year}.ics",
            fallback_url="https://example.com/",
            lookahead_month=1,
        )

    def _page(self):
        page = MagicMock()
        page.text = "<!DOCTYPE html><html></html>"
        return page

    def test_a_used_up_current_year_leaves_next_year_standing(self):
        source = self._source()
        upcoming = self._feed()
        source.session.get.side_effect = [
            self._feed(populated=False),
            self._page(),
            upcoming,
        ]
        with self.frozen():
            assert self._year_end_retriever()(source) == [upcoming]

    def test_a_used_up_current_year_keeps_its_extra_feeds(self):
        from waste_collection_schedule.service.ICS import IcsYearRetriever

        source = self._source()
        past, paper, upcoming = self._feed(), self._feed(), self._feed()
        past.text = past.text.replace("20260709", "20260609")
        source.session.get.side_effect = [past, paper, upcoming, OSError("404")]
        retriever = IcsYearRetriever(
            url=lambda year, **_: f"https://example.com/{year}.ics",
            optional_urls=lambda year, **_: [f"https://example.com/paper{year}.ics"],
            lookahead_month=1,
        )
        with self.frozen():
            assert retriever(source) == [paper, upcoming]

    def test_a_used_up_current_year_raises_without_a_next_year(self):
        source = self._source()
        source.session.get.side_effect = [
            self._feed(populated=False),
            self._page(),
            self._feed(populated=False),
            self._page(),
        ]
        with self.frozen(), pytest.raises(ValueError, match="No ICS entries found"):
            self._year_end_retriever()(source)

    def test_a_current_year_without_a_calendar_still_raises(self):
        source = self._source()
        source.session.get.side_effect = [self._page(), self._page(), self._feed()]
        with self.frozen(), pytest.raises(ValueError, match="No ICS entries found"):
            self._year_end_retriever()(source)


class TestIcsSessionRetrieverFeedFromLastStep:
    """A form submission whose own response is the calendar."""

    def _source(self):
        source = MagicMock()
        source.params = {"uprn": "12345"}
        return source

    def test_last_step_response_is_the_feed(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source()
        page, submitted = MagicMock(), MagicMock()
        source.session.request.side_effect = [page, submitted]

        retriever = IcsSessionRetriever(
            steps=[
                {"url": "https://example.com/form"},
                {"method": "POST", "url": "https://example.com/submit"},
            ],
            lookahead_month=None,
        )
        assert retriever(source) == [submitted]
        # No separate calendar download was issued.
        source.session.get.assert_not_called()

    def test_a_json_step_body_is_forwarded(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source()
        source.session.request.return_value = MagicMock()

        retriever = IcsSessionRetriever(
            steps=[
                {
                    "method": "POST",
                    "url": "https://example.com/lookup",
                    "json": lambda uprn, **_: {"query": uprn},
                }
            ],
            lookahead_month=None,
        )
        retriever(source)

        assert source.session.request.call_args.kwargs["json"] == {"query": "12345"}

    def test_lookahead_month_none_runs_the_chain_once(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source()
        source.session.get.return_value = MagicMock()

        with patch("waste_collection_schedule.service.ICS.datetime.date") as mock_date:
            mock_date.today.return_value = datetime.date(2026, 12, 15)
            retriever = IcsSessionRetriever(
                feed_url="https://example.com/feed.ics", lookahead_month=None
            )
            feeds = retriever(source)

        assert len(feeds) == 1

    def test_neither_a_feed_url_nor_a_step_is_rejected(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        with pytest.raises(ValueError):
            IcsSessionRetriever()


class TestIcsConfiguredRetriever:
    """The ICS platform's own retriever, driven entirely by the user's PARAMS.

    This is what the generic ``ics`` source and the ~178 doc/ics/yaml providers
    reach through, and only 4 of ``ics``'s 9 TEST_CASES are recorded, so the
    branches below are asserted directly rather than left to replay.
    """

    def _source(self, **params):
        source = MagicMock()
        source.params = params
        return source

    def _response(self, text="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", content=None):
        resp = MagicMock()
        resp.text = text
        resp.content = content if content is not None else text.encode()
        return resp

    def test_a_plain_get_sends_the_default_browser_user_agent(self):
        from waste_collection_schedule.service.ICS import (
            ICS_FEED_HEADERS,
            IcsConfiguredRetriever,
        )

        source = self._source(url="https://example.com/feed.ics")
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.get.return_value = self._response("CAL")
            assert IcsConfiguredRetriever()(source) == ["CAL"]

        assert http.get.call_args.args == ("https://example.com/feed.ics",)
        assert http.get.call_args.kwargs["headers"] == ICS_FEED_HEADERS
        assert http.get.call_args.kwargs["verify"] is True
        assert http.get.call_args.kwargs["params"] is None

    def test_configured_headers_merge_over_the_default_key_by_key(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(
            url="https://example.com/feed.ics",
            headers={"Referer": "https://example.com/", "user-agent": "mine"},
        )
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.get.return_value = self._response()
            IcsConfiguredRetriever()(source)

        assert http.get.call_args.kwargs["headers"] == {
            "user-agent": "mine",
            "Referer": "https://example.com/",
        }

    def test_list_valued_params_are_flattened_into_repeated_keys(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(
            url="https://example.com/feed.ics",
            params={"types[]": ["restmuell", "biomuell"], "city": "2,3,4"},
        )
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.get.return_value = self._response()
            IcsConfiguredRetriever()(source)

        # curl_cffi would otherwise send the list as a Python repr.
        assert http.get.call_args.kwargs["params"] == [
            ("types[]", "restmuell"),
            ("types[]", "biomuell"),
            ("city", "2,3,4"),
        ]

    def test_a_post_sends_the_params_as_form_data(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(
            url="https://example.com/ics.php",
            method="POST",
            params={"street": 8},
        )
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.post.return_value = self._response()
            IcsConfiguredRetriever()(source)

        http.get.assert_not_called()
        assert http.post.call_args.kwargs["data"] == [("street", 8)]

    def test_an_unknown_method_is_reported_against_the_method_argument(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/feed.ics", method="PUT")
        with (
            patch("waste_collection_schedule.service.ICS.requests"),
            pytest.raises(SourceArgumentNotFoundWithSuggestions),
        ):
            IcsConfiguredRetriever()(source)

    def test_webcal_is_rewritten_to_https(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="webcal://example.com/feed.ics")
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.get.return_value = self._response()
            IcsConfiguredRetriever()(source)

        assert http.get.call_args.args == ("https://example.com/feed.ics",)

    def test_a_utf8_bom_switches_the_response_encoding(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/feed.ics")
        response = self._response(content=b"\xef\xbb\xbfBEGIN:VCALENDAR")
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.get.return_value = response
            IcsConfiguredRetriever()(source)

        assert response.encoding == "UTF-8-SIG"

    def test_a_body_without_a_bom_is_read_as_utf8(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/feed.ics")
        response = self._response()
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.get.return_value = response
            IcsConfiguredRetriever()(source)

        assert response.encoding == "utf-8"

    def test_a_year_wildcard_in_the_url_is_filled_in(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/{%Y}/feed.ics")
        with (
            freeze_time("2026-07-01"),
            patch("waste_collection_schedule.service.ICS.requests") as http,
        ):
            http.get.return_value = self._response()
            assert len(IcsConfiguredRetriever()(source)) == 1

        assert http.get.call_args.args == ("https://example.com/2026/feed.ics",)

    def test_a_year_field_is_written_into_the_request_params(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(
            url="https://example.com/feed.ics",
            year_field="year",
            params={"city": "2"},
        )
        with (
            freeze_time("2026-07-01"),
            patch("waste_collection_schedule.service.ICS.requests") as http,
        ):
            http.get.return_value = self._response()
            IcsConfiguredRetriever()(source)

        assert http.get.call_args.kwargs["params"] == [("city", "2"), ("year", "2026")]

    def test_a_year_field_without_params_names_both_arguments(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentExceptionMultiple,
        )
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/feed.ics", year_field="year")
        with (
            freeze_time("2026-07-01"),
            patch("waste_collection_schedule.service.ICS.requests"),
            pytest.raises(SourceArgumentExceptionMultiple),
        ):
            IcsConfiguredRetriever()(source)

    def test_in_december_next_years_calendar_is_fetched_too(self):
        """The branch replay cannot observe for eleven months of the year."""
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(
            url="https://example.com/feed.ics",
            year_field="jahr",
            params={"city": "2"},
        )
        with (
            freeze_time("2026-12-15"),
            patch("waste_collection_schedule.service.ICS.requests") as http,
        ):
            http.get.side_effect = [self._response("THIS"), self._response("NEXT")]
            assert IcsConfiguredRetriever()(source) == ["THIS", "NEXT"]

        assert [call.kwargs["params"] for call in http.get.call_args_list] == [
            [("city", "2"), ("jahr", "2026")],
            [("city", "2"), ("jahr", "2027")],
        ]

    def test_in_december_a_failed_next_year_is_swallowed(self):
        """A provider that has not published next year must not break this one."""
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/{%Y}/feed.ics")
        with (
            freeze_time("2026-12-15"),
            patch("waste_collection_schedule.service.ICS.requests") as http,
        ):
            http.get.side_effect = [self._response("THIS"), OSError("404")]
            assert IcsConfiguredRetriever()(source) == ["THIS"]

    def test_outside_december_only_the_current_year_is_fetched(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/{%Y}/feed.ics")
        with (
            freeze_time("2026-11-30"),
            patch("waste_collection_schedule.service.ICS.requests") as http,
        ):
            http.get.return_value = self._response("THIS")
            assert IcsConfiguredRetriever()(source) == ["THIS"]

        assert http.get.call_count == 1

    def test_verify_ssl_and_impersonate_reach_the_transport(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(
            url="https://example.com/feed.ics",
            verify_ssl=False,
            impersonate="chrome124",
        )
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            http.get.return_value = self._response()
            IcsConfiguredRetriever()(source)

        assert http.get.call_args.kwargs["verify"] is False
        assert http.get.call_args.kwargs["impersonate"] == "chrome124"

    def test_a_file_is_read_from_disk_instead_of_fetched(self, tmp_path):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        feed = tmp_path / "cal.ics"
        feed.write_text("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", encoding="utf-8")

        source = self._source(file=str(feed))
        with patch("waste_collection_schedule.service.ICS.requests") as http:
            assert IcsConfiguredRetriever()(source) == [
                "BEGIN:VCALENDAR\nEND:VCALENDAR\n"
            ]
        http.get.assert_not_called()

    def test_a_missing_file_is_reported_against_the_file_argument(self, tmp_path):
        from waste_collection_schedule.exceptions import SourceArgumentException
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(file=str(tmp_path / "absent.ics"))
        with pytest.raises(SourceArgumentException):
            IcsConfiguredRetriever()(source)

    def test_the_deprecated_version_param_warns_and_is_otherwise_ignored(self, caplog):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/feed.ics", version=1)
        with (
            caplog.at_level("WARNING"),
            patch("waste_collection_schedule.service.ICS.requests") as http,
        ):
            http.get.return_value = self._response("CAL")
            assert IcsConfiguredRetriever()(source) == ["CAL"]

        assert "'version' parameter is deprecated" in caplog.text

    def test_no_version_param_means_no_warning(self, caplog):
        from waste_collection_schedule.service.ICS import IcsConfiguredRetriever

        source = self._source(url="https://example.com/feed.ics")
        with (
            caplog.at_level("WARNING"),
            patch("waste_collection_schedule.service.ICS.requests") as http,
        ):
            http.get.return_value = self._response()
            IcsConfiguredRetriever()(source)

        assert "deprecated" not in caplog.text


class TestIcsConfiguredParser:
    """The matching converter: ICS options read off the user's own params."""

    def _feed(self, summary="Rubbish / Recycling", date="20260710"):
        return (
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\n"
            "BEGIN:VEVENT\r\n"
            f"UID:{summary}-{date}\r\n"
            f"DTSTART;VALUE=DATE:{date}\r\n"
            f"SUMMARY:{summary}\r\n"
            "LOCATION:Kerbside\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n"
        )

    def _source(self, **params):
        source = MagicMock()
        source.params = params
        return source

    def test_every_feed_body_is_converted_and_merged(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        source = self._source()
        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()(
                [
                    self._feed("Rubbish", "20260710"),
                    self._feed("Recycling", "20260717"),
                ],
                source,
            )

        assert [(e.date, e.title) for e in events] == [
            (datetime.date(2026, 7, 10), "Rubbish"),
            (datetime.date(2026, 7, 17), "Recycling"),
        ]

    def test_location_survives_onto_the_record(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()([self._feed("Rubbish")], self._source())

        assert events[0].location == "Kerbside"

    def test_split_at_from_the_user_params_splits_one_event_in_two(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        source = self._source(split_at=" / ")
        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()([self._feed()], source)

        assert [e.title for e in events] == ["Rubbish", "Recycling"]

    def test_a_string_offset_is_coerced_and_shifts_the_date(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        # The config flow's number widget can hand back a str; the year-field
        # arithmetic and ICS both want a plain int.
        source = self._source(offset="1")
        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()([self._feed("Rubbish")], source)

        assert events[0].date == datetime.date(2026, 7, 11)

    def test_an_empty_offset_is_treated_as_unset(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        source = self._source(offset="")
        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()([self._feed("Rubbish")], source)

        assert events[0].date == datetime.date(2026, 7, 10)

    def test_a_regex_trims_the_wording_around_the_bin_name(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        source = self._source(regex=r"^Collection: (.*)$")
        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()([self._feed("Collection: Rubbish")], source)

        assert events[0].title == "Rubbish"

    def test_a_title_template_can_read_another_field(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        source = self._source(title_template="{{date.location}}")
        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()([self._feed("Rubbish")], source)

        assert events[0].title == "Kerbside"

    def test_an_empty_title_template_falls_back_to_the_summary(self):
        from waste_collection_schedule.service.ICS import IcsConfiguredParser

        source = self._source(title_template="")
        with freeze_time("2026-07-01"):
            events = IcsConfiguredParser()([self._feed("Rubbish")], source)

        assert events[0].title == "Rubbish"


class TestSelectOptionResolution:
    """Reading a form's own ``<select>`` and matching a config value to it.

    Stands in for ``regioentsorgung_de``, which has no cassette (#7051): its
    servlet only accepts a value it has just offered.
    """

    _PAGE = """
    <form>
      <select name="Ort">
        <option value="1">Würselen</option>
        <option value="2">  Bad   Münstereifel </option>
        <option value=""></option>
      </select>
      <select name="Hausnummer">
        <option value="200"></option>
        <option value="10">10</option>
      </select>
    </form>
    """

    def test_options_are_read_per_select_in_document_order(self):
        from waste_collection_schedule.service.ICS import select_options

        # Surrounding whitespace is trimmed but runs *inside* the label are
        # kept, which is why resolve_select_option collapses them when matching
        # rather than the scraper doing it.
        assert select_options(self._PAGE, "Ort") == ["Würselen", "Bad   Münstereifel"]

    def test_an_option_with_no_text_falls_back_to_its_value(self):
        from waste_collection_schedule.service.ICS import select_options

        assert select_options(self._PAGE, "Hausnummer") == ["200", "10"]

    def test_an_unknown_select_has_no_options(self):
        from waste_collection_schedule.service.ICS import select_options

        assert select_options(self._PAGE, "Strasse") == []

    def test_an_exact_value_is_returned_unchanged(self):
        from waste_collection_schedule.service.ICS import resolve_select_option

        assert resolve_select_option("city", "Würselen", ["Würselen"]) == "Würselen"

    def test_case_and_repeated_whitespace_are_ignored_when_matching(self):
        from waste_collection_schedule.service.ICS import resolve_select_option

        options = ["Bad Münstereifel"]
        resolved = resolve_select_option("city", "bad   MÜNSTEREIFEL", options)
        # The provider's own spelling is what gets submitted back.
        assert resolved == "Bad Münstereifel"

    def test_a_miss_names_the_config_argument_and_lists_the_options(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.service.ICS import resolve_select_option

        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
            resolve_select_option("city", "Aachen", ["Würselen", "Alsdorf"])
        assert "Würselen" in str(raised.value)

    def test_an_empty_option_list_blames_the_earlier_choices(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound
        from waste_collection_schedule.service.ICS import resolve_select_option

        with pytest.raises(SourceArgumentNotFound) as raised:
            resolve_select_option("house_number", "200", [])
        assert "other address arguments" in str(raised.value)


class TestIcsSessionRetrieverSelectSteps:
    """The cascading-form hook and the per-step encoding it needs."""

    _PAGE = (
        '<select name="Ort"><option value="1">Würselen</option></select>'
        '<select name="Strasse"><option value="7">Merzbrück</option></select>'
    )

    def _source(self, **params):
        source = MagicMock()
        source.params = params
        return source

    def _page(self, text):
        response = MagicMock()
        response.text = text
        response.encoding = "sentinel"
        return response

    def test_a_select_resolves_the_param_to_the_forms_own_spelling(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(city="würselen")
        page, download = self._page(self._PAGE), self._page("BEGIN:VCALENDAR")
        source.session.request.side_effect = [page, download]

        retriever = IcsSessionRetriever(
            steps=[
                {"url": "https://example.com/servlet", "select": {"Ort": "city"}},
                {
                    "url": "https://example.com/servlet",
                    "method": "POST",
                    "data": lambda city, **_: {"Ort": city},
                },
            ],
            lookahead_month=None,
        )
        assert retriever(source) == [download]
        # The second POST carries the option, not what the user typed.
        assert source.session.request.call_args.kwargs["data"] == {"Ort": "Würselen"}

    def test_several_selects_on_one_step_are_all_resolved(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(city="würselen", street="merzbrück")
        page = self._page(self._PAGE)
        source.session.request.return_value = page

        retriever = IcsSessionRetriever(
            steps=[
                {
                    "url": "https://example.com/servlet",
                    "select": {"Ort": "city", "Strasse": "street"},
                }
            ],
            lookahead_month=None,
        )
        retriever(source)
        # Resolution writes back into the running context, not source.params.
        assert source.params == {"city": "würselen", "street": "merzbrück"}

    def test_a_non_string_param_is_matched_as_text(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(house_number=200)
        page = self._page(
            '<select name="Hausnummer"><option value="200">200</option></select>'
        )
        download = self._page("BEGIN:VCALENDAR")
        source.session.request.side_effect = [page, download]

        retriever = IcsSessionRetriever(
            steps=[
                {
                    "url": "https://example.com/servlet",
                    "select": {"Hausnummer": "house_number"},
                },
                {
                    "url": "https://example.com/servlet",
                    "method": "POST",
                    "data": lambda house_number, **_: {"Hausnummer": house_number},
                },
            ],
            lookahead_month=None,
        )
        retriever(source)
        assert source.session.request.call_args.kwargs["data"] == {"Hausnummer": "200"}

    def test_a_value_the_form_does_not_offer_raises_before_the_next_step(self):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(city="Aachen")
        source.session.request.return_value = self._page(self._PAGE)

        retriever = IcsSessionRetriever(
            steps=[
                {"url": "https://example.com/servlet", "select": {"Ort": "city"}},
                {"url": "https://example.com/servlet", "method": "POST"},
            ],
            lookahead_month=None,
        )
        with pytest.raises(SourceArgumentNotFoundWithSuggestions):
            retriever(source)
        assert source.session.request.call_count == 1

    def test_a_step_encoding_is_forced_before_its_text_is_read(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(city="Würselen")
        page, download = self._page(self._PAGE), self._page("BEGIN:VCALENDAR")
        source.session.request.side_effect = [page, download]

        retriever = IcsSessionRetriever(
            steps=[
                {
                    "url": "https://example.com/servlet",
                    "encoding": "utf-8",
                    "select": {"Ort": "city"},
                },
                {"url": "https://example.com/servlet", "method": "POST"},
            ],
            lookahead_month=None,
        )
        retriever(source)
        assert page.encoding == "utf-8"

    def test_a_step_without_an_encoding_key_is_left_alone(self):
        """The constructor's `encoding` is the calendar's, not every step's."""
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(city="Würselen")
        page, download = self._page(self._PAGE), self._page("BEGIN:VCALENDAR")
        source.session.request.side_effect = [page, download]

        retriever = IcsSessionRetriever(
            steps=[
                {"url": "https://example.com/servlet", "select": {"Ort": "city"}},
                {"url": "https://example.com/servlet", "method": "POST"},
            ],
            encoding="latin-1",
            lookahead_month=None,
        )
        retriever(source)
        assert page.encoding == "sentinel"
        # ...while the feed response still gets the constructor's encoding.
        assert download.encoding == "latin-1"

    def test_the_whole_chain_reruns_for_the_lookahead_year(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(city="Würselen")
        source.session.request.side_effect = [
            self._page(self._PAGE),
            self._page("BEGIN:VCALENDAR 2026"),
            self._page(self._PAGE),
            self._page("BEGIN:VCALENDAR 2027"),
        ]

        retriever = IcsSessionRetriever(
            steps=[
                {"url": "https://example.com/servlet", "select": {"Ort": "city"}},
                {
                    "url": "https://example.com/servlet",
                    "method": "POST",
                    "data": lambda year, **_: {"Zeitraum": f"Jahresübersicht {year}"},
                },
            ],
        )
        with freeze_time("2026-12-15"):
            feeds = retriever(source)

        assert [feed.text for feed in feeds] == [
            "BEGIN:VCALENDAR 2026",
            "BEGIN:VCALENDAR 2027",
        ]
        assert [
            call.kwargs["data"]
            for call in source.session.request.call_args_list
            if call.kwargs.get("data")
        ] == [
            {"Zeitraum": "Jahresübersicht 2026"},
            {"Zeitraum": "Jahresübersicht 2027"},
        ]

    def test_a_failed_lookahead_year_leaves_the_current_one_intact(self):
        from waste_collection_schedule.service.ICS import IcsSessionRetriever

        source = self._source(city="Würselen")
        this_year = self._page("BEGIN:VCALENDAR 2026")
        source.session.request.side_effect = [
            self._page(self._PAGE),
            this_year,
            OSError("not published yet"),
        ]

        retriever = IcsSessionRetriever(
            steps=[
                {"url": "https://example.com/servlet", "select": {"Ort": "city"}},
                {"url": "https://example.com/servlet", "method": "POST"},
            ],
        )
        with freeze_time("2026-12-15"):
            assert retriever(source) == [this_year]


class TestAbfallkalenderDecoder:
    """The shared reader for the abfallkalender vendor module (#7100).

    frankenberg_de and zva_sek_de run one vendor module and each hand-rolled its
    dropdown decoder, so the two drifted into four readings of one reply format.
    These are the readings that differed.
    """

    # The vendor's real shape, from a recorded get_strassen.php reply: a
    # placeholder text with no id in front of it, a `length` line before every
    # option, and a trailing `selectedIndex`.
    _REPLY = (
        "f.ak_strasse.options[0].text = 'Bitte wählen';"
        "f.ak_strasse.length = 2;"
        "f.ak_strasse.options[1].value = '51'; "
        "f.ak_strasse.options[1].text = 'Futterhof';"
        "f.ak_strasse.length = 3;"
        "f.ak_strasse.options[2].value = '52'; "
        "f.ak_strasse.options[2].text = 'Bürger's Gasse';"
        "f.ak_strasse.selectedIndex = 0;"
    )

    def test_ids_are_unquoted(self):
        """frankenberg_de kept the vendor's quotes and POSTed ak_strasse="'51'"."""
        from waste_collection_schedule.service.Abfallkalender import resolve

        assert resolve(self._REPLY, "Futterhof", argument="street") == "51"

    def test_a_label_containing_an_apostrophe_survives(self):
        """split("'")[1] truncates it; split(" = ", 1)[1][1:-1] does not."""
        from waste_collection_schedule.service.Abfallkalender import labels

        assert labels(self._REPLY) == ["Futterhof", "Bürger's Gasse"]

    def test_suggestions_are_labels_not_ids(self):
        """zva_sek_de's list interleaved the ids, which the user cannot type."""
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )
        from waste_collection_schedule.service.Abfallkalender import resolve

        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as excinfo:
            resolve(self._REPLY, "Nowhere", argument="street")
        assert excinfo.value.suggestions == ["Futterhof", "Bürger's Gasse"]

    def test_the_placeholder_option_is_not_an_option(self):
        """`options[0].text = 'Bitte wählen'` has no id, so it is not a choice."""
        from waste_collection_schedule.service.Abfallkalender import options

        assert options(self._REPLY) == [("51", "Futterhof"), ("52", "Bürger's Gasse")]

    def test_reading_survives_the_length_line_going_away(self):
        """Counting in threes assumes the vendor repeats it; scanning does not."""
        from waste_collection_schedule.service.Abfallkalender import options

        without_length = ";".join(
            part for part in self._REPLY.split(";") if ".length" not in part
        )
        assert options(without_length) == options(self._REPLY)

    def test_matching_is_case_insensitive_by_default(self):
        from waste_collection_schedule.service.Abfallkalender import resolve

        assert resolve(self._REPLY, "futterHOF", argument="street") == "51"

    def test_a_provider_may_pass_its_own_folding(self):
        """frankenberg_de folds "str."/"straße" together before comparing."""
        from waste_collection_schedule.service.Abfallkalender import resolve

        assert (
            resolve(
                self._REPLY,
                " FUTTER HOF ",
                argument="street",
                normalise=lambda v: v.lower().replace(" ", ""),
            )
            == "51"
        )


class TestWestLothianJsonFallback:
    """The bin list West Lothian embeds when its own ICS generation fails."""

    def test_collections_blob_is_rendered_as_a_calendar(self):
        from waste_collection_schedule.service.ICS import ICS
        from waste_collection_schedule.source.westlothian_gov_uk import (
            _calendar_from_collections,
        )

        ics_data = _calendar_from_collections(
            json.dumps(
                [
                    {"binType": "GREY", "nextCollectionISO": "2026-08-05"},
                    {"binType": "BROWN", "nextCollectionISO": "2026-08-07"},
                ]
            )
        )

        with freeze_time("2026-08-01"):
            entries = ICS().convert(ics_data)

        assert entries == [
            (datetime.date(2026, 8, 5), "GREY"),
            (datetime.date(2026, 8, 7), "BROWN"),
        ]


# --------------------------------------------------------------------------- #
# Reuse gate
#
# The pipeline exists so that provider behaviour lives in shared, reusable
# components under waste_collection_schedule/service/ (plus the shared
# retrievers/parsers modules), and a source module stays declarative: metadata,
# PARAMS, REGIONS and a composition of those components.
#
# A source that defines its own Retriever or Parser subclass has, by
# definition, put platform behaviour in the wrong place: the next provider on
# the same platform cannot reuse it. This gate keeps that from spreading during
# the master -> 3.0.0 source migration.
#
# Adding a name here is a deliberate architectural exception, not a formality.
# Prefer extending the shared component instead.
# --------------------------------------------------------------------------- #

SOURCE_LOCAL_STEP_EXCEPTIONS: set[str] = set()


def source_local_step_classes(text: str) -> list[str]:
    """Names of Retriever/Parser subclasses defined in a source module itself."""
    import ast

    tree = ast.parse(text)
    return [
        node.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and any(
            isinstance(base, ast.Name)
            and ("Retriever" in base.id or "Parser" in base.id)
            for base in node.bases
        )
    ]


# The verbs a session exposes. ``request`` included: a source reaching for the
# generic form is doing the same thing more manually.
_HTTP_VERBS = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options", "request"}
)


def _is_http_client(receiver: str) -> bool:
    """Whether ``<receiver>.get(...)`` is an HTTP call rather than a mapping read.

    ``.get`` is overwhelmingly a dict read, so the receiver decides. Matching
    on the last segment covers ``session``, ``source.session``, ``self.session``
    and a local alias like ``cffi_requests``, without matching ``payload.get``.
    """
    name = receiver.rsplit(".", 1)[-1]
    return name in ("session", "httpx") or name.endswith(("_session", "requests"))


def source_local_retrieval_functions(text: str) -> list[str]:
    """Module-level functions in a source module that issue HTTP themselves.

    The packaging-independent counterpart to ``source_local_step_classes``.
    Retrieval written as a plain function and handed to a component
    (``YearlyRetriever(prepare=...)``, ``LookupChainRetriever(steps=...)``) is a
    Retriever in everything but its declaration, and the class-shaped check
    above cannot see it. That blind spot is how ``frankenberg_de`` and
    ``zva_sek_de`` both kept a hand-rolled decoder for the same vendor module
    through two migrations, and drifted into four readings of one reply format
    (#7139, #7100).

    Matching on *issuing a request* rather than on the keyword argument the
    function is passed to is deliberate. A keyword-name list
    (``prepare=``/``fetch=``/...) is a proxy: it needs re-deriving every time a
    component grows a callback, and a sweep of the tree found module-level
    functions reaching components under more than forty different argument
    names, most of them legitimate per-provider configuration (``clean=``,
    ``where=``, ``date_getter=``). Issuing the provider's HTTP is the property
    the reuse rule is actually about, it needs no allowlist, and it does not go
    out of date.
    """
    import ast

    tree = ast.parse(text)
    found = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and sub.func.attr in _HTTP_VERBS
                and _is_http_client(ast.unparse(sub.func.value))
            ):
                found.append(node.name)
                break
    return found


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_reuse_shared_components(stem: str) -> None:
    """Pipeline sources must compose shared components, not define their own."""
    local = source_local_step_classes(source_text(stem))
    if stem in SOURCE_LOCAL_STEP_EXCEPTIONS:
        return
    assert not local, (
        f"{stem} defines its own pipeline step(s) {local}. Provider behaviour "
        "belongs in a reusable component under waste_collection_schedule/service/ "
        "so other providers on the same platform can use it. If this really is a "
        "one-off, add it to SOURCE_LOCAL_STEP_EXCEPTIONS with a reason."
    )


# --------------------------------------------------------------------------- #
# The hand-rolled-retrieval debt register.
#
# Every module-level function in a pipeline source that issues the provider's
# HTTP itself. Each one is a Retriever written as a function: the next provider
# on the same platform cannot reach it, which is exactly what the reuse rule
# above exists to prevent.
#
# It is a backlog, not an exemption list, and it is the same shape as
# CASES_AWAITING_CASSETTE and LABELS_AWAITING_VOCABULARY.
# ``test_the_hand_rolled_retrieval_backlog_is_not_stale`` fails if a listed
# function no longer issues HTTP, or has gone, so the list cannot rot into a
# permanent excuse.
#
# It was seeded once, empirically, with 52 functions across 28 sources, and is
# now empty. It is kept empty on purpose: do NOT add to it to make a new source
# pass.
#
# How it was cleared, because the same question will come back with the next
# source: the component docstrings used to say that lookups "vary too much to
# template", so the request had to be a source-supplied callback. They vary in
# how the answer is *read*, not in how the request is *made*. So the request
# became configuration (retrievers.Request, retrievers.Lookup, retrievers.Chain,
# retrievers.Suggestions), and what stays in the source is a pure ``pick`` that
# reads the reply and raises the argument errors. A platform's whole
# conversation became a component where a platform has one:
# service/Abfallkalender.py's AbfallkalenderRetriever for frankenberg_de and
# zva_sek_de, which had drifted into four readings of one vendor reply (#7100).
# Nothing was cleared by relocating a function into service/.
# --------------------------------------------------------------------------- #

SOURCES_HAND_ROLLING_RETRIEVAL: set[str] = set()


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_do_not_hand_roll_retrieval(stem: str) -> None:
    """A source module must not issue the provider's HTTP itself.

    The companion to test_pipeline_sources_reuse_shared_components, catching the
    same violation packaged as a function instead of a class.
    """
    offenders = [
        name
        for name in source_local_retrieval_functions(source_text(stem))
        if f"{stem}::{name}" not in SOURCES_HAND_ROLLING_RETRIEVAL
    ]
    assert not offenders, (
        f"{stem} issues HTTP from module-level function(s) {offenders}. That is a "
        "Retriever written as a function: declaring it with `def` rather than "
        "`class` does not make it reusable, and the next provider on the same "
        "platform cannot reach it. Compose a shared retriever, or put the "
        "provider's request flow in a component under "
        "waste_collection_schedule/service/ and configure it from here."
    )


def test_the_hand_rolled_retrieval_backlog_is_not_stale() -> None:
    """A function that has been moved out must leave the backlog, or the list rots.

    Catches both halves: an entry whose function no longer issues HTTP (it moved
    into a component, which is the win) and an entry naming a function that is
    no longer there at all (renamed, or the source was deleted).
    """
    by_stem: dict[str, set[str]] = {}
    for entry in SOURCES_HAND_ROLLING_RETRIEVAL:
        stem, name = entry.split("::", 1)
        by_stem.setdefault(stem, set()).add(name)

    stale: list[str] = []
    for stem, names in sorted(by_stem.items()):
        try:
            current = set(source_local_retrieval_functions(source_text(stem)))
        except FileNotFoundError:
            stale.extend(f"{stem}::{name}" for name in sorted(names))
            continue
        stale.extend(f"{stem}::{name}" for name in sorted(names - current))

    assert not stale, (
        f"{sorted(stale)} no longer issue HTTP from the source module. Delete "
        "them from SOURCES_HAND_ROLLING_RETRIEVAL so the backlog reflects what "
        "is actually outstanding."
    )


# --------------------------------------------------------------------------- #
# Cassette gate
#
# Every pipeline source ships a recorded cassette under tests/fixtures/<module>/
# so CI exercises the source offline: no live provider calls, no flakes when a
# council's site is down, and a real regression signal when a refactor changes
# parsed output.
#
# Record with:  python tests/record_fixtures.py <module>
#
# The names below are a backlog, not an exemption. They are pipeline sources
# that predate this gate and still need a recording. Do not add to this list to
# make a new source pass; if a provider genuinely cannot be recorded (hard
# geo-block, per-request challenge, credentials), say so in the PR and get it
# added deliberately.
# --------------------------------------------------------------------------- #

SOURCES_AWAITING_CASSETTE: set[str] = set()

# Not a backlog: sources whose recording would leak personal data, so they can
# never ship one. Each entry needs its reason. Use it only for a login source
# whose cassette would hold the account holder's identifiers or session, which
# ``cassette_scrubbers`` cannot rewrite (it only drops interactions).
SOURCES_CASSETTE_EXCLUDED_FOR_PRIVACY: dict[str, str] = {
    "gastrikeatervinnare_se": (
        "Mina sidor login: a recording holds the customer number, address and session"
    ),
}


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_ship_a_cassette(stem: str) -> None:
    """Pipeline sources must ship an offline cassette covering their TEST_CASES."""
    from pathlib import Path

    if (
        stem in SOURCES_AWAITING_CASSETTE
        or stem in SOURCES_CASSETTE_EXCLUDED_FOR_PRIVACY
    ):
        return
    fixture_dir = Path(__file__).resolve().parent / "fixtures" / stem
    assert fixture_dir.is_dir() and any(fixture_dir.glob("*.json")), (
        f"{stem} has no cassette under tests/fixtures/{stem}/. Record one with "
        f"`python tests/record_fixtures.py {stem}` and commit the JSON so CI can "
        "replay this source offline."
    )


# --------------------------------------------------------------------------- #
# Redundant __init__ gate
#
# A pipeline source that declares PARAMS needs no __init__. BaseSource.__init__
# already applies the declared defaults, validates against PARAMS, and stores the
# result on self.params. An override that only forwards its arguments to super()
# under the same names restates that contract in a second place, where it can
# drift from PARAMS, and it is the reason the three consumers of the constructor
# signature (test_source_has_necessary_parameters, test_params_fields_match_init
# and update_docu_links) each carry a PARAMS fallback.
#
# This gate is deliberately narrow: it fires only when the override provably does
# nothing. An __init__ that coerces a value, supplies a default PARAMS does not
# declare, or does any other work is left alone, because deleting it would change
# behaviour. Both of those are better fixed at the source (declare the coercion
# on the ConfigParam, declare the default in PARAMS) and then the __init__ goes
# too, but that is a behavioural change and not this gate's business.
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# Hand-rolled standard field gate
#
# A config field is a standard *concept*: only the wire name varies per source.
# field_terms.py holds each concept once with its label and help in every
# supported language, so a source that writes text_field("city", "City") throws
# that away and ships an English-only label. It also loses whatever normalisation
# the concept declares (a UPRN is text, an address is stripped).
#
# This went unnoticed for a long time: the ADDRESS term had translations in five
# languages while 47 sources hand-wrote "Street Address" in English, and exactly
# one source had found `term=ADDRESS`. So the rule is enforced rather than
# documented: if a text_field's label matches a standard term's label, bind the
# term (or use its factory) instead.
#
# text_field remains right for a genuinely provider-specific field
# (`black_rhythm`, `predict`, an opaque token). Those have no matching term and
# so never trip this.
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# The legacy translation dicts are legacy-only
#
# A v3 source's config-field labels and help come from field_terms.py, bound
# through PARAMS, in all five supported languages at once. PARAM_TRANSLATIONS,
# PARAM_DESCRIPTIONS and HOW_TO_GET_ARGUMENTS_DESCRIPTION are the older per-source
# dicts, which a legacy source needs because it has no PARAMS to hang labels on.
#
# 312 legacy sources declare one. No pipeline source does, and none should: a
# hand-written label is English-only unless the author remembers four more
# languages, which is the failure the field_terms vocabulary exists to prevent
# (see the orphaned ADDRESS term, #7118). Preventive, so it sits at zero
# exceptions; the dicts and default_translations.py go with the last legacy
# source (doc/legacy_deprecation_plan.md).
# --------------------------------------------------------------------------- #


def source_text(stem: str) -> str:
    """The text of one source module.

    The gate predicates below take text rather than a module name so the same
    checks can run over the worked examples in the documentation, which are not
    files on the source path. See tests/test_doc_examples.py.
    """
    from pathlib import Path

    return (
        Path(__file__).resolve().parent.parent
        / "custom_components/waste_collection_schedule/waste_collection_schedule/source"
        / f"{stem}.py"
    ).read_text(encoding="utf-8")


_LEGACY_TRANSLATION_ATTRS = (
    "PARAM_TRANSLATIONS",
    "PARAM_DESCRIPTIONS",
    "HOW_TO_GET_ARGUMENTS_DESCRIPTION",
)


def declares_legacy_translations(text: str) -> list[str]:
    """Which legacy translation attributes this source declares, if any.

    ast rather than a text search, for the same reason the EXTRA_INFO gate below
    uses it: several sources name these in prose while explaining what replaced
    them.
    """
    import ast

    tree = ast.parse(text)
    found = set()
    for node in ast.walk(tree):
        name = None
        if isinstance(node, ast.Assign) and node.targets:
            target = node.targets[0]
            name = target.id if isinstance(target, ast.Name) else None
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
        elif isinstance(node, ast.FunctionDef):
            name = node.name
        if name in _LEGACY_TRANSLATION_ATTRS:
            found.add(name)
    return sorted(found)


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_do_not_use_legacy_translations(stem: str) -> None:
    """Labels come from field_terms via PARAMS, not a per-source dict."""
    found = declares_legacy_translations(source_text(stem))
    assert not found, (
        f"{stem} declares {found}, which is the legacy path for config-field "
        "labels and is read from legacy sources only. A v3 source gets its labels "
        "and help from field_terms.py in all five languages by binding the concept "
        "in PARAMS (city(), street_address(), or text_field(name, term=TERM)); use "
        "HOWTO for per-language guidance. If the concept is genuinely new, add a "
        "FieldTerm rather than a per-source dict."
    )


# --------------------------------------------------------------------------- #
# EXTRA_INFO is legacy-only
#
# A source is one structure applied to one or more regions, and REGIONS (a typed
# list[Region]) is how a v3 source declares them. EXTRA_INFO is the older
# free-form dict list: its params are not validated against PARAMS, and it is
# adapted into Regions by regions.from_extra_info() at a single boundary purely
# so the rest of the toolchain works in Region terms only.
#
# That adapter exists for the 54 legacy sources still using it. It is a bridge,
# not a second supported format, and it is deleted along with the last legacy
# source (see doc/legacy_deprecation_plan.md). No pipeline source may use it, and
# none does today, so this gate is preventive rather than a debt register.
# --------------------------------------------------------------------------- #


def declares_extra_info(text: str) -> bool:
    """True if this source actually declares EXTRA_INFO, not merely mentions it.

    Checked with ast rather than a text search, because several sources name
    EXTRA_INFO in a docstring while explaining that REGIONS replaced it.
    """
    import ast

    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "EXTRA_INFO" for t in node.targets
        ):
            return True
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "EXTRA_INFO"
        ):
            return True
        if isinstance(node, ast.FunctionDef) and node.name == "EXTRA_INFO":
            return True
    return False


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_do_not_use_extra_info(stem: str) -> None:
    """EXTRA_INFO is read from legacy sources only; a v3 source declares REGIONS."""
    assert not declares_extra_info(source_text(stem)), (
        f"{stem} declares EXTRA_INFO, which is the legacy form and is read from "
        "legacy sources only. Declare REGIONS instead: a list of "
        "regions.region(title, url=..., **params) entries, whose params are "
        "validated against PARAMS rather than being free-form. EXTRA_INFO support "
        "is retired with the last legacy source (doc/legacy_deprecation_plan.md)."
    )


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_regions_do_not_repeat_the_source_listing(stem: str) -> None:
    """REGIONS adds entries; it must not relist the source itself.

    The generated README emits the source entry plus one entry per region, so a
    parameterless region titled like the source shows up as a duplicate row. A
    region that carries parameters (even under the source's title) pre-fills the
    form and is a real entry.
    """
    cls = dict(_NEW_STYLE_SOURCES)[stem]
    regions = cls.REGIONS() if callable(cls.REGIONS) else cls.REGIONS

    def norm(title: str) -> str:
        return " ".join(title.casefold().split())

    repeated = [
        reg.title
        for reg in regions
        if not reg.params and norm(reg.title) == norm(cls.TITLE)
    ]
    assert not repeated, (
        f"{stem} lists {repeated} twice in the README: a region without params "
        "repeats the source's TITLE. REGIONS is for additional entries only. If "
        "this source subclasses a source that declares REGIONS, set "
        "`REGIONS = ()` rather than redeclaring the source itself."
    )


def named_waste_type_imports(text: str) -> list[str]:
    """Names this source imports individually from waste_types."""
    import ast

    tree = ast.parse(text)
    return [
        alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        and (node.module or "").endswith("waste_types")
        for alias in node.names
    ]


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_import_waste_types_as_a_module(stem: str) -> None:
    """Import the waste_types module, not the individual type names.

    A source uses three to six types, and importing them by name costs a line
    each once ruff wraps the statement: 1,284 lines across the sources, against
    250 for the namespace form, which is one line however many types are used.
    """
    named = named_waste_type_imports(source_text(stem))
    assert not named, (
        f"{stem} imports {named} from waste_types by name. Use "
        "`from waste_collection_schedule import waste_types as wt` and write "
        "`wt.GENERAL_WASTE`, so the import stays one line however many types "
        "the source uses."
    )


def hand_rolled_standard_fields(text: str) -> list[str]:
    """Labels in this source that duplicate a standard FieldTerm's label."""
    import ast
    import re

    from waste_collection_schedule import field_terms

    def norm(text: str | None) -> str:
        return re.sub(r"[^a-z0-9]+", "", (text or "").lower())

    terms = {
        norm(term.labels["en"]): name
        for name, term in vars(field_terms).items()
        if isinstance(term, field_terms.FieldTerm)
    }
    tree = ast.parse(text)
    offenders = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "text_field"
        ):
            continue
        if any(kw.arg == "term" for kw in node.keywords):
            continue  # already bound to the concept
        label: str | None = None
        positional = [a for a in node.args if isinstance(a, ast.Constant)]
        if len(positional) > 1 and isinstance(positional[1].value, str):
            label = positional[1].value
        for kw in node.keywords:
            if (
                kw.arg == "label"
                and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)
            ):
                label = kw.value.value
        if not label:
            continue
        hit = terms.get(norm(label))
        if hit:
            offenders.append(f"{label!r} duplicates field_terms.{hit}")
    return offenders


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_bind_standard_field_terms(stem: str) -> None:
    """A text_field must not re-label a concept field_terms already defines."""
    offenders = hand_rolled_standard_fields(source_text(stem))
    assert not offenders, (
        f"{stem} hand-writes a standard field: {'; '.join(offenders)}. Bind the "
        "concept instead, with its factory (city(), street(), house_number(), "
        "street_address(), ...) or text_field(name, term=TERM), so the label and "
        "help come from field_terms in every supported language and the concept's "
        "normalisation applies. Keep text_field with a plain label only for a "
        "genuinely provider-specific field."
    )


def _redundant_init_reason(text: str, cls: type) -> str | None:
    """Return a reason if this source's __init__ is a pure passthrough.

    None means the override earns its place (or there is no override).
    """
    import ast

    from waste_collection_schedule.base_source import BaseSource

    # getattr rather than cls.__init__, which mypy rejects as unsound on a type.
    if getattr(cls, "__init__", None) is BaseSource.__init__:
        return None  # already inherits: nothing to answer for

    tree = ast.parse(text)
    node = next(
        (
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.ClassDef) and n.name == "Source"
        ),
        None,
    )
    if node is None:
        return None
    init = next(
        (
            b
            for b in node.body
            if isinstance(b, ast.FunctionDef) and b.name == "__init__"
        ),
        None,
    )
    if init is None:
        return None

    args = init.args
    if args.posonlyargs or args.vararg or args.kwonlyargs:
        return None  # an unusual signature is doing something on purpose

    body = [
        statement
        for statement in init.body
        if not (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        )
    ]
    if len(body) != 1:
        return None  # real work beyond the super() call
    statement = body[0]
    if not (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Call)
        and isinstance(statement.value.func, ast.Attribute)
        and statement.value.func.attr == "__init__"
        and isinstance(statement.value.func.value, ast.Call)
    ):
        return None
    call = statement.value
    if call.args:
        return None  # positional forwarding is not the shape this gate matches

    named = [a.arg for a in args.args if a.arg != "self"]
    passed = {
        kw.arg: ast.unparse(kw.value) for kw in call.keywords if kw.arg is not None
    }
    starred = [kw for kw in call.keywords if kw.arg is None]

    if args.kwarg and starred and not named:
        if ast.unparse(starred[0].value) == args.kwarg:
            return "it forwards **kwargs to super() unchanged"
        return None
    if starred or set(passed) != set(named) or not all(passed[k] == k for k in named):
        return None  # renames or coerces something on the way through

    fields: set[str] = set()
    declared_defaults: dict[str, object] = {}
    for param in getattr(cls, "PARAMS", ()) or ():
        fields.update(param.fields.keys())
        declared_defaults.update(param.defaults)
    if set(named) != fields:
        return None  # signature and PARAMS disagree; not a safe deletion

    # A signature default is redundant when PARAMS declares the same value, or
    # when it is None on a field of a non-required param, since apply_defaults
    # fills every optional field with None. Any other default is load-bearing:
    # `street: str = ""` is not the None that apply_defaults would supply.
    optional_fields: set[str] = set()
    for param in getattr(cls, "PARAMS", ()) or ():
        if not getattr(param, "required", True):
            optional_fields.update(param.fields)
    signature_defaults = dict(
        zip(named[len(named) - len(args.defaults) :], args.defaults, strict=True)
    )
    for field_name, default_node in signature_defaults.items():
        rendered = ast.unparse(default_node)
        if field_name in declared_defaults:
            if repr(declared_defaults[field_name]) != rendered:
                return None
        elif not (rendered == "None" and field_name in optional_fields):
            return None

    return "it forwards every argument to super() under the same name"


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem,cls", _NEW_STYLE_SOURCES, ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_dont_redeclare_init(stem: str, cls: type) -> None:
    """A pipeline source must not restate what BaseSource.__init__ already does."""
    reason = _redundant_init_reason(source_text(stem), cls)
    assert reason is None, (
        f"{stem} declares an __init__ that can be deleted outright, because "
        f"{reason}. BaseSource.__init__ already applies the PARAMS defaults, "
        "validates, and stores the values on self.params, so delete the override "
        "and let it be inherited. Keep an __init__ only when it does real work; "
        "put argument coercion on the ConfigParam and declare defaults in PARAMS "
        "rather than in the signature."
    )


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem,cls", _NEW_STYLE_SOURCES, ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_keep_their_declared_defaults(stem: str, cls: type) -> None:
    """What PARAMS declares as a default is what the source is given.

    A default that ``apply_defaults`` then overwrites is worse than no default:
    the declaration reads as deliberate and the source is handed something else.
    That is exactly what happened to ``default=""`` on an optional field, and
    because these values are interpolated into outgoing requests it changed what
    15 sources sent to their provider without changing anything a test looked at
    (#7138).

    Asserted over the real PARAMS of every pipeline source rather than over a
    hand-written example, so it holds for any param factory and any default
    type, and has no allowlist to add a source to.
    """
    from waste_collection_schedule.config_params import apply_defaults

    params = getattr(cls, "PARAMS", ()) or ()
    declared: dict[str, object] = {}
    for param in params:
        declared.update(param.defaults)
    if not declared:
        return

    prepared = apply_defaults(params, {})
    for field_name, default in declared.items():
        got = prepared.get(field_name)
        assert got == default and type(got) is type(default), (
            f"{stem}: PARAMS declares {field_name}={default!r} but "
            f"apply_defaults produces {got!r}. A declared default must reach the "
            "source unchanged, whatever its value: fix apply_defaults rather "
            "than the declaration."
        )


# --------------------------------------------------------------------------- #
# Step-override ratchet
#
# Overriding retrieve/parse/preprocess/transform on a source puts provider
# behaviour where the next provider on the same platform cannot reach it. A
# large number of sources converted before this rule existed still do it, so
# this is a ratchet rather than a ban: the set below is frozen, and a source
# outside it may not introduce an override.
#
# The list only ever shrinks. Moving behaviour into a shared component under
# waste_collection_schedule/service/ and deleting the entry is always the right
# direction. Never add to it to make a conversion pass: if a provider seems to
# need a bespoke step, the component is missing a capability.
# --------------------------------------------------------------------------- #

_STEP_METHODS = ("retrieve", "parse", "preprocess", "transform")

SOURCES_WITH_LEGACY_STEP_OVERRIDES: set[str] = set()


def _overridden_steps(stem: str) -> list[str]:
    """Step methods defined directly on a source's BaseSource subclass."""
    import ast
    from pathlib import Path

    path = (
        Path(__file__).resolve().parent.parent
        / "custom_components/waste_collection_schedule/waste_collection_schedule/source"
        / f"{stem}.py"
    )
    found: list[str] = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.ClassDef):
            continue
        if not any(
            isinstance(base, ast.Name) and base.id == "BaseSource"
            for base in node.bases
        ):
            continue
        found += [
            member.name
            for member in node.body
            if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
            and member.name in _STEP_METHODS
        ]
    return found


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_no_new_source_local_step_overrides(stem: str) -> None:
    """Sources outside the frozen baseline must not override pipeline steps."""
    if stem in SOURCES_WITH_LEGACY_STEP_OVERRIDES:
        return
    overridden = _overridden_steps(stem)
    assert not overridden, (
        f"{stem} overrides {overridden} on its Source class. Provider behaviour "
        "belongs in a reusable component under waste_collection_schedule/service/ "
        "so every provider on that platform gets it. Extend the component instead "
        "of adding a bespoke step here."
    )


# --------------------------------------------------------------------------- #
# Registry-as-data gate
#
# A platform covering dozens of providers keeps that registry as data, in
# doc/regions/<source>.yaml, read by regions.from_yaml(). Kept as a Python
# literal it means a code change to add a provider, and every source that had one
# also hand-rolled its own comprehension turning dicts into Regions: the same five
# lines, five times, five spellings.
#
# Only a build-time registry can move. from_yaml() reads doc/, which a HACS
# install does not ship, so it yields [] at runtime; that is safe for REGIONS
# (which drives the generated listings the config flow then reads from JSON) and
# unsafe for anything the source needs while fetching. The two allowlisted
# sources are exactly that case, and splitting them is tracked separately.
# --------------------------------------------------------------------------- #

REGISTRY_READ_AT_RUNTIME = {
    # _PROVIDERS carries `path` and `regex` per municipality and is resolved
    # through _BY_MUNICIPALITY while fetching, so it cannot live under doc/.
    "insert_it_de",
    # _PROVIDERS is resolved by hpid at fetch time, and carries a `disabled` flag.
    "cmcitymedia_de",
}


def hand_rolled_registry(text: str) -> str | None:
    """A module-level list/tuple of mappings big enough to be a provider registry."""
    import ast

    tree = ast.parse(text)
    # ast.walk, not tree.body: a registry declared on the class rather than at
    # module level is the same problem and must not slip past.
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(
            node.targets[0], ast.Name
        ):
            continue
        value = node.value
        if not isinstance(value, (ast.List, ast.Tuple)):
            continue
        mappings = [e for e in value.elts if isinstance(e, ast.Dict)]
        # A registry is many mappings that all carry a title or a url: a handful
        # of inline region() calls, or a list of plain strings, is not one.
        if len(mappings) < 8:
            continue
        if not all(
            any(
                isinstance(k, ast.Constant) and k.value in ("title", "url")
                for k in m.keys
            )
            for m in mappings
        ):
            continue
        return f"{node.targets[0].id} ({len(mappings)} entries)"
    return None


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem", [s[0] for s in _NEW_STYLE_SOURCES], ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_pipeline_sources_keep_registries_as_data(stem: str) -> None:
    """A provider registry belongs in doc/regions/<source>.yaml, not in the module."""
    if stem in REGISTRY_READ_AT_RUNTIME:
        return
    found = hand_rolled_registry(source_text(stem))
    assert found is None, (
        f"{stem} declares a provider registry in Python: {found}. Move it to "
        f"doc/regions/{stem}.yaml and declare "
        '`REGIONS = regions.from_yaml("<name>", <param>="<key>")`, so adding a '
        "provider is a change to one data file and the dict-to-Region conversion "
        "is not written again. If the source reads the registry while fetching, it "
        "cannot move: say so in REGISTRY_READ_AT_RUNTIME with the reason."
    )


class TestRegionsFromYaml:
    """regions.from_yaml(): the shared loader for a provider registry as data."""

    @staticmethod
    def _registry(tmp_path, monkeypatch, name, body):
        """Point the loader at a temporary registry file."""
        from waste_collection_schedule import regions as regions_mod

        path = tmp_path / f"{name}.yaml"
        path.write_text(body, encoding="utf-8")
        monkeypatch.setattr(
            regions_mod, "_registry_path", lambda n: tmp_path / f"{n}.yaml"
        )
        return regions_mod

    def test_maps_keys_to_params(self, tmp_path, monkeypatch):
        mod = self._registry(
            tmp_path,
            monkeypatch,
            "plat",
            "- title: Council A\n  url: https://a.example\n  service_id: aaa\n",
        )
        got = mod.from_yaml("plat", key="service_id")()
        assert len(got) == 1
        assert got[0].title == "Council A"
        assert got[0].url == "https://a.example"
        assert got[0].params == {"key": "aaa"}

    def test_missing_file_yields_nothing(self, tmp_path, monkeypatch):
        """A HACS install ships no doc/ tree, so this must not raise."""
        mod = self._registry(tmp_path, monkeypatch, "plat", "- title: A\n  url: u\n")
        assert mod.from_yaml("absent")() == []

    def test_expand_fans_one_entry_into_many(self, tmp_path, monkeypatch):
        mod = self._registry(
            tmp_path,
            monkeypatch,
            "plat",
            "- service_id: s1\n  url: https://x.example\n  cities:\n"
            "    - Alpha\n    - Beta\n",
        )
        got = mod.from_yaml("plat", expand="cities", service_id="service_id")()
        assert [r.title for r in got] == ["Alpha", "Beta"]
        # every fanned-out Region keeps the entry's shared values
        assert {r.url for r in got} == {"https://x.example"}
        assert all(r.params == {"service_id": "s1"} for r in got)

    def test_title_suffix_labels_a_group_once(self, tmp_path, monkeypatch):
        """The app name is written once in the data, not per municipality."""
        mod = self._registry(
            tmp_path,
            monkeypatch,
            "plat",
            "- service_id: s1\n  url: u\n  comment: MyMuell App\n  cities:\n"
            "    - Alpha\n    - Beta\n",
        )
        got = mod.from_yaml(
            "plat", expand="cities", title_suffix="comment", service_id="service_id"
        )()
        assert [r.title for r in got] == ["Alpha (MyMuell App)", "Beta (MyMuell App)"]

    def test_title_suffix_omitted_when_absent(self, tmp_path, monkeypatch):
        mod = self._registry(
            tmp_path,
            monkeypatch,
            "plat",
            "- service_id: s1\n  url: u\n  cities:\n    - Alpha\n",
        )
        got = mod.from_yaml("plat", expand="cities", title_suffix="comment")()
        assert [r.title for r in got] == ["Alpha"]

    def test_country_is_read_only_when_named(self, tmp_path, monkeypatch):
        mod = self._registry(
            tmp_path,
            monkeypatch,
            "plat",
            "- title: A\n  url: u\n  country: at\n",
        )
        assert mod.from_yaml("plat")()[0].country is None
        assert mod.from_yaml("plat", country="country")()[0].country == "at"

    def test_absent_param_key_is_skipped_not_none(self, tmp_path, monkeypatch):
        """A missing optional key must not become a None param."""
        mod = self._registry(tmp_path, monkeypatch, "plat", "- title: A\n  url: u\n")
        assert mod.from_yaml("plat", key="service_id")()[0].params == {}


# --------------------------------------------------------------------------- #
# Per-case cassette gate
#
# test_pipeline_sources_ship_a_cassette checks per *source*: the directory exists
# and holds at least one recording. So a source with eleven TEST_CASES and one
# cassette passes, and ten declared inputs go unexercised. abfall_io_graphql had
# seven of eleven unrecorded, ics five of nine, app_abfallplus_de four of ten.
#
# The two halves of a test live apart (inputs in the source module, recordings
# under tests/fixtures/) and only one of them was checked, so the divergence was
# invisible. Co-locating them was considered and rejected: tests/fixtures is
# 220 MB against a 31 MB shipped custom_components/, and hacs.json has no exclude
# mechanism, so every HACS user would download an eightfold larger integration.
# Enforcing the correspondence is the cheaper half of that idea and the stronger
# one, since adjacency only makes a gap visible to whoever looks.
#
# The names below are a backlog, recorded as it stood when the gate went in, not
# an exemption. Record one with:
#
#     python tests/record_fixtures.py <module>
#
# and delete its line. Do not add to this list to make a new case pass. A source
# with no recording at all belongs in SOURCES_AWAITING_CASSETTE instead.
# --------------------------------------------------------------------------- #

CASES_AWAITING_CASSETTE = {
    "a_region_ch::tuebach",
    "a_region_ch::wolfhalden",
    "abfallnavi_de::nds_norderstedt_friedrichsgaber_weg_house_number_range_as_street",
    "abfallnavi_de::solingen_katternberger_stra_e_95_street_split_by_district",
    "api_hubert_schmid_de::albatsried_seeg",
    "api_hubert_schmid_de::nesselwang_attlesee",
    "app_abfallplus_de::de_k4systems_abfallappnf_ahrenvi_l_alle_stra_en",
    "app_abfallplus_de::de_k4systems_abfallappwug_bergen_hauptstr_1",
    "c_trace_de::roth",
    "cheshire_west_and_chester_gov_uk::knutsford_no_results",
    # edpevent_se (2026-09-25): Boden, Kiruna and Lidköping answer 502 from
    # outside Sweden, NVOA's firewall rejects the request, and the Roslagsvatten
    # host answers 404 on every path; none could be recorded.
    "edpevent_se::boden_bodens_kommun",
    "edpevent_se::boden_gymnasiet",
    "edpevent_se::https_edpmypage_roslagsvatten_se_futurewebos_simplewastepickup_andromedav_gen_1_kersberga",
    "edpevent_se::kiruna_tekniska_verken",
    "edpevent_se::lidk_ping_stadshuset",
    "edpevent_se::nvoa_nacka_fogdev_gen",
    "ics::abfall_zollernalbkreis_ebingen",
    "ics::esslingen_bahnhof",
    "ics::m_nchen_bahnstr_11",
    "ics::test_file",
    "ics::utf_8_sig_utf_8_with_bom",
    "jumomind_de::mymuell_senden_birkenweg",
    "oberndorf_schwanenstadt_at::bergstra_e_5",
}


def _unrecorded_cases(stem: str, cls: type) -> list[str]:
    """TEST_CASES of a source that has recordings, but not for these cases."""
    import re
    from pathlib import Path

    fixture_dir = Path(__file__).resolve().parent / "fixtures" / stem
    if not fixture_dir.is_dir():
        return []  # no recordings at all: SOURCES_AWAITING_CASSETTE's business
    recorded = {
        path.stem
        for path in fixture_dir.glob("*.json")
        if not path.name.startswith("_")
    }
    if not recorded:
        return []
    cases = {
        re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")
        for key in (getattr(cls, "TEST_CASES", {}) or {})
    }
    return sorted(cases - recorded)


@pytest.mark.skipif(
    len(_NEW_STYLE_SOURCES) == 0,
    reason="No new-style sources discoverable (likely missing dependencies)",
)
@pytest.mark.parametrize(
    "stem,cls", _NEW_STYLE_SOURCES, ids=[s[0] for s in _NEW_STYLE_SOURCES]
)
def test_every_test_case_ships_a_cassette(stem: str, cls: type) -> None:
    """Every declared TEST_CASE must be exercised offline, not just one per source."""
    missing = [
        case
        for case in _unrecorded_cases(stem, cls)
        if f"{stem}::{case}" not in CASES_AWAITING_CASSETTE
    ]
    assert not missing, (
        f"{stem} declares test case(s) {missing} with no cassette, while other "
        f"cases of the same source are recorded. Record them with "
        f"`python tests/record_fixtures.py {stem}` and commit the JSON, so the "
        "input is actually exercised rather than only declared."
    )


def test_the_cassette_backlog_is_not_stale() -> None:
    """A case that has since been recorded must leave the backlog, or the list rots.

    SOURCES_AWAITING_CASSETTE went stale in a way that took real digging to see: 14
    of its 18 entries had an empty fixture directory, which reads as a recorded
    source at a glance. This keeps the per-case list honest instead.
    """
    from pathlib import Path

    fixtures = Path(__file__).resolve().parent / "fixtures"
    stale = []
    for entry in sorted(CASES_AWAITING_CASSETTE):
        stem, case = entry.split("::", 1)
        if (fixtures / stem / f"{case}.json").is_file():
            stale.append(entry)
    assert not stale, (
        f"{stale} now have cassettes. Delete them from CASES_AWAITING_CASSETTE so "
        "the backlog reflects what is actually outstanding."
    )


def test_no_cassettes_without_a_source() -> None:
    """A recorded cassette must belong to a source that still exists.

    Keyed off directories that actually hold a recording, not any directory: an
    empty fixture directory is untracked local debris (git cannot store one), so
    matching on those would fail locally and pass in CI.
    """
    import importlib
    from pathlib import Path

    fixtures = Path(__file__).resolve().parent / "fixtures"
    orphans = []
    for directory in sorted(p for p in fixtures.iterdir() if p.is_dir()):
        if not any(directory.glob("*.json")):
            continue
        try:
            importlib.import_module(
                f"waste_collection_schedule.source.{directory.name}"
            )
        except ModuleNotFoundError:
            orphans.append(directory.name)
        except Exception:
            pass  # imports for another reason; other tests cover that
    assert not orphans, (
        f"{orphans} have recorded cassettes but no source module. Delete the "
        "fixture directory along with the source, or the recordings outlive what "
        "they were recording."
    )


def test_the_source_cassette_backlog_is_not_stale() -> None:
    """A source that has since been recorded must leave SOURCES_AWAITING_CASSETTE.

    The per-source list had gone stale in a way that is easy to misread: 14 of its
    18 entries had an *empty* fixture directory, which looks like a recorded source
    until you list it. Checking for an actual recording rather than a directory is
    the difference.
    """
    from pathlib import Path

    fixtures = Path(__file__).resolve().parent / "fixtures"
    recorded = sorted(
        stem
        for stem in SOURCES_AWAITING_CASSETTE
        if any((fixtures / stem).glob("*.json"))
    )
    assert not recorded, (
        f"{recorded} now ship a cassette. Delete them from "
        "SOURCES_AWAITING_CASSETTE so the backlog reflects real debt."
    )


def test_privacy_excluded_sources_ship_no_cassette() -> None:
    """A source excluded for privacy must not commit a recording after all."""
    from pathlib import Path

    fixtures = Path(__file__).resolve().parent / "fixtures"
    recorded = sorted(
        stem
        for stem in SOURCES_CASSETTE_EXCLUDED_FOR_PRIVACY
        if any((fixtures / stem).glob("*.json"))
    )
    assert not recorded, (
        f"{recorded} ship a cassette. Either it is scrubbed and the entry can leave "
        "SOURCES_CASSETTE_EXCLUDED_FOR_PRIVACY, or the recording must go."
    )


def test_antrim_checker_keeps_dated_recycling_on_its_separate_weekday():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.antrimandnewtownabbey_gov_uk import Source

    with cassette.replaying(
        fixture_path("antrimandnewtownabbey_gov_uk", "Recycling on a separate weekday")
    ):
        rows = Source(id=58105).fetch()
    pairs = {(row.date, row.type) for row in rows}
    assert len(rows) == 27
    assert (datetime.date(2026, 10, 27), "Recycling") in pairs
    assert (datetime.date(2026, 10, 29), "General Waste") in pairs
    assert (datetime.date(2026, 10, 29), "Organic Waste") in pairs
    assert (datetime.date(2026, 10, 27), "General Waste") not in pairs


@pytest.mark.parametrize(
    "today,weekday,expected",
    [
        ("2026-11-26", "THURSDAY", "2026-11-27"),
        ("2026-11-27", "THURSDAY", "2026-11-27"),
        ("2026-11-27", "FRIDAY", "2026-11-28"),
        ("2026-12-25", "FRIDAY", "2026-12-26"),
        ("2027-01-01", "FRIDAY", "2027-01-02"),
        ("2026-07-03", "FRIDAY", "2026-07-03"),
        ("2026-05-25", "MONDAY", "2026-05-25"),
    ],
)
def test_lacity_pipeline_keeps_holiday_delay_and_delayed_collection_today(
    today, weekday, expected
):
    from waste_collection_schedule.source.lacity_gov import Source

    response = MagicMock()
    response.json.return_value = {
        "status": "exactMatch",
        "layers": {"merge": {"day": weekday}},
    }
    with freeze_time(today):
        source = Source(street_address="11050 Pendleton Street")
        source.session.get = MagicMock(return_value=response)
        entries = source.fetch()
    assert len(entries) == (9 if today == "2026-11-27" and weekday == "THURSDAY" else 6)
    assert sum(e.date.isoformat() == expected for e in entries) == 3
    assert all(e.date.isoformat() >= today for e in entries)


def test_lacity_pipeline_rejects_unrecognized_weekday():
    from waste_collection_schedule.source.lacity_gov import Source

    response = MagicMock()
    response.json.return_value = {
        "status": "exactMatch",
        "layers": {"merge": {"day": "MAYBE"}},
    }
    source = Source(street_address="11050 Pendleton Street")
    source.session.get = MagicMock(return_value=response)
    with pytest.raises(ValueError, match="Unknown Los Angeles collection day"):
        source.fetch()


class TestGlobalCalendarMigrations:
    def test_iren_published_iso_dates_are_not_dropped(self):
        """The live Roccavione feed publishes three dates separated by semicolons."""
        from freezegun import freeze_time
        from waste_collection_schedule.service.IrenAmbienteCalendar import (
            CalendarParser,
        )
        from waste_collection_schedule.source.irenambiente_it import Source

        response = MagicMock()
        response.json.return_value = [
            {
                "Materiale": "Alluminio",
                "ICalRRule": "RDATE:2026-10-30;2026-11-27;2026-12-11",
                "IdFrequenza": "",
                "FlagFreq": "",
                "FestivitaCalendario": [],
                "NonVisibile": False,
            }
        ]
        source = Source(city="Roccavione", street="FRAZIONE BRIGNOLA", house_number=1)
        with freeze_time("2026-10-13"):
            records = CalendarParser()(response, source)
        assert [record["date"] for record in records] == [
            datetime.date(2026, 10, 30),
            datetime.date(2026, 11, 27),
            datetime.date(2026, 12, 11),
        ]

    def test_waikato_missing_published_date_is_an_error(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound
        from waste_collection_schedule.service.WaikatoCollectionCalendar import (
            CalendarParser,
        )
        from waste_collection_schedule.source.waikato_district_council_govt_nz import (
            Source,
        )

        response = MagicMock()
        response.json.return_value = [
            {
                "address": "11 Gordon Paul Place TUAKAU",
                "collections": [
                    {"collectionDay": "Tuesday", "collectionArea": "WstStdTua"}
                ],
            }
        ]
        source = Source(address="11 Gordon Paul Place TUAKAU")
        with pytest.raises(SourceArgumentNotFound):
            CalendarParser()(response, source)


class TestSharedGlobalCalendarComponents:
    """Keep provider boundaries while delegating transport and date projection."""

    @pytest.mark.parametrize(
        "page,message",
        [
            ("<html></html>", "address results table"),
            (
                '<table><tr></tr><tr><td>Garden Cottage<a href="invalid">Home</a></td></tr></table>',
                "property identifier",
            ),
        ],
    )
    def test_environmentfirst_rejects_missing_address_form_data(self, page, message):
        from waste_collection_schedule.service.EnvironmentFirstCalendar import (
            _CalendarClient,
        )

        client = _CalendarClient(post_code="BN73LG", name="Garden Cottage")
        client._session = MagicMock()
        client._session.post.return_value.text = page
        with pytest.raises(ValueError, match=message):
            client.retrieve()
        client._session.get.assert_not_called()

    def test_environmentfirst_skips_the_food_waste_note(self):
        from waste_collection_schedule.service.EnvironmentFirstCalendar import (
            _CalendarClient,
        )

        page = """
            <p>29, SUN STREET, LEWES</p>
            <p>Your next rubbish collection day is: Thursday 14th January 2027</p>
            <p>Your next recycling collection day is: Tuesday 5th January 2027</p>
            <p>If you have a food waste collection, this is collected weekly on the
            same day as the refuse and recycling in your area.</p>
            <p>Please download your calendar for future collection dates</p>
        """
        assert _CalendarClient(uprn="100060063421").parse(page) == [
            {"date": datetime.date(2027, 1, 14), "type": "RUBBISH"},
            {"date": datetime.date(2027, 1, 5), "type": "RECYCLING"},
        ]

    def test_wigan_shared_parser_reads_compact_ordinal_dates(self):
        from waste_collection_schedule.source.wigan_gov_uk import Source

        response = SimpleNamespace(
            text="""
            <div class="BinsRecycling"><h2>BLACK BIN</h2>
                <div class="dateWrapper-next">Tuesday13thOct2026</div>
            </div>
        """
        )
        rows = Source.parse(response)
        assert len(rows) == 1
        assert Source.transform(rows[0]).date == datetime.date(2026, 10, 13)

    @pytest.mark.parametrize("page", ["<html></html>", '<input name="__VIEWSTATE">'])
    def test_wigan_missing_postback_state_prevents_submission(self, page):
        from waste_collection_schedule.service.WiganNeighbourhoodCalendar import (
            _CalendarClient,
        )

        client = _CalendarClient(postcode="WN5 9BH", uprn="100011821616")
        client._session = MagicMock()
        client._session.get.return_value.text = page
        with pytest.raises(ValueError, match="form field"):
            client.retrieve()
        client._session.post.assert_not_called()

    def test_palm_coast_multiple_weekdays_include_today(self):
        from waste_collection_schedule.source.palmcoast_fl_gov import Source

        with freeze_time("2026-10-13"):
            rows = list(
                Source.preprocess(
                    [{"solidWasteDays": "Tuesday/Friday", "recycleDays": "Friday"}]
                )
            )
        assert len(rows) == 78
        assert (datetime.date(2026, 10, 13), "Garbage") in rows
        assert (datetime.date(2026, 10, 16), "Garbage") in rows
        assert (datetime.date(2026, 10, 16), "Recycling") in rows

    def test_waikato_uses_the_published_anchor_and_deduplicates_dates(self):
        from waste_collection_schedule.source.waikato_district_council_govt_nz import (
            Source,
        )

        collection = {
            "collectionDay": "Tuesday",
            "collectionArea": "WstStdTua",
            "nextDate": "2026-10-23",
        }
        response = MagicMock()
        response.json.return_value = [
            {
                "address": "11 Gordon Paul Place TUAKAU",
                "collections": [collection, dict(collection)],
            }
        ]
        source = Source(address="11 Gordon Paul Place TUAKAU")
        with freeze_time("2026-10-13"):
            rows = list(source.preprocess(source.parse(response, source), source))
        assert len(rows) == 26
        assert rows[0] == (datetime.date(2026, 10, 23), "Rubbish and Recycling")
        assert (datetime.date(2026, 10, 20), "Rubbish and Recycling") not in rows

    def test_armadale_recycling_flips_when_the_next_collection_is_next_week(self):
        from waste_collection_schedule.source.armadale_wa_gov_au import Source

        response = MagicMock()
        response.json.return_value = [
            {"bin_day": "Monday", "recycle_area": "This week"}
        ]
        source = Source(address="Test address")
        with freeze_time("2026-10-18"):
            rows = list(source.preprocess(source.parse(response, source), source))
        assert (datetime.date(2026, 10, 19), "rubbish") in rows
        assert (datetime.date(2026, 10, 19), "recycling") not in rows
        assert (datetime.date(2026, 10, 26), "recycling") in rows
        assert len(rows) == 78

    def test_armadale_good_friday_is_shifted_for_both_rounds(self):
        from waste_collection_schedule.source.armadale_wa_gov_au import Source

        response = MagicMock()
        response.json.return_value = [
            {"bin_day": "Friday", "recycle_area": "This week"}
        ]
        source = Source(address="Test address")
        with freeze_time("2027-03-26"):
            rows = list(source.preprocess(source.parse(response, source), source))
        assert (datetime.date(2027, 3, 27), "rubbish") in rows
        assert (datetime.date(2027, 3, 27), "recycling") in rows
        assert (datetime.date(2027, 3, 26), "rubbish") not in rows


class TestSharedCalendarRefactoring:
    """Provider adapters keep their boundaries when using shared pipeline steps."""

    def test_rir_ignores_fraction_labels_that_only_contain_separators(self):
        from waste_collection_schedule.source.rir_no import Source

        response = SimpleNamespace(
            status_code=200,
            text="""
                <div class="collectionCalendar__date-wrapper">
                    <span class="collectionCalendar__date-text">14.10.26</span>
                    <span class="collectionCalendar__fraction-text">, </span>
                    <span class="collectionCalendar__fraction-text">, Restavfall</span>
                </div>
            """,
        )
        rows = Source.parse(response)
        entries = [collection for row in rows if (collection := Source.transform(row))]
        assert len(entries) == 1
        assert entries[0].date == datetime.date(2026, 10, 14)

    def test_form_state_handles_uppercase_hidden_inputs_and_empty_values(self):
        from waste_collection_schedule.retrievers import form_inputs

        page = """
            <input type="HIDDEN" name="__VIEWSTATE" value="current-state">
            <input type="hidden" name="__EVENTARGUMENT" value="">
            <input name="postcode" value="BT9 6DG">
            <input type="hidden" value="unnamed">
        """
        assert form_inputs(page, hidden_only=True) == {
            "__VIEWSTATE": "current-state",
            "__EVENTARGUMENT": "",
        }
        assert form_inputs(page, required=("__EVENTARGUMENT",))["postcode"] == "BT9 6DG"

    @pytest.mark.parametrize(
        "page,message",
        [
            ("<html></html>", "Could not find form field"),
            ('<input name="__VIEWSTATE">', "Could not find value for form field"),
        ],
    )
    def test_missing_form_state_fails_before_a_postback(self, page, message):
        from waste_collection_schedule.retrievers import form_inputs

        with pytest.raises(ValueError, match=message):
            form_inputs(page, required=("__VIEWSTATE",))

    def test_sivom_odd_weeks_keep_both_iso_week_53_and_week_1(self):
        from waste_collection_schedule.service.SivomCalendar import _parse_schedule
        from waste_collection_schedule.source.sivom_com import Source

        schedules = _parse_schedule(
            "lundi des semaines impaires",
            datetime.date(2020, 12, 28),
            "Bac vert (Résiduels)",
            days_ahead=14,
        )
        assert list(Source.preprocess(schedules)) == [
            (datetime.date(2020, 12, 28), "Bac vert (Résiduels)"),
            (datetime.date(2021, 1, 4), "Bac vert (Résiduels)"),
        ]

    def test_sivom_garden_season_includes_march_15_and_excludes_december_15(self):
        from waste_collection_schedule.preprocessors import Schedule
        from waste_collection_schedule.source.sivom_com import Source

        garden = "Bac marron (Végétaux)"
        dates = [
            datetime.date(2024, 3, 14),
            datetime.date(2024, 3, 15),
            datetime.date(2024, 12, 14),
            datetime.date(2024, 12, 15),
        ]
        schedules = [Schedule(garden, day) for day in dates]
        schedules.append(Schedule("Bac vert (Résiduels)", dates[0]))
        assert list(Source.preprocess(schedules)) == [
            (dates[1], garden),
            (dates[2], garden),
            (dates[0], "Bac vert (Résiduels)"),
        ]

    def test_aksd_odd_weeks_do_not_drift_at_the_new_year(self):
        from waste_collection_schedule.source.aksd_hu import Source

        response = SimpleNamespace(
            text="const wasteCalendarStreets = "
            + json.dumps(
                [
                    {
                        "label": "Test street",
                        "options": {
                            "black": ["Minden páratlan héten csütörtök"],
                            "brown": ["Csütörtök"],
                        },
                    },
                ]
            )
            + ";\n"
        )
        source = Source(street="Test street")
        with freeze_time("2020-12-31"):
            rows = list(source.preprocess(source.parse(response, source), source))
        assert (datetime.date(2020, 12, 31), "General waste") in rows
        assert (datetime.date(2021, 1, 7), "General waste") in rows
        assert (datetime.date(2021, 1, 14), "General waste") not in rows
        assert (datetime.date(2020, 12, 31), "Garden waste (bin)") in rows
        assert (datetime.date(2021, 1, 7), "Garden waste (bin)") not in rows
        assert (datetime.date(2021, 3, 4), "Garden waste (bin)") in rows

    def test_montpellier_starts_after_today_and_deduplicates_overlapping_rows(self):
        from waste_collection_schedule.source.data_montpellier3m_fr import Source

        source = Source(street_name="Rue Test", house_number=3, commune="MONTPELLIER")
        row = {
            "nom_voie": "R TEST",
            "numero": "3",
            "commune": "MONTPELLIER",
            "om_jour": "W",
            "om_typ_col": "PAP",
        }
        with freeze_time("2026-10-14"):
            rows = list(source.preprocess([row, dict(row)], source))
        assert len(rows) == 8
        assert rows[0] == (datetime.date(2026, 10, 21), "Ordures ménagères")
        assert rows[-1] == (datetime.date(2026, 12, 9), "Ordures ménagères")


@pytest.mark.parametrize(
    "markup, marker, attribute, expected_label",
    [
        ('<img alt="Recyclage">', "img", ("title", "alt"), "Recyclage"),
        ('<img title="" alt="Recyclage">', "img", ("title", "alt"), None),
        ('<span class="RECYCLING"></span>', "span", "class", "RECYCLING"),
    ],
)
def test_html_calendar_grid_marker_attributes(
    markup, marker, attribute, expected_label
):
    from waste_collection_schedule.parsers import HtmlCalendarGrid

    response = MagicMock()
    response.text = (
        "<table><caption>Octobre 2026</caption><tr><td>2"
        + markup
        + "</td></tr></table>"
    )
    parser = HtmlCalendarGrid(
        table="table", header="caption", marker=marker, attribute=attribute
    )
    expected = [(datetime.date(2026, 10, 2), expected_label)] if expected_label else []
    assert parser(response) == expected


class TestRollingHtmlCalendarGrid:
    @staticmethod
    def _parser():
        from waste_collection_schedule.parsers import HtmlCalendarGrid

        return HtmlCalendarGrid(
            table="table",
            header="th",
            day=".day",
            rolling=True,
            marker=".pickup",
            attribute=("data-stream", "class"),
        )

    @staticmethod
    def _page(header, cells):
        return SimpleNamespace(
            text=f"<table><tr><th>{header}</th></tr><tr>{cells}</tr></table>"
        )

    @pytest.mark.parametrize(
        "header",
        [
            "December - January 2027",
            "December 2026 - January 2027",
            "<span>December</span> - <span>January 2027</span>",
        ],
    )
    def test_year_boundary_uses_range_header_even_when_a_day_has_no_pickup(
        self, header
    ):
        response = self._page(
            header,
            '<td><div class="day">30</div><span class="pickup red"></span></td><td><div class="day">31</div></td><td><div class="day">1</div><span class="pickup yellow"></span></td>',
        )
        assert self._parser()(response) == [
            (datetime.date(2026, 12, 30), "pickup"),
            (datetime.date(2027, 1, 1), "pickup"),
        ]

    def test_single_month_without_year_uses_frozen_current_year(self):
        with freeze_time("2026-10-25"):
            assert self._parser()(
                self._page(
                    "October",
                    '<td><div class="day">27</div><span class="pickup"></span></td>',
                )
            ) == [(datetime.date(2026, 10, 27), "pickup")]

    def test_multiple_month_boundaries_and_markers_keep_order(self):
        response = self._page(
            "October - December 2026",
            '<td><div class="day">31</div></td><td><div class="day">1</div><span class="pickup" data-stream="first"></span></td><td><div class="day">30</div></td><td><div class="day">1</div><span class="pickup" data-stream="second"></span><img class="pickup" data-stream="third"></td>',
        )
        assert self._parser()(response) == [
            (datetime.date(2026, 11, 1), "first"),
            (datetime.date(2026, 12, 1), "second"),
            (datetime.date(2026, 12, 1), "third"),
        ]

    @pytest.mark.parametrize(
        "cell, message",
        [
            ('<td><span class="pickup"></span></td>', "day number not found"),
            (
                '<td><div class="day">unknown</div></td>',
                "Invalid collection calendar day",
            ),
            ('<td><div class="day">32</div></td>', r"day.*range"),
        ],
    )
    def test_explicit_invalid_day_is_not_silently_skipped(self, cell, message):
        with pytest.raises(ValueError, match=message):
            self._parser()(self._page("October 2026", cell))


class TestAspNetFormRetriever:
    def test_steps_receive_current_state_and_share_a_verified_neutral_session(self):
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.service.AspNetForms import AspNetFormRetriever

        source = BaseSource()
        initial = MagicMock(text="initial-state")
        intermediate = MagicMock(text="updated-state")
        final = MagicMock(text="calendar")
        with patch(
            "waste_collection_schedule.service.AspNetForms.requests.Session"
        ) as factory:
            session = factory.return_value.__enter__.return_value
            session.get.return_value = initial
            session.post.side_effect = [intermediate, final]
            retriever = AspNetFormRetriever(
                "https://council.test/",
                steps=(lambda response, **_: {"__VIEWSTATE": response.text},) * 2,
            )
            assert retriever(source) is final
            factory.assert_called_once_with()
            assert [call.kwargs["data"] for call in session.post.call_args_list] == [
                {"__VIEWSTATE": "initial-state"},
                {"__VIEWSTATE": "updated-state"},
            ]
            assert session.get.call_args.kwargs.get("verify", True) is True
            assert all(
                call.kwargs.get("verify", True) is True
                for call in session.post.call_args_list
            )
            factory.return_value.__exit__.assert_called_once()

    def test_http_failure_stops_the_form_flow(self):
        import requests
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.service.AspNetForms import AspNetFormRetriever

        failure = MagicMock()
        failure.raise_for_status.side_effect = requests.HTTPError("upstream failure")
        with patch(
            "waste_collection_schedule.service.AspNetForms.requests.Session"
        ) as factory:
            session = factory.return_value.__enter__.return_value
            session.post.return_value = failure
            retriever = AspNetFormRetriever(
                "https://council.test/", steps=(lambda response, **_: {},) * 2
            )
            with pytest.raises(requests.HTTPError, match="upstream failure"):
                retriever(BaseSource())
            assert session.post.call_count == 1


class TestGossFormComponents:
    @staticmethod
    def _encoded_response(variable, value):
        import base64

        encoded = base64.b64encode(json.dumps(value).encode()).decode()
        return SimpleNamespace(text=f'var {variable} = "{encoded}";')

    @pytest.mark.parametrize("state_fields", [None, ("NONCE",), ()])
    def test_selected_state_fields_and_rotating_tokens(self, state_fields):
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.service.GossForm import (
            GossFormRetriever,
            GossStep,
        )

        def page(number):
            return SimpleNamespace(
                url="https://council.test/start",
                text=(
                    f'<form id="F_FORM" action="/step{number}">'
                    f'<input name="F_PAGESESSIONID" value="page{number}">'
                    f'<input name="F_NONCE" value="nonce{number}">'
                    '<input name="F_OTHER" value="keep-by-default"></form>'
                ),
                raise_for_status=MagicMock(),
            )

        source = BaseSource()
        source._session = MagicMock()
        source._session.get.return_value = page(1)
        final = page(3)
        source._session.post.side_effect = [page(2), final]
        retriever = GossFormRetriever(
            "https://council.test/start",
            form="F",
            state_fields=state_fields,
            steps=(GossStep("NEXT", fields=lambda response, **_: {"ANSWER": "yes"}),)
            * 2,
        )
        assert retriever(source) is final
        for number, call in enumerate(source._session.post.call_args_list, 1):
            assert call.args == (f"https://council.test/step{number}",)
            data = call.kwargs["data"]
            assert data["F_ANSWER"] == "yes"
            assert data["F_FORMACTION_NEXT"] == "F_NEXT"
            expected = {"F_ANSWER", "F_FORMACTION_NEXT"}
            if state_fields is None:
                expected |= {"F_PAGESESSIONID", "F_NONCE", "F_OTHER"}
            else:
                expected |= {f"F_{name}" for name in state_fields}
            assert set(data) == expected
            if "F_NONCE" in data:
                assert data["F_NONCE"] == f"nonce{number}"

    @pytest.mark.parametrize("wrapped", [False, True])
    @pytest.mark.parametrize("soap", [False, True])
    @pytest.mark.parametrize("single", [False, True])
    def test_whitespace_optional_wrappers_and_single_collection(
        self, wrapped, soap, single
    ):
        from waste_collection_schedule.service.GossForm import GossWhitespaceParser

        record = {"Date": "27/10/2026 00:00:00", "Service": "Recycling"}
        result = {
            "SuccessFlag": True,
            "Collections": {"Collection": record if single else [record]},
        }
        if soap:
            result = {"GetCollectionByUprnAndDateResult": result}
        if wrapped:
            result = {"value": result, "scope": "SERVERCLIENT"}
        response = self._encoded_response(
            "FSerializedVariables", {"Recordset1": result}
        )
        assert GossWhitespaceParser("F")(response) == [record]

    @pytest.mark.parametrize("collections", [None, {}, {"Collection": []}])
    def test_whitespace_empty_successful_calendar(self, collections):
        from waste_collection_schedule.service.GossForm import GossWhitespaceParser

        response = self._encoded_response(
            "FSerializedVariables",
            {"Recordset1": {"SuccessFlag": True, "Collections": collections}},
        )
        assert GossWhitespaceParser("F")(response) == []

    def test_whitespace_api_error_is_not_an_empty_calendar(self):
        from waste_collection_schedule.service.GossForm import GossWhitespaceParser

        response = self._encoded_response(
            "FSerializedVariables",
            {
                "Recordset1": {
                    "SuccessFlag": False,
                    "ErrorDescription": "upstream failed",
                }
            },
        )
        with pytest.raises(ValueError, match="upstream failed"):
            GossWhitespaceParser("F")(response)

    def test_whitespace_missing_recordset_is_reported(self):
        from waste_collection_schedule.service.GossForm import GossWhitespaceParser

        with pytest.raises(ValueError, match="Recordset1"):
            GossWhitespaceParser("F")(SimpleNamespace(text="<html>redesigned</html>"))

    def test_form_data_follows_page_order_and_ignores_unlisted_pages(self):
        from waste_collection_schedule.parsers import HtmlParser
        from waste_collection_schedule.service.GossForm import GossFormDataParser

        response = self._encoded_response(
            "FFormData",
            {
                "_PAGEORDER_": ["SECOND", "FIRST"],
                "FIRST": {"HTML": "<p>first</p>"},
                "SECOND": {"HTML": "<p>second</p>"},
                "UNLISTED": {"HTML": "<p>not a collection</p>"},
            },
        )
        parser = GossFormDataParser("HTML", parser=HtmlParser("p"))
        assert [tag.get_text() for tag in parser(response)] == ["second", "first"]

    def test_form_data_reads_named_pages_outside_page_order(self):
        from waste_collection_schedule.parsers import HtmlParser
        from waste_collection_schedule.service.GossForm import GossFormDataParser

        response = self._encoded_response(
            "FFormData",
            {
                "_PAGEORDER_": ["SEARCH_1"],
                "SEARCH_1": {"OTHER": "<p>search</p>"},
                "RESULTS_1": {"HTML": "<p>results</p>"},
            },
        )
        parser = GossFormDataParser("HTML", parser=HtmlParser("p"), pages=["RESULTS_1"])
        assert [tag.get_text() for tag in parser(response)] == ["results"]

        with pytest.raises(ValueError, match="RESULTS_2"):
            GossFormDataParser("HTML", parser=HtmlParser("p"), pages=["RESULTS_2"])(
                response
            )

    def test_form_data_missing_page_order_is_reported(self):
        from waste_collection_schedule.parsers import HtmlParser
        from waste_collection_schedule.service.GossForm import GossFormDataParser

        with pytest.raises(ValueError, match="_PAGEORDER_"):
            GossFormDataParser("HTML", parser=HtmlParser("p"))(
                SimpleNamespace(text="no data")
            )

    @pytest.mark.parametrize(
        "prefix",
        ["WASTECOLLECTIONDAYS202627OCT", "WASTECOLLECTIONDAYS202627"],
    )
    def test_east_lindsey_form_pattern_accepts_year_and_month_suffix(self, prefix):
        """East Lindsey's form name is the financial year, plus an optional month
        suffix after a mid-year route update. Bare field names and the
        processsubmission action are unchanged; only the prefix differs.
        """
        from pathlib import Path

        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.service.GossForm import (
            GossFormRetriever,
            encode_variables,
        )
        from waste_collection_schedule.source.e_lindsey_gov_uk import Source

        fixture = (
            Path(__file__).parent
            / "fixtures/e_lindsey_gov_uk/_waste_collection_days_202627oct_form.html"
        ).read_text()
        html = fixture.replace("WASTECOLLECTIONDAYS202627OCT", prefix)
        source = BaseSource()
        source.params = {"uprn": "100030786099"}
        source._session = MagicMock()
        page = SimpleNamespace(
            url="https://www.e-lindsey.gov.uk/mywastecollections",
            text=html,
            raise_for_status=MagicMock(),
        )
        source._session.get.return_value = page
        source._session.post.return_value = page
        # Use the source's own form pattern and lookup step.
        prepare = Source.retrieve.prepare
        assert isinstance(prepare, GossFormRetriever)
        assert prepare._form_name(page) == prefix
        result = prepare(source)
        assert result is page
        call = source._session.post.call_args
        assert "processsubmission" in call.args[0]
        data = call.kwargs["data"]
        assert data[f"{prefix}_PAGENAME"] == "LOOKUP"
        assert data[f"{prefix}_LOOKUP_CHOSENADDRESS"] == "100030786099"
        assert data[f"{prefix}_VARIABLES"] == encode_variables(
            {"ADDRESSSOURCE": "NLPGEL", "ADDRESSUPRN": "100030786099"}
        )
        assert data[f"{prefix}_FORMACTION_NEXT"] == f"{prefix}_LOOKUP_FIELD2"

    def test_east_lindsey_form_pattern_ignores_unrelated_goss_forms(self):
        from waste_collection_schedule.source.e_lindsey_gov_uk import Source

        html = (
            '<form id="RESIDENTCOLLECTIONDATES_FORM">'
            '<input name="RESIDENTCOLLECTIONDATES_PAGENAME" value="SEARCH">'
            "</form>"
            '<form id="WASTECOLLECTIONDAYS202627OCT_FORM" action="/processsubmission">'
            '<input name="WASTECOLLECTIONDAYS202627OCT_PAGENAME" value="LOOKUP">'
            "</form>"
        )
        page = SimpleNamespace(text=html, url="https://council.test/")
        assert (
            Source.retrieve.prepare._form_name(page) == "WASTECOLLECTIONDAYS202627OCT"
        )
        # A nearby council form must not be selected just because it has _PAGENAME.
        other = SimpleNamespace(
            text=(
                '<form id="RESIDENTCOLLECTIONDATES_FORM" action="/other">'
                '<input name="RESIDENTCOLLECTIONDATES_PAGENAME" value="SEARCH">'
                "</form>"
            ),
            url="https://council.test/",
        )
        assert Source.retrieve.prepare._form_name(other) == ""


class TestLinkedAssetRetriever:
    @pytest.mark.parametrize("page_error", [None, "requests", "curl"])
    def test_missing_link_or_page_transport_error_uses_fallback(self, page_error):
        import requests
        from curl_cffi.requests import RequestsError
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.retrievers import LinkedAssetRetriever

        source = BaseSource()
        source._session = MagicMock()
        asset = MagicMock(text="calendar")
        if page_error == "requests":
            page = requests.Timeout("page unavailable")
        elif page_error == "curl":
            page = RequestsError("page unavailable")
        else:
            page = SimpleNamespace(
                text="no script link", url="https://council.test/page"
            )
        source._session.get.side_effect = [page, asset]
        retriever = LinkedAssetRetriever(
            "https://council.test/page",
            pattern=r'src="([^"]+)"',
            fallback_url="https://static.test/calendar.js",
        )
        assert retriever(source) is asset
        assert [call.args[0] for call in source._session.get.call_args_list] == [
            "https://council.test/page",
            "https://static.test/calendar.js",
        ]
        asset.raise_for_status.assert_called_once()

    def test_relative_discovered_asset_wins_over_fallback(self):
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.retrievers import LinkedAssetRetriever

        source = BaseSource()
        source._session = MagicMock()
        source._session.get.side_effect = [
            SimpleNamespace(
                text='<script src="../build/calendar.js?v=2"></script>',
                url="https://council.test/bin/page",
            ),
            MagicMock(),
        ]
        LinkedAssetRetriever(
            "https://council.test/bin/page",
            pattern=r'src="([^"]+)"',
            fallback_url="https://static.test/old.js",
        )(source)
        assert (
            source._session.get.call_args.args[0]
            == "https://council.test/build/calendar.js?v=2"
        )

    def test_asset_http_error_propagates(self):
        import requests
        from waste_collection_schedule.base_source import BaseSource
        from waste_collection_schedule.retrievers import LinkedAssetRetriever

        source = BaseSource()
        source._session = MagicMock()
        failed = MagicMock()
        failed.raise_for_status.side_effect = requests.HTTPError("asset unavailable")
        source._session.get.side_effect = [
            SimpleNamespace(text="blocked", url="https://council.test/"),
            failed,
        ]
        with pytest.raises(requests.HTTPError, match="asset unavailable"):
            LinkedAssetRetriever(
                "https://council.test/",
                pattern=r'src="([^"]+)"',
                fallback_url="https://static.test/calendar.js",
            )(source)


class TestJsObjectParser:
    def test_unquoted_keys_zero_based_months_and_strings_are_decoded_without_execution(
        self,
    ):
        from waste_collection_schedule.parsers import JsObjectParser

        parser = JsObjectParser({"calendar": r"const data=(.*);"})
        response = SimpleNamespace(
            text='const data={zone1:[new Date(2026,0,2),new Date(2026,11,31)],label:"key:new Date(2026,0,1)",nested:{items:["glass","mixed"]}};'
        )
        assert parser(response) == {
            "calendar": {
                "zone1": ["2026-01-02", "2026-12-31"],
                "label": "key:new Date(2026,0,1)",
                "nested": {"items": ["glass", "mixed"]},
            }
        }

    def test_missing_object_is_an_error(self):
        from waste_collection_schedule.parsers import JsObjectParser

        with pytest.raises(ValueError, match="not found"):
            JsObjectParser({"calendar": r"const data=(.*);"})(
                SimpleNamespace(text="unrelated script")
            )

    @pytest.mark.parametrize(
        "literal", ["{day:new Date(2026,12,1)}", "{day:dangerousFunction()}"]
    )
    def test_invalid_dates_and_non_json_expressions_are_rejected(self, literal):
        from waste_collection_schedule.parsers import JsObjectParser

        with pytest.raises(ValueError):
            JsObjectParser({"calendar": r"const data=(.*);"})(
                SimpleNamespace(text=f"const data={literal};")
            )


class TestNamedResponses:
    def test_each_named_parser_receives_its_response_and_source(self):
        from waste_collection_schedule.parsers import NamedResponses

        first = MagicMock(return_value={"zones": []})
        second = MagicMock(return_value={"features": []})
        source = MagicMock()
        assert NamedResponses({"calendar": first, "address": second})(
            ["script", "json"], source
        ) == [{"calendar": {"zones": []}, "address": {"features": []}}]
        first.assert_called_once_with("script", source)
        second.assert_called_once_with("json", source)

    @pytest.mark.parametrize("responses", [[], ["one", "extra"]])
    def test_missing_or_extra_response_is_an_error(self, responses):
        from waste_collection_schedule.parsers import NamedResponses

        with pytest.raises(ValueError, match="number of responses"):
            NamedResponses({"calendar": MagicMock()})(responses)


class TestRoutedResponses:
    def test_each_response_goes_to_the_parser_it_is_routed_to(self):
        from waste_collection_schedule.parsers import RoutedResponses

        ics = MagicMock(side_effect=lambda r, s: [f"ics:{r}"])
        pdf = MagicMock(side_effect=lambda r, s: [f"pdf:{r}"])
        source = MagicMock()
        parser = RoutedResponses(
            route=lambda r: "pdf" if r.endswith(".pdf") else "ics",
            parsers={"ics": ics, "pdf": pdf},
        )
        # Any number of responses, in any order, concatenated in order.
        assert parser(["2026.ics", "plan.pdf", "2027.ics"], source) == [
            "ics:2026.ics",
            "pdf:plan.pdf",
            "ics:2027.ics",
        ]
        pdf.assert_called_once_with("plan.pdf", source)

    def test_a_single_response_is_routed_too(self):
        from waste_collection_schedule.parsers import RoutedResponses

        response = MagicMock(status_code=200)
        parser = RoutedResponses(
            route=lambda r: "ics", parsers={"ics": lambda r, s: ["one"]}
        )
        assert parser(response) == ["one"]

    def test_a_route_without_parser_is_an_error(self):
        from waste_collection_schedule.parsers import RoutedResponses

        parser = RoutedResponses(route=lambda r: "xlsx", parsers={"ics": MagicMock()})
        with pytest.raises(ValueError, match="'xlsx'"):
            parser(["sheet.xlsx"])

    def test_is_pdf_reads_the_document_header(self):
        from waste_collection_schedule.parsers import is_pdf

        assert is_pdf(MagicMock(content=b"%PDF-1.7\n..."))
        assert not is_pdf(MagicMock(content=b"BEGIN:VCALENDAR"))


class TestRoundAreaSelector:
    @staticmethod
    def _select(params, records, **kwargs):
        from waste_collection_schedule.preprocessors import RoundAreaSelector

        selector = RoundAreaSelector(
            rounds={"rest": "Restabfall", "gelb": "Gelbe Tonne"}, **kwargs
        )
        return selector(records, MagicMock(params=params))

    def test_keeps_the_rows_of_each_rounds_area(self):
        import datetime

        day = datetime.date(2027, 1, 4)
        records = [(day, "Restabfall 1"), (day, "Restabfall 2"), (day, "Gelbe Tonne 3")]
        assert self._select({"rest": 1, "gelb": 3}, records) == [
            (day, "Restabfall"),
            (day, "Gelbe Tonne"),
        ]

    def test_a_required_round_left_unset_is_not_checked(self):
        import datetime

        day = datetime.date(2027, 1, 4)
        # The optional "gelb" field is empty: no Gelbe Tonne rows is fine.
        assert self._select({"rest": 1, "gelb": None}, [(day, "Restabfall 1")]) == [
            (day, "Restabfall")
        ]

    def test_a_set_round_that_never_appears_raises(self):
        import datetime

        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
        )

        day = datetime.date(2027, 1, 4)
        with pytest.raises(SourceArgumentNotFoundWithSuggestions):
            self._select({"rest": 1, "gelb": 9}, [(day, "Restabfall 1")])


class TestSourceSessionImpersonation:
    @pytest.mark.parametrize("fingerprint", ["chrome", None, "firefox"])
    def test_configured_fingerprint_is_used_for_cached_per_source_session(
        self, fingerprint
    ):
        from waste_collection_schedule.base_source import BaseSource

        class ConfiguredSource(BaseSource):
            IMPERSONATE = fingerprint

        with patch("curl_cffi.requests.Session") as factory:
            first = ConfiguredSource()
            second = ConfiguredSource()
            factory.assert_not_called()
            assert first.session is first.session
            factory.assert_called_once_with(impersonate=fingerprint)
            _ = second.session
            assert factory.call_count == 2

    def test_default_fingerprint_stays_chrome(self):
        from waste_collection_schedule.base_source import BaseSource

        with patch("curl_cffi.requests.Session") as factory:
            _ = BaseSource().session
            factory.assert_called_once_with(impersonate="chrome")

    def test_configured_http_version_is_used_for_the_session(self):
        from curl_cffi import CurlHttpVersion
        from waste_collection_schedule.base_source import BaseSource

        class Http11Source(BaseSource):
            HTTP_VERSION = "1.1"

        with patch("curl_cffi.requests.Session") as factory:
            _ = Http11Source().session
            factory.assert_called_once_with(
                impersonate="chrome", http_version=CurlHttpVersion.V1_1
            )


class TestSelectedRetrieval:
    def test_only_selected_flow_runs(self):
        from waste_collection_schedule.retrievers import SelectRetriever

        direct, address = MagicMock(return_value="calendar"), MagicMock()
        source = SimpleNamespace(params={"payload": {"id": 1}})
        retrieve = SelectRetriever(
            lambda source: "direct" if source.params.get("payload") else "address",
            {"direct": direct, "address": address},
        )
        assert retrieve(source) == "calendar"
        direct.assert_called_once_with(source)
        address.assert_not_called()

    def test_failure_does_not_try_other_input_mode(self):
        from waste_collection_schedule.retrievers import SelectRetriever

        failed, other = MagicMock(side_effect=ValueError("upstream")), MagicMock()
        with pytest.raises(ValueError, match="upstream"):
            SelectRetriever(
                lambda source: "direct", {"direct": failed, "address": other}
            )(MagicMock())
        other.assert_not_called()


class TestHtmlFormFlow:
    @staticmethod
    def response(html="", *, status=200, url="https://council.test/find", headers=None):
        return SimpleNamespace(
            text=html,
            status_code=status,
            url=url,
            headers=headers or {},
            raise_for_status=MagicMock(),
        )

    def test_preserves_successful_controls_and_only_selected_button(self):
        from bs4 import BeautifulSoup
        from waste_collection_schedule.service.HtmlForms import form_values

        form = BeautifulSoup(
            """<form><input name="csrf" value="token">
            <input name="checked" type="checkbox" checked value="yes">
            <input name="unchecked" type="checkbox" value="no">
            <select name="address"><option value="1">One</option><option selected value="2">Two</option></select>
            <textarea name="notes">text</textarea><button name="next" value="go">Next</button>
            <button name="back" value="previous">Back</button></form>""",
            "html.parser",
        ).form
        assert form_values(form, "next") == {
            "csrf": "token",
            "checked": "yes",
            "address": "2",
            "notes": "text",
            "next": "go",
        }

    def test_missing_action_submits_to_current_url_and_carries_new_tokens(self):
        from waste_collection_schedule.service.HtmlForms import (
            FormStep,
            HtmlFormRetriever,
        )

        first = self.response(
            '<form><input name="csrf" value="first"><input name="postcode"></form>'
        )
        second = self.response(
            '<form action="/submit"><input name="csrf" value="second"><select name="address"></select></form>'
        )
        final = self.response("calendar")
        source = SimpleNamespace(
            params={"postcode": "AB1", "address": "7"}, session=MagicMock()
        )
        source.session.get.return_value = first
        source.session.post.side_effect = [second, final]
        retrieve = HtmlFormRetriever(
            "https://council.test/find",
            steps=(
                FormStep(
                    'input[name="postcode"]',
                    lambda response, postcode, **_: {"postcode": postcode},
                    "postcode",
                ),
                FormStep(
                    'select[name="address"]',
                    lambda response, address, **_: {"address": address},
                    "address",
                ),
            ),
        )
        assert retrieve(source) is final
        calls = source.session.post.call_args_list
        assert calls[0].args == ("https://council.test/find",)
        assert calls[0].kwargs["data"] == {"csrf": "first", "postcode": "AB1"}
        assert calls[1].args == ("https://council.test/submit",)
        assert calls[1].kwargs["data"] == {"csrf": "second", "address": "7"}

    @pytest.mark.parametrize("hops", [1, 10, 11])
    def test_explicit_relative_redirects_are_bounded(self, hops):
        from waste_collection_schedule.service.HtmlForms import (
            FormStep,
            HtmlFormRetriever,
        )

        initial = self.response(
            '<form action="/submit"><input name="token" value="x"></form>'
        )
        redirect = self.response(status=303, headers={"Location": "/next"})
        final = self.response("calendar")
        source = SimpleNamespace(params={}, session=MagicMock())
        source.session.get.side_effect = [initial] + [redirect] * (hops - 1) + [final]
        source.session.post.return_value = redirect
        retrieve = HtmlFormRetriever(
            "https://council.test/find",
            steps=(
                FormStep("form", lambda response, **_: {}, "address", redirects=True),
            ),
        )
        if hops > 10:
            with pytest.raises(ValueError, match="Too many"):
                retrieve(source)
        else:
            assert retrieve(source) is final
            assert source.session.get.call_args.args == ("https://council.test/next",)
            assert source.session.get.call_args.kwargs["allow_redirects"] is False

    def test_http_error_propagates(self):
        import requests
        from waste_collection_schedule.service.HtmlForms import HtmlFormRetriever

        response = self.response(status=503)
        response.raise_for_status.side_effect = requests.HTTPError("unavailable")
        source = SimpleNamespace(params={}, session=MagicMock())
        source.session.get.return_value = response
        with pytest.raises(requests.HTTPError, match="unavailable"):
            HtmlFormRetriever("https://council.test/find", steps=())(source)
        source.session.post.assert_not_called()

    def test_missing_form_is_argument_error(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound
        from waste_collection_schedule.service.HtmlForms import (
            FormStep,
            HtmlFormRetriever,
        )

        source = SimpleNamespace(params={"postcode": "missing"}, session=MagicMock())
        source.session.get.return_value = self.response("no form")
        with pytest.raises(SourceArgumentNotFound):
            HtmlFormRetriever(
                "https://council.test/find",
                steps=(FormStep("form", lambda response, **_: {}, "postcode"),),
            )(source)


class TestGossJsonResult:
    def test_nested_formdata_accepts_omitted_base64_padding(self):
        import base64
        import json

        from waste_collection_schedule.service.GossForm import GossJsonParser

        value = {
            "PAGE3_1": {"FIELD15": {"success": True, "calArray": [{"bin": "Blue"}]}}
        }
        raw = base64.b64encode(json.dumps(value).encode()).decode().rstrip("=")
        assert GossJsonParser("PAGE3_1", "FIELD15")(
            SimpleNamespace(text=f'var BINDAYSFormData = "{raw}";')
        ) == [value["PAGE3_1"]["FIELD15"]]

    @pytest.mark.parametrize(
        "value", [{}, {"PAGE3_1": {}}, {"PAGE3_1": {"FIELD15": []}}]
    )
    def test_missing_or_invalid_result_raises(self, value):
        import base64
        import json

        from waste_collection_schedule.service.GossForm import GossJsonParser

        raw = base64.b64encode(json.dumps(value).encode()).decode()
        with pytest.raises(ValueError):
            GossJsonParser("PAGE3_1", "FIELD15")(
                SimpleNamespace(text=f'var BINDAYSFormData = "{raw}";')
            )


class TestKmlWeekdayZones:
    @staticmethod
    def parser():
        from waste_collection_schedule.service.KmlZones import KmlWeekdayZoneParser

        return KmlWeekdayZoneParser(
            folder="RESIDUOS",
            groups={
                "general": r"MEZCLADOS\s*\(([^)]+)\)",
                "recycling": r"RECICLABLES\s*\(([^)]+)\)",
            },
            weekdays={"MIERCOLES": 2, "DOMINGO": 6, "MARTES": 1},
        )

    @staticmethod
    def responses(
        x=1, y=1, name="MEZCLADOS (MIÉRCOLES - DOMINGOS) RECICLABLES (MARTES)"
    ):
        point = MagicMock()
        point.json.return_value = [{"lon": str(x), "lat": str(y)}]
        markup = f"""<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Folder><name>RECOLECCIÓN DE RESIDUOS</name>
            <Placemark><name>{name}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>0,0,0 2,0,0 2,2,0 0,2,0 0,0,0</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
            </Folder></Document></kml>"""
        return [point, SimpleNamespace(content=markup.encode())]

    def test_reads_only_published_days_from_the_matching_polygon(self):
        assert self.parser()(self.responses()) == [
            {"weekday": 2, "type": "general"},
            {"weekday": 6, "type": "general"},
            {"weekday": 1, "type": "recycling"},
        ]

    def test_point_outside_zones_is_an_address_error(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound

        with pytest.raises(SourceArgumentNotFound):
            self.parser()(self.responses(x=5))

    def test_unresolved_address_is_an_address_error(self):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound

        responses = self.responses()
        responses[0].json.return_value = []
        with pytest.raises(SourceArgumentNotFound):
            self.parser()(responses)

    def test_changed_zone_labels_fail_rather_than_returning_an_empty_calendar(self):
        with pytest.raises(ValueError, match="no recognised collection zones"):
            self.parser()(self.responses(name="Unrecognised schedule"))

    def test_missing_kml_document_is_an_error(self):
        responses = self.responses()
        responses[1].content = b'<kml xmlns="http://www.opengis.net/kml/2.2"/>'
        with pytest.raises(ValueError, match="no Document"):
            self.parser()(responses)


@freeze_time("2026-10-26")
def test_canterbury_bankstown_reads_the_published_anchor():
    import gzip

    from waste_collection_schedule.preprocessors import RecurrenceExpander
    from waste_collection_schedule.service.CanterburyBankstown import CalendarParser
    from waste_collection_schedule.source.cbcity_nsw_gov_au import Source

    record = {
        "fullAddress": "102 Crinan Street, Hurlstone Park 2193",
        "tab": "1",
        "zone": "A",
        "redServiceDay": "Monday",
        "yellowServiceDay": "Monday",
    }
    response = SimpleNamespace(content=gzip.compress(json.dumps([record]).encode()))
    source = Source(address=record["fullAddress"])
    dates = []
    for anchor in (7, 14):
        parsed = CalendarParser()(
            [response, SimpleNamespace(text=f"var cycle=new Date(2021,2,{anchor});")],
            source,
        )
        rows = list(RecurrenceExpander(lambda schedule, _: (schedule,))(parsed, source))
        dates.append({d for d, key in rows if key == "yellow"})
    assert dates[0] and dates[1]
    assert not dates[0] & dates[1]
    with pytest.raises(ValueError, match="anchor is missing"):
        CalendarParser()(
            [response, SimpleNamespace(text="changed application")], source
        )


@freeze_time("2026-10-26")
def test_sunshine_coast_reads_widget_anchor_and_includes_today():
    from waste_collection_schedule.preprocessors import RecurrenceExpander
    from waste_collection_schedule.service.SunshineCoast import CalendarParser
    from waste_collection_schedule.source.sunshinecoast_qld_gov_au import Source

    response = MagicMock()
    response.json.return_value = [
        {"street": "Main St", "locality": "Eumundi", "day": "Monday", "week": "1"}
    ]
    source = Source(street_name="Main St", locality="Eumundi")
    dates = []
    for anchor in ("2021-12-11", "2021-12-18"):
        widget = SimpleNamespace(
            text=f'const O=y("{anchor}"),x=s=>y(s).startOf("week").diff(O,"week")%2===0?"1":"2";'
        )
        schedules = CalendarParser()((widget, response), source)
        rows = list(
            RecurrenceExpander(lambda schedule, _: (schedule,))(schedules, source)
        )
        assert (datetime.date(2026, 10, 26), "general") in rows
        dates.append({d for d, key in rows if key == "recycling"})
    assert not dates[0] & dates[1]


@pytest.mark.parametrize(
    "number,expected", [(None, "TUESDAY"), (200, "TUESDAY"), (500, "TUESDAY")]
)
def test_stamford_all_range_applies_with_or_without_house_number(number, expected):
    from bs4 import BeautifulSoup
    from waste_collection_schedule.service.StamfordCalendar import determine_day

    table = BeautifulSoup(
        "<table><tr><td>ALL</td><td>PARKER AVE</td><td>TUESDAY</td></tr></table>",
        "html.parser",
    ).table
    assert determine_day(table, "Garbage", "Parker Ave", number) == expected


def test_stamford_number_ranges_keep_odd_even_and_no_service():
    from bs4 import BeautifulSoup
    from waste_collection_schedule.exceptions import (
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service.StamfordCalendar import determine_day

    table = BeautifulSoup(
        "<table><tr><td>1 TO 100 ODD</td><td>MAIN</td><td>MONDAY</td></tr><tr><td>1 TO 100 EVEN</td><td>MAIN</td><td>THURSDAY</td></tr><tr><td>101 TO 200 BOTH</td><td>MAIN</td><td>NO RECYCLING PICKUP</td></tr></table>",
        "html.parser",
    ).table
    assert determine_day(table, "Recycling", "Main", 51) == "MONDAY"
    assert determine_day(table, "Recycling", "Main", 52) == "THURSDAY"
    assert determine_day(table, "Recycling", "Main", 150) is None
    with pytest.raises(SourceArgumentRequiredWithSuggestions):
        determine_day(table, "Recycling", "Main", None)


@freeze_time("2027-01-01")
def test_gpsea_precision_uses_the_linked_calendar_year_and_keeps_descriptions():
    from waste_collection_schedule.preprocessors import RecurrenceExpander
    from waste_collection_schedule.service.GeoSoftware import schedules
    from waste_collection_schedule.source.sudestavenir_fr import Source

    record = {
        "Calendrier": '<a href="/2025/12/collectes-2026.pdf">calendar</a>',
        "ve_frequen": "QUINZAINE",
        "ve_jour": "lundi",
        "ve_precisi": "Janv. : 5 - 19",
        "om_frequen": "HEBDOMADAIRE",
        "om_jour": "lundi",
        "om_am_pm": "AM",
    }
    rows = list(RecurrenceExpander(schedules)([record]))
    assert rows and not any(key.startswith("ve|") for _, key in rows)
    source = Source(commune="Creteil", street="PL DU GRAND PAVOIS", house_number="1")
    collection = source.transform(rows[0])
    assert collection.description == "Matin"


@freeze_time("2026-03-01")
def test_gpsea_bounded_season_does_not_expand_into_the_next_year():
    from waste_collection_schedule.preprocessors import RecurrenceExpander
    from waste_collection_schedule.service.GeoSoftware import schedules

    record = {
        "Calendrier": '<a href="/collectes-2026.pdf">calendar</a>',
        "dv_frequen": "HEBDOMADAIRE",
        "dv_jour": "lundi",
        "dv_precisi": "À partir du 1 mars au 30 novembre",
    }
    rows = list(RecurrenceExpander(schedules)([record]))
    assert rows
    assert min(d for d, _ in rows) == datetime.date(2026, 3, 2)
    assert max(d for d, _ in rows) == datetime.date(2026, 11, 30)


def test_with_params_binds_provider_without_mutating_source_or_session():
    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.retrievers import WithParams

    source = BaseSource()
    source.params = {"city": "Wieliczka", "municipality": "saved-other-value"}
    source._session = SimpleNamespace(marker="original session")
    observed = []

    def retrieve(view):
        observed.append(view)
        return dict(view.params), view.session

    params, session = WithParams(retrieve, municipality="wieliczka")(source)
    assert params == {"city": "Wieliczka", "municipality": "wieliczka"}
    assert source.params == {"city": "Wieliczka", "municipality": "saved-other-value"}
    assert observed[0] is not source
    assert session is source.session


def test_log_once_preserves_rows_and_warns_once(caplog):
    from waste_collection_schedule.preprocessors import LogOnce

    notice = LogOnce("Use the supported replacement", logger="migration-test")
    rows = [(datetime.date(2026, 10, 26), "paper")]
    assert notice(rows) is rows
    assert notice(rows) is rows
    assert (
        sum(r.message == "Use the supported replacement" for r in caplog.records) == 1
    )


@pytest.mark.parametrize("picture", ["https://example.org/bin.png", None])
def test_json_picture_metadata_survives_combined_type_expansion(picture):
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.transformers import JsonTransformer

    transform = JsonTransformer(
        date_key="date",
        type_key="type",
        picture_key=lambda row: row["thumb"].get("url"),
        type_value_map={"combined": [wt.PAPER, wt.GLASS]},
    )
    entries = transform(
        {"date": "2026-10-26", "type": "combined", "thumb": {"url": picture}}
    )
    assert len(entries) == 2
    assert all(e.picture == picture for e in entries)


@pytest.mark.parametrize(
    "name,label", [("96 Gallon Toter", "96 Gallon Toter"), ("", "MSW"), (None, "MSW")]
)
def test_json_label_key_keeps_the_name_of_a_type_classified_by_code(name, label):
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.transformers import JsonTransformer

    transform = JsonTransformer(
        date_key="date",
        type_key="code",
        label_key="name",
        type_value_map={"MSW": [wt.GENERAL_WASTE, wt.BULKY_WASTE]},
    )
    entries = transform({"date": "2026-10-26", "code": "MSW", "name": name})
    assert [e.waste_type for e in entries] == [wt.GENERAL_WASTE, wt.BULKY_WASTE]
    assert [e.original_label for e in entries] == [label, label]
    assert [e.description for e in entries] == [None, None]


def test_wolverhampton_dated_calendar_keeps_all_services_and_year_boundary():
    from waste_collection_schedule.service.DrupalServiceCalendar import (
        ServiceCalendarParser,
    )

    html = '<table class="calendar"><thead><tr><th>January 2027</th></tr></thead><tr><td><table class="services-row"><tr><td class="td-date">Sat, 2 Jan</td><td class="service service-row waste"></td><td class="service service-row recycling"></td><td class="service service-row garden"></td><td class="service service-row food"></td></tr></table></td></tr></table>'
    response = MagicMock()
    response.json.return_value = [
        {
            "command": "insert",
            "selector": "#bin-collection-calendar-widget--content",
            "data": html,
        }
    ]
    rows = ServiceCalendarParser()(response)
    assert rows == [
        (datetime.date(2027, 1, 2), kind)
        for kind in ("food", "garden", "recycling", "waste")
    ]
    response.json.return_value[0]["data"] = html.replace("Sat, 2 Jan", "Fri, 2 Jan")
    with pytest.raises(ValueError, match="disagrees"):
        ServiceCalendarParser()(response)


def test_wolverhampton_rejects_missing_calendar_and_unknown_service():
    from waste_collection_schedule.service.DrupalServiceCalendar import (
        ServiceCalendarParser,
    )

    response = MagicMock()
    response.json.return_value = []
    with pytest.raises(ValueError, match="unique dated"):
        ServiceCalendarParser()(response)
    response.json.return_value = [
        {
            "command": "insert",
            "selector": "#bin-collection-calendar-widget--content",
            "data": '<table class="calendar"><thead><tr><th>October 2026</th></tr></thead><tr><td><table class="services-row"><tr><td class="td-date">Wed, 28 Oct</td><td class="service service-row changed-bin"></td></tr></table></td></tr></table>',
        }
    ]
    with pytest.raises(ValueError, match="Unknown collection"):
        ServiceCalendarParser()(response)


@pytest.mark.parametrize("module", ["awb_mainz_bingen_de", "kaw_mainz_bingen_de"])
def test_kaw_mainz_saved_legacy_args_are_accepted_without_unused_form_fields(module):
    # KAW moved to Müllmax (#8400), which selects the calendar by town alone:
    # configurations saved with the old bezirk and strasse (and a stray space
    # around the town) must keep working.
    from importlib import import_module

    import cassette
    from fixtures_support import fixture_path

    Source = import_module(f"waste_collection_schedule.source.{module}").Source
    case = "Stadt Bingen, Bingen-Stadt"
    args = Source.TEST_CASES[case]
    path = fixture_path(module, case)
    with cassette.replaying(path):
        expected = Source(**args).fetch()
    with cassette.replaying(path):
        actual = Source(
            ort=f"  {args['ort']} ", bezirk="Stadt Bingen", strasse="Hafenstraße"
        ).fetch()
    assert expected
    assert [(e.date, e.waste_type, e.location, e.description) for e in actual] == [
        (e.date, e.waste_type, e.location, e.description) for e in expected
    ]
    fields = {name for param in Source.PARAMS for name in param.fields}
    assert fields == {"ort"}
    # Declared as what KAW's calendar yields, not muellmax_de's whole map.
    assert {e.waste_type.id for e in expected} == {t.id for t in Source.WASTE_TYPES}


def test_kaw_mainz_unknown_town_blames_ort_not_the_muellmax_form_fields():
    import cassette
    from fixtures_support import error_fixture_path
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
    )
    from waste_collection_schedule.source.awb_mainz_bingen_de import Source

    case = "Unknown town"
    with (
        cassette.replaying(error_fixture_path("awb_mainz_bingen_de", case)),
        pytest.raises(SourceArgumentNotFoundWithSuggestions) as error,
    ):
        Source(**Source.ERROR_TEST_CASES[case], bezirk="Stadt Bingen").fetch()
    assert error.value.argument == "ort"
    # The towns Müllmax lists become the dropdown in the config flow.
    assert "Jugenheim" in error.value.suggestions


def _muellmax_walk(retriever, params, pages):
    """Run a MuellmaxRetriever over canned pages; return the form posts or the error."""
    posts: list[dict] = []
    replies = iter(pages)
    session = MagicMock()

    def reply(text):
        return SimpleNamespace(
            text=text, status_code=200, raise_for_status=lambda: None
        )

    session.get.side_effect = lambda url: reply(next(replies))

    def post(url, data):
        posts.append({"url": url, **data})
        return reply(next(replies, ""))

    session.post.side_effect = post
    try:
        retriever(SimpleNamespace(params=params, session=session))
    except Exception as error:  # the caller asserts on what was raised
        return posts, error
    return posts, None


def test_muellmax_retriever_reads_and_blames_the_params_a_source_names():
    # A source that keeps its own argument names (#8400) gets them back in
    # every error; muellmax_de's own field names stay the default.
    from waste_collection_schedule.exceptions import (
        SourceArgumentExceptionMultiple,
        SourceArgumentNotFoundWithSuggestions,
    )
    from waste_collection_schedule.service.MuellmaxDe import MuellmaxRetriever

    token = '<input name="mm_ses" value="t">'
    numbers = token + (
        '<select name="mm_frm_hnr_sel"><option value="1;A;5;">5</option>'
        '<option value="1;B;7;">7</option></select>'
    )
    limit = "Abfragelimit wurde überschritten"
    named = MuellmaxRetriever(
        service="Abc", city="ort", street="strasse", house_number="nr"
    )
    own = {"ort": " Ort ", "strasse": " Weg ", "nr": 7}

    # The fixed service id wins, and the form still gets Müllmax's field names.
    posts, error = _muellmax_walk(named, own, [token, token, token, numbers, token])
    assert {post["url"] for post in posts} == {
        "https://www.muellmax.de/abfallkalender/abc/res/AbcStart.php"
    }
    assert posts[1]["mm_frm_ort_sel"] == "Ort"
    assert posts[2]["mm_frm_str_name"] == "Weg"
    assert posts[3]["mm_frm_hnr_sel"] == "1;B;7;"
    assert isinstance(error, SourceArgumentExceptionMultiple)
    assert error.arguments == ["ort", "strasse", "nr"]

    # A house number the form wants but nobody gave is asked for by its name.
    _, error = _muellmax_walk(named, {**own, "nr": None}, [token] * 3 + [numbers])
    assert isinstance(error, SourceArgumentNotFoundWithSuggestions)
    assert error.argument == "nr"

    # The 24 h block names only the address params the source declares.
    _, error = _muellmax_walk(named, {"ort": "Ort"}, [limit])
    assert isinstance(error, SourceArgumentExceptionMultiple)
    assert error.arguments == ["ort"]
    assert "query limit" in str(error)

    # Unchanged for muellmax_de itself.
    defaults = {
        "service": " awm ",
        "mm_frm_ort_sel": None,
        "mm_frm_str_sel": "Weg",
        "mm_frm_hnr_sel": None,
    }
    posts, error = _muellmax_walk(MuellmaxRetriever(), defaults, [token, token, limit])
    assert posts[0]["url"].endswith("/abfallkalender/awm/res/AwmStart.php")
    assert "mm_frm_ort_sel" not in posts[1]
    assert isinstance(error, SourceArgumentExceptionMultiple)
    assert error.arguments == ["mm_frm_ort_sel", "mm_frm_str_sel", "mm_frm_hnr_sel"]


_MZB = {"service": "Mzb", "mm_frm_ort_sel": "Jugenheim"}
_MZB_START = '<h2>Termine und Standorte</h2><input name="mm_ses" value="t">'
_MZB_TOWNS = (
    '<h2>Ortsauswahl</h2><input name="mm_ses" value="t"><select name="mm_frm_ort_sel">'
    '<option value="Jugenheim">J</option><option value="Bingen-Stadt">B</option></select>'
)


@pytest.mark.parametrize(
    "page",
    [
        "<p>Das Abfragelimit wurde überschritten!</p>",
        "<p>Das Abfragelimit wurde\n<b>&uuml;berschritten</b>!</p>",
    ],
)
def test_muellmax_recognises_the_query_limit_page_despite_markup(page):
    from waste_collection_schedule.service.MuellmaxDe import MuellmaxRetriever

    _, error = _muellmax_walk(MuellmaxRetriever(), _MZB, [_MZB_START, page])
    assert "query limit" in str(error)


def test_muellmax_does_not_blame_the_address_for_a_foreign_page():
    # Before #8731 any unexpected answer read "offers no waste types".
    from waste_collection_schedule.service.MuellmaxDe import MuellmaxRetriever

    blocked = "<title>Access denied</title>"
    _, error = _muellmax_walk(MuellmaxRetriever(), _MZB, [_MZB_START, blocked])
    assert isinstance(error, ValueError)
    assert "Access denied" in str(error)
    assert "not a configuration problem" in str(error)


def test_muellmax_tells_a_wrong_town_from_a_dropped_session():
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service.MuellmaxDe import MuellmaxRetriever

    # The form falls back to its start page in every one of these cases.
    pages = [_MZB_START, _MZB_TOWNS, _MZB_START]

    wrong = {**_MZB, "mm_frm_ort_sel": "55270 Jugenheim"}
    _, error = _muellmax_walk(MuellmaxRetriever(), wrong, pages)
    assert isinstance(error, SourceArgumentNotFoundWithSuggestions)
    assert error.argument == "mm_frm_ort_sel"
    assert error.suggestions == ["Jugenheim", "Bingen-Stadt"]

    missing = {**_MZB, "mm_frm_ort_sel": None}
    _, error = _muellmax_walk(MuellmaxRetriever(), missing, pages)
    assert isinstance(error, SourceArgumentRequiredWithSuggestions)

    # Müllmax lists this town, so the user's input cannot be the problem.
    _, error = _muellmax_walk(
        MuellmaxRetriever(), {**_MZB, "mm_frm_ort_sel": "jugenheim"}, pages
    )
    assert isinstance(error, ValueError)
    assert "Termine und Standorte" in str(error)


def test_muellmax_logs_each_step_without_the_address(caplog):
    from waste_collection_schedule.service.MuellmaxDe import MuellmaxRetriever

    with caplog.at_level("DEBUG"):
        _muellmax_walk(MuellmaxRetriever(), _MZB, [_MZB_START, _MZB_TOWNS, _MZB_START])
    assert "HTTP 200, page 'Ortsauswahl'" in caplog.text
    assert "Jugenheim" not in caplog.text


def test_achieveforms_rows_parser_merges_collect_all_responses():
    # A collect_all retriever returns one response per lookup; when the rows
    # name their own bins (mid_devon_gov_uk), the parser merges every
    # response's rows, a skipped step ({}) and an empty rows_data adding none.
    from waste_collection_schedule.service.AchieveForms import AchieveFormsRowsParser

    def response(rows):
        return {"integration": {"transformed": {"rows_data": rows}}}

    first = {"display": "21-Dec-26", "CollectionItems": "Blue Food Caddy"}
    second = {"display": "06-Jan-27", "CollectionItems": "Residual (Black Sack) Waste"}
    third = {"display": "30-Dec-26", "CollectionItems": "Recycling"}
    parsed = AchieveFormsRowsParser()(
        [response({"0": first}), {}, response([]), response([second, third])]
    )
    assert parsed == [first, second, third]

    # A single response is still returned unchanged.
    assert AchieveFormsRowsParser()(response({"0": first})) == {"0": first}


def test_achieveforms_rows_parser_flags_a_collect_all_response_without_rows():
    from waste_collection_schedule.response_shape import ResponseShapeError
    from waste_collection_schedule.service.AchieveForms import AchieveFormsRowsParser

    with pytest.raises(ResponseShapeError):
        AchieveFormsRowsParser()([{"integration": {"transformed": {}}}])


def _tribe_session(pages):
    """A session serving canned Tribe REST pages; records each request."""
    calls: list[tuple[str, dict]] = []

    def get(url, params, timeout):
        endpoint = url.rsplit("/", 1)[1]
        calls.append((endpoint, dict(params)))
        body = pages[endpoint][params["page"] - 1]
        return SimpleNamespace(json=lambda: body, raise_for_status=lambda: None)

    return SimpleNamespace(get=get), calls


def test_tribe_events_retriever_pages_every_venue_without_a_venue_param():
    # jkpg_si's venues are whole municipalities: it reads every event and picks
    # the routes from their descriptions itself.
    from waste_collection_schedule.service.TribeEvents import TribeEventsRetriever

    pages = {
        "events": [
            {"events": [{"id": 1}], "total_pages": 2},
            {"events": [{"id": 2}], "total_pages": 2},
        ]
    }
    session, calls = _tribe_session(pages)
    retriever = TribeEventsRetriever(base_url="https://example.si/", venue=None)
    responses = retriever(SimpleNamespace(params={}, session=session))

    assert [response.json()["events"] for response in responses] == [
        [{"id": 1}],
        [{"id": 2}],
    ]
    assert calls == [
        ("events", {"per_page": 50, "page": 1}),
        ("events", {"per_page": 50, "page": 2}),
    ]


def test_tribe_events_retriever_blames_the_venue_param_it_reads():
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
    )
    from waste_collection_schedule.service.TribeEvents import TribeEventsRetriever

    venues = {
        "venues": [
            {"id": 3, "venue": "Sondershausen &#8211; Tour 3"},
            {"id": 7, "venue": "Ebeleben"},
        ],
        "total_pages": 1,
    }
    session, calls = _tribe_session({"venues": [venues]})
    retriever = TribeEventsRetriever(base_url="https://example.de", venue="ort")
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as raised:
        retriever(SimpleNamespace(params={"ort": "Sondershausen"}, session=session))

    assert raised.value.argument == "ort"
    assert list(raised.value.suggestions) == ["Sondershausen – Tour 3"]
    assert [endpoint for endpoint, _ in calls] == ["venues"]


# Route descriptions as jkpg.si published them in December 2026, typos and all:
# (municipality, waste type, day, description).
_JKPG_ROUTES = (
    (
        "Dobrepolje",
        "Preostanek odpadkov",
        "2026-12-21",
        "Vsa naselje v občini razen Hočevja",
    ),
    ("Dobrepolje", "Preostanek odpadkov", "2026-12-22", "Naselje Hočevje"),
    (
        "Ivančna Gorica",
        "Mešana embalaža",
        "2026-12-21",
        "KS Ivančna Gorica, brez naselja Spodnja Draga",
    ),
    (
        "Ivančna Gorica",
        "Mešana embalaža",
        "2026-12-22",
        "KS Ambrus, KS Krka, KS Višnja Gora, KS Zagradec, KS Muljava- brez naselij; "
        "Bojavni Vrh, Velike in Male Kompolje, Sušica in Trebež",
    ),
    (
        "Ivančna Gorica",
        "Mešana embalaža",
        "2026-12-23",
        "Naselje Spodnja Draga, KS Dob, KS Sobrače, KS Temenica, KS Muljava – "
        "naselja; Bojani Vrh, Velike in Male Kompolje, Sušica in Trebež",
    ),
    (
        "Ivančna Gorica",
        "Biološki odpadki",
        "2026-12-21",
        "KS Dob, KS Šentvid, KS Stična, KS Metnaj, KS Muljava, KS Krka, KS Zagradec, "
        "KS Ambrus, KS Sobtače, KSTemenica, KS Višnja Gora – okolica, brez naselja "
        "Višnja Gora.",
    ),
    (
        "Ivančna Gorica",
        "Biološki odpadki",
        "2026-12-23",
        "KS Ivančna Gorica, KS Višnja Gora – naselja Višnja Gora",
    ),
    (
        "Grosuplje",
        "Mešana embalaža",
        "2026-12-21",
        "Grosuplje; območje severno od Adamičeve c. in zahodno od potoka "
        "Grosupeljščica ter naselje Brvace.",
    ),
    (
        "Grosuplje",
        "Mešana embalaža",
        "2026-12-22",
        "Grosuplje; območje južno od Adamičeve ceste, KS Polica – Mala Stara vas in "  # codespell:ignore vas
        "Velika Stara vas",  # codespell:ignore vas
    ),
    (
        "Grosuplje",
        "Mešana embalaža",
        "2026-12-23",
        "KS Grosuplje – okolica; Brezje, Hrastje, Gatina, Sp. Blato, Praproče , Sp. "
        "Duplice, Jerova vas, Perovo in naselje Grosuplje severno od Adamičeve ceste "  # codespell:ignore vas
        "in vzhodno od potoka Grosupeljščica",
    ),
    (
        "Grosuplje",
        "Mešana embalaža",
        "2026-12-23",
        "KS Spodnja Slivnica, KS Šmarje-Sap in KS Račna",
    ),
    (
        "Grosuplje",
        "Biološki odpadki",
        "2026-12-24",
        "Grosuplje; območje južno od Adamičeve c., Metelkovi, Kajuhovi, Valvazorjev "
        "dvor ter Preska, KS Šmarje-Sap; Mali Vrh in Veliki vrh, Tlake Zgornja "
        "Slivnica, KS Polica-naselje Dole, M. in V. Stara vas, KS Spodnja Slivnica, "  # codespell:ignore vas
        "KS Grosuplje; naselje Gatina, Sp. Blato, Praproče, Brezje pri Grosupljem, "
        "Sončni Dvori, KS Polica",
    ),
    (
        "Grosuplje",
        "Biološki odpadki",
        "2026-12-25",
        "KS Šmarje-Sap; Cikava, Paradišče, Sela pri Šmarju, KS Št.Jurij, KS Škocjan, "
        "KS Mlačevo, KS Žalna, KS Račna",
    ),
)


def _jkpg_events():
    events = [
        {
            "start_date": f"{day} 00:00:00",
            "title": f"{category} &#8211; Občina {municipality}",
            "description": f"<p>{text}</p>",
            "categories": [{"name": category}],
            "venue": {"venue": f"Občina {municipality}"},
        }
        for municipality, category, day, text in _JKPG_ROUTES
    ]
    # An event without a venue names its municipality only in the title.
    events[1]["venue"] = []
    return events


def _jkpg_days(municipality, settlement, **params):
    """The (day, waste type) rows SettlementRoutes keeps for a settlement."""
    from waste_collection_schedule.service.JkpgSi import SettlementRoutes

    source = SimpleNamespace(
        params={"municipality": municipality, "settlement": settlement, **params}
    )
    return {
        (day.isoformat(), category)
        for day, category in SettlementRoutes()(_jkpg_events(), source)
    }


def test_jkpg_si_keeps_the_most_specific_route_of_each_waste_type():
    # A route naming the settlement beats one listing its local community,
    # which beats one for the whole municipality; "brez"/"razen" leave
    # settlements out.
    assert _jkpg_days("Dobrepolje", "Hočevje") == {
        ("2026-12-22", "Preostanek odpadkov")
    }
    assert _jkpg_days("Dobrepolje", "Podpeč") == {("2026-12-21", "Preostanek odpadkov")}
    assert _jkpg_days("Ivančna Gorica", "Malo Hudo") == {
        ("2026-12-21", "Mešana embalaža"),
        ("2026-12-23", "Biološki odpadki"),
    }
    assert _jkpg_days("Ivančna Gorica", "Spodnja Draga") == {
        ("2026-12-23", "Mešana embalaža"),
        ("2026-12-23", "Biološki odpadki"),
    }
    assert _jkpg_days("Ivančna Gorica", "Mevce") == {
        ("2026-12-22", "Mešana embalaža"),
        ("2026-12-21", "Biološki odpadki"),
    }
    assert _jkpg_days("Ivančna Gorica", "Višnja Gora") == {
        ("2026-12-22", "Mešana embalaža"),
        ("2026-12-23", "Biološki odpadki"),
    }


def test_jkpg_si_reads_hand_typed_route_texts():
    # "Bojani Vrh"/"Bojavni Vrh" for Bojanji Vrh, a shared noun ("Velike in Male
    # Kompolje"), "KS Sobtače", "KSTemenica".
    for settlement in ("Bojanji Vrh", "Male Kompolje", "Sušica", "Sobrače", "Temenica"):
        assert _jkpg_days("Ivančna Gorica", settlement) == {
            ("2026-12-23", "Mešana embalaža"),
            ("2026-12-21", "Biološki odpadki"),
        }, settlement
    # Abbreviations ("Sp. Blato", "M. in V." for Mala and Velika); a first part
    # alone ("Mali Vrh", "Hrastje") names the settlement when no other shares it.
    assert _jkpg_days("Grosuplje", "Mala Stara vas") == {  # codespell:ignore vas
        ("2026-12-22", "Mešana embalaža"),
        ("2026-12-24", "Biološki odpadki"),
    }
    assert _jkpg_days("Grosuplje", "Spodnje Blato") == {
        ("2026-12-23", "Mešana embalaža"),
        ("2026-12-24", "Biološki odpadki"),
    }
    assert _jkpg_days("Grosuplje", "Mali Vrh pri Šmarju") == {
        ("2026-12-23", "Mešana embalaža"),
        ("2026-12-24", "Biološki odpadki"),
    }
    assert _jkpg_days("Grosuplje", "Hrastje pri Grosupljem") == {
        ("2026-12-23", "Mešana embalaža")
    }
    assert _jkpg_days("Grosuplje", "Brvace") == {("2026-12-21", "Mešana embalaža")}
    # The "c." of "Adamičeve c." is no abbreviation of Cikava.
    assert _jkpg_days("Grosuplje", "Cikava") == {
        ("2026-12-23", "Mešana embalaža"),
        ("2026-12-25", "Biološki odpadki"),
    }


def test_jkpg_si_include_and_exclude_pick_routes():
    from waste_collection_schedule.exceptions import (
        SourceArgumentException,
        SourceArgumentNotFound,
    )

    # Grosuplje town is split by streets: three packaging routes name it.
    with pytest.raises(SourceArgumentException) as split:
        _jkpg_days("Grosuplje", "Grosuplje")
    assert type(split.value) is SourceArgumentException
    assert split.value.argument == "include"
    south = {("2026-12-22", "Mešana embalaža"), ("2026-12-24", "Biološki odpadki")}
    assert _jkpg_days("Grosuplje", "Grosuplje", include="juzno od adamiceve") == south
    assert (
        _jkpg_days("Grosuplje", "Grosuplje", exclude=["severno od Adamičeve"]) == south
    )
    # No published bio waste route names Šmarje-Sap; include can still pick one.
    assert _jkpg_days("Grosuplje", "Šmarje-Sap") == {("2026-12-23", "Mešana embalaža")}
    assert _jkpg_days("Grosuplje", "Šmarje-Sap", include="Mali Vrh in Veliki vrh") == {
        ("2026-12-23", "Mešana embalaža"),
        ("2026-12-24", "Biološki odpadki"),
    }

    with pytest.raises(SourceArgumentNotFound) as unknown_phrase:
        _jkpg_days("Grosuplje", "Grosuplje", include="Adamičeve stavbe")
    assert unknown_phrase.value.argument == "include"
    with pytest.raises(SourceArgumentNotFound) as no_route:
        _jkpg_days("Grosuplje", "Velika Ilova Gora")
    assert no_route.value.argument == "settlement"


def test_jkpg_si_keeps_every_campaign_stop(caplog):
    # Hazardous waste and electronics come in campaigns: one afternoon, stops in
    # named settlements. Stops of one settlement on two days are no conflict, and
    # the regular collections stay; for a regular waste type they are one.
    import logging

    from waste_collection_schedule.exceptions import SourceArgumentException
    from waste_collection_schedule.service.JkpgSi import SettlementRoutes

    def stops(category):
        return [
            {
                "start_date": f"{day} 00:00:00",
                "title": f"{category} &#8211; Občina Dobrepolje",
                "description": f"<p>{text}</p>",
                "categories": [{"name": category}],
                "venue": {"venue": "Občina Dobrepolje"},
            }
            for day, text in (
                ("2027-01-15", "Hočevje, parkirišče pri gasilnem domu"),
                ("2027-01-16", "Hočevje, parkirišče pri šoli"),
            )
        ]

    source = SimpleNamespace(
        params={"municipality": "Dobrepolje", "settlement": "Hočevje"}
    )
    hazardous = "Nevarni odpadki iz gospodinjstev"
    with caplog.at_level(
        logging.WARNING, logger="waste_collection_schedule.service.JkpgSi"
    ):
        rows = SettlementRoutes()(_jkpg_events() + stops(hazardous), source)
        days = {(day.isoformat(), category) for day, category in rows}
    assert days == {
        ("2026-12-22", "Preostanek odpadkov"),
        ("2027-01-15", hazardous),
        ("2027-01-16", hazardous),
    }
    assert hazardous in caplog.text

    with pytest.raises(SourceArgumentException):
        list(SettlementRoutes()(_jkpg_events() + stops("Steklena embalaža"), source))


def test_jkpg_si_resolves_and_lists_settlements():
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service.JkpgSi import (
        SETTLEMENTS,
        resolve,
        settlement_choices,
    )

    assert resolve("Občina Grosuplje", "smarje sap") == (
        "Grosuplje",
        "Šmarje-Sap",
        "Šmarje - Sap",
    )
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as missing:
        resolve(" ", "Sušica")
    assert missing.value.argument == "municipality"
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as elsewhere:
        resolve("Dobrepolje", "Sušica")
    assert elsewhere.value.argument == "settlement"
    assert "Hočevje" in elsewhere.value.suggestions

    assert settlement_choices("municipality", {}) == [
        "Dobrepolje",
        "Grosuplje",
        "Ivančna Gorica",
    ]
    dobrepolje = settlement_choices("settlement", {"municipality": "Dobrepolje"})
    assert len(dobrepolje) == 24
    # Slovene alphabetical order: Č after C.
    assert dobrepolje[:4] == [
        "Bruhanja vas",  # codespell:ignore vas
        "Cesta",
        "Četež pri Strugah",
        "Hočevje",
    ]
    assert settlement_choices("settlement", {"municipality": "Ljubljana"}) == []
    # A settlement listed under two communities would silently lose one.
    for municipality, communities in SETTLEMENTS.items():
        names = [name for settlements in communities.values() for name in settlements]
        assert len(names) == len(set(names)), municipality
