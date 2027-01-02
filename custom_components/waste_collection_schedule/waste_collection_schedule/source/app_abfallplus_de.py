from typing import ClassVar, final

from waste_collection_schedule import field_terms
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select, text_field
from waste_collection_schedule.regions import Region, region
from waste_collection_schedule.service.AppAbfallplusDe import (
    SUPPORTED_SERVICES,
    AppAbfallplusParser,
    AppAbfallplusRetriever,
    discover_choices,
)
from waste_collection_schedule.transformers import (
    JsonTransformer,
    german_bin_label_cleaner,
)

# Declarative source over the "Apps by Abfall+" platform. The whole live wizard
# (token, Bundesland -> Landkreis -> Kommune -> Bezirk -> Straße -> Hausnummer
# cascade, validate, struktur download) and the XML interpretation live in the
# service as AppAbfallplusRetriever + AppAbfallplusParser, so this source only
# declares the pipeline. The transformer maps each German category name onto a
# canonical WasteType via the shared multilingual vocabulary.
#
# There is no static region registry on this platform: regions are discovered
# live. The config cascade is expressed with config_params.cascading_select;
# get_choices(field, selections) delegates to the service's discover_choices,
# which replays the same wizard to list one level's options. The provider
# registry below (which app id serves which area, collected offline) drives the
# discoverable README / sources.json listings only; it pre-fills the app id, and
# the rest of the cascade is resolved live.

# Bonn (de.k4systems.bonnorange). The app returns "Gelbe Großbehälter" and
# "Graue Großbehälter" for every address compared so far, whether or not the
# household has such containers. They must not be merged into the regular yellow
# and residual types, or households without them get wrong dates, so each gets
# its own source-mapped type (auto_resolve=False: resolve() never returns them).
_GELBE_GROSSBEHAELTER = wt.WasteType(
    id="app_abfallplus_de:gelbe_grossbehaelter",
    icon=wt.RECYCLABLES.icon,
    color=wt.RECYCLABLES.color,
    names={"en": "Yellow large containers", "de": "Gelbe Großbehälter"},
    auto_resolve=False,
)
_GRAUE_GROSSBEHAELTER = wt.WasteType(
    id="app_abfallplus_de:graue_grossbehaelter",
    icon=wt.GENERAL_WASTE.icon,
    color=wt.GENERAL_WASTE.color,
    names={"en": "Grey large containers", "de": "Graue Großbehälter"},
    auto_resolve=False,
)

# Bonn labels; every one also comes as "<label> (verlegt)" (rescheduled
# pickup), which is the same stream and so maps to the same type.
_BONN_TYPES = {
    "Bioabfallbehälter": wt.ORGANIC,
    "Papierbehälter": wt.PAPER,
    "Restabfallbehälter": wt.GENERAL_WASTE,
    "Gelbe Behälter": wt.RECYCLABLES,
    "Gelbe Großbehälter": _GELBE_GROSSBEHAELTER,
    "Graue Großbehälter": _GRAUE_GROSSBEHAELTER,
    "Sperrmüll": wt.BULKY_WASTE,
    "Weihnachtsbäume": wt.GARDEN_WASTE,
}
_BONN_TYPE_MAP = {
    label + suffix: waste_type
    for label, waste_type in _BONN_TYPES.items()
    for suffix in ("", " (verlegt)")
}

_TYPE_VALUE_MAP: dict = {
    "Schad- und Problemstoffannahme": wt.HAZARDOUS,
    "Gewerbetour 14-täglich -": wt.GENERAL_WASTE,
    "Gewerbetour wöchentlich -": wt.GENERAL_WASTE,
    # AVR Kommunal (Rhein-Neckar-Kreis); see abfall_io for the same bins.
    "Glasbox": wt.GLASS,
    "Grüne Tonne plus": wt.RECYCLABLES,
    "Rest-/Biomüll": [wt.GENERAL_WASTE, wt.ORGANIC],
    "Sperrmüll + Altholz": wt.BULKY_WASTE,
    "Sperrmüll und Möbelholz": wt.BULKY_WASTE,
    "Alttextilien + Schuhe": wt.TEXTILES,
    # Altkreis Göttingen: a seasonal bin, on two season lengths.
    "Saison-Komposttonne bis Okt.": wt.ORGANIC,
    "Saisonkomposttonne bis Nov.": wt.ORGANIC,
    # Opening days of the green-waste site, not a collection.
    "Grünschnittplatz -": None,
    "Weihnachtsbaumsammlung - Sammlung vom Sammelplatz": wt.GARDEN_WASTE,
    **_BONN_TYPE_MAP,
}


_BASE_CLEAN = german_bin_label_cleaner(_TYPE_VALUE_MAP)

# Some Abfall+ feeds (e.g. Leverkusen/AVEA) append a district name after
# "Grünschnittsammlung" or "Schadstoffmobil" (optionally ending in " - ").
# Normalize those prefixes so the shared vocabulary classifies them while
# carry_raw_label=True keeps the full district label visible.
_PREFIX_LABELS = (
    "Grünschnittsammlung",
    "Schadstoffmobil",
)


def _clean_label(label: str) -> str:
    cleaned = _BASE_CLEAN(label)
    if cleaned != label:
        return cleaned
    stripped = label.strip()
    lowered = stripped.lower()
    for prefix in _PREFIX_LABELS:
        if lowered.startswith(prefix.lower() + " "):
            return prefix
    return cleaned


@final
class Source(BaseSource):
    TITLE = "Apps by Abfall+"
    DESCRIPTION = "Source for Apps by Abfall+."
    URL = "https://www.abfallplus.de/"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    # The transformer resolves each app's open-ended German labels through the shared
    # multilingual vocabulary, so any canonical type may appear.
    # The platform's provider labels are open-ended; these are the canonical
    # types the shared vocabulary resolves. Anything else is preserved verbatim.
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
        wt.BULKY_WASTE,
        wt.GLASS,
        wt.TEXTILES,
        _GELBE_GROSSBEHAELTER,
        _GRAUE_GROSSBEHAELTER,
    ]

    TEST_CASES: ClassVar[dict] = {
        "de.k4systems.abfallappfds Horb am Neckar Marktplatz 1": {
            "app_id": "de.k4systems.abfallappfds",
            "city": "Horb am Neckar",
            "strasse": "Marktplatz",
            "hnr": 1,
        },
        "de.k4systems.abfallappnf Ahrenviöl alle Straßen": {
            "app_id": "de.k4systems.abfallappnf",
            "city": "Ahrenviöl",
            "strasse": "Alle Straßen",
        },
        "de.albagroup.app Braunschweig Hauptstraße 7A  ": {
            "app_id": "de.albagroup.app",
            "city": "Braunschweig",
            "strasse": "Hauptstraße",
            "hnr": "7A",
        },
        "de.k4systems.bonnorange Auf dem Hügel": {
            "app_id": "de.k4systems.bonnorange",
            "city": "A",  # First letter of street required
            "strasse": "Auf dem Hügel",
            "hnr": 6,
        },
        "de.ucom.abfallavr Brühl Habichtstr. 4A": {
            "app_id": "de.ucom.abfallavr",
            "strasse": "Habichtstr.",
            "hnr": "4A",
            "city": "Brühl",
        },
        "de.k4systems.abfallappwug Bergen hauptstr. 1": {
            "app_id": "de.k4systems.abfallappwug",
            "strasse": "Alle Straßen",
            "city": "Bergen",
        },
        "de.k4systems.abfallappcux Wurster Nordseeküste Aakweg Alle Hausnummern": {
            "app_id": "de.k4systems.abfallappcux",
            "strasse": "Aakweg",
            "hnr": "Alle Hausnummern",
            "city": "Wurster Nordseeküste",
        },
        "de.abfallwecker Mutzschen, Am Lindigt 1": {
            "app_id": "de.abfallwecker",
            "city": "Dahlen",
            "strasse": "Hauptstraße",
            "hnr": 2,
            "bundesland": "Sachsen",
            "landkreis": "Landkreis Nordsachsen",
        },
        "de.k4systems.leipziglk Brandis Brandis": {
            "app_id": "de.k4systems.leipziglk",
            "city": "Brandis",
            "bezirk": "Brandis",
        },
        "de.k4systems.leipziglk Machern Machern": {
            "app_id": "de.k4systems.leipziglk",
            "city": "Machern",
            "bezirk": "Machern",
            "strasse": "alle Straßen",
        },
        "de.k4systems.lkgoettingen, Abfallwirtschaft Altkreis Göttingen,  Adelebsen, Alle Straßen": {
            "app_id": "de.k4systems.lkgoettingen",
            "landkreis": "Abfallwirtschaft Altkreis Göttingen",
            "city": "Adelebsen",
            "strasse": "Alle Straßen",
            "bezirk": "Adelebsen",
        },
    }

    PARAMS = (
        text_field("app_id", "App ID"),
        cascading_select(
            ("bundesland", field_terms.STATE),
            ("landkreis", field_terms.COUNTY),
            ("city", field_terms.MUNICIPALITY),
            ("bezirk", field_terms.DISTRICT),
            ("strasse", field_terms.STREET),
            ("hnr", field_terms.HOUSE_NUMBER),
        ),
    )

    retrieve = AppAbfallplusRetriever()
    parse = AppAbfallplusParser()
    transform = JsonTransformer(
        date_key="date",
        type_key="category",
        type_value_map=_TYPE_VALUE_MAP,
        clean=_clean_label,
        carry_raw_label=True,
    )
    # An address lists every rhythm and size of a bin, often on the same day.
    IGNORE_DUPLICATES_DEFAULT = True

    @staticmethod
    def REGIONS() -> list[Region]:
        regions: list[Region] = []
        for app_id, services in SUPPORTED_SERVICES.items():
            for service in services:
                regions.append(region(service, app_id=app_id, city=service))
        return regions

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[tuple[str, str]]:
        """Options for one cascade level given the levels chosen so far.

        Implements config_params.cascading_select. Delegates to the service's
        live discovery, which walks the AbfallPlus wizard for the given app id.
        """
        app_id = selections.get("app_id")
        if not app_id:
            return []
        return discover_choices(str(app_id), field, selections)
