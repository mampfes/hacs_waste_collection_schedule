from typing import ClassVar, final

from waste_collection_schedule import regions
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    text_field,
)
from waste_collection_schedule.service.AbfallnaviDe import (
    AbfallnaviParser,
    AbfallnaviRetriever,
)
from waste_collection_schedule.transformers import (
    ICSTransformer,
    german_bin_label_cleaner,
)

# Local labels the shared vocabulary does not alias. Rhythm and container size
# ("Restabfall 2wö 1100") are dropped by german_bin_label_cleaner instead.
_TYPE_VALUE_MAP = {
    # Pinneberg tells its 4-weekly rounds apart by a colour.
    "Restabfall 4wö Grün": wt.GENERAL_WASTE,
    "Restabfall 4wö Lila": wt.GENERAL_WASTE,
    "Restabfall 4wö Orange": wt.GENERAL_WASTE,
    "Rest-MGB": wt.GENERAL_WASTE,
    "Grünabfallsammlung mit Containern": wt.GARDEN_WASTE,
    "Grünschnitt (angemeldet)": wt.GARDEN_WASTE,
    "Strauchschnitt (angemeldet)": wt.GARDEN_WASTE,
    "Strauchwerk (gebündelt)": wt.GARDEN_WASTE,
    "Strauchwerkbündel/Säcke": wt.GARDEN_WASTE,
    "Tannenbaum (Sammelstellen im Ort)": wt.GARDEN_WASTE,
    "mobile Sammelstation für Grünabfall": wt.GARDEN_WASTE,
    "Elektrogroßgeräte": wt.ELECTRONICS,
    "Schadstoff EWF-Betriebsgelände": wt.HAZARDOUS,
    "Schadstoff Kerweplatz Eppstein": wt.HAZARDOUS,
    "Schadstoff Kerweplatz Flomersheim": wt.HAZARDOUS,
    "Schadstoff Kerweplatz Mörsch": wt.HAZARDOUS,
    "Schadstoff Kerweplatz Studernheim": wt.HAZARDOUS,
    "Schadstoffmobil Außenbezirke": wt.HAZARDOUS,
    "Schadstoffmobil Wochenmarkt": wt.HAZARDOUS,
    "Schadstoffmobil in Ihrer Nähe": wt.HAZARDOUS,
    "Schadstoffsammlung (bitte wählen)": wt.HAZARDOUS,
    # Litter-picking days and opening hours, not collections.
    "Aktion saubere Stadt": None,  # codespell:ignore aktion
    "Stadtputz": None,
    "Wertstoffhof geöffnet": None,
}

# Waste-type names come back as open-ended German fraktion strings that vary by
# municipality, so this source declares NO per-source type map: the shared
# multilingual resolver (waste_types.resolve) classifies the standard German
# labels, and anything it doesn't recognise is preserved verbatim rather than
# collapsed to OTHER.


@final
class Source(BaseSource):
    TITLE = "AbfallNavi (RegioIT.de)"
    DESCRIPTION = (
        "Source for AbfallNavi waste collection. "
        "AbfallNavi is a brand name of regioit.de."
    )
    URL = "https://www.regioit.de"
    COUNTRY = "de"
    WASTE_TYPES: ClassVar[list] = [
        wt.ELECTRONICS,
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.HAZARDOUS,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    # One structure (regioit.de AbfallNavi) covering many municipalities; the
    # full list is derived from the source's own provider registry at load time.
    REGIONS = regions.from_yaml("abfallnavi_de", service="service_id")

    TEST_CASES: ClassVar[dict] = {
        "Aachen, Abteiplatz 7": {
            "service": "aachen",
            "ort": "Aachen",
            "strasse": "Abteiplatz",
            "hausnummer": "7",
        },
        "Lindlar, Aggerweg": {
            "service": "bav",
            "ort": "Lindlar",
            "strasse": "Aggerweg",
        },
        "Overath, Hauptstraße": {
            "service": "bav",
            "ort": "Overath",
            "strasse": "Hauptstraße",
        },
        "Roetgen, Am Sportplatz 2": {
            "service": "zew2",
            "ort": "Roetgen",
            "strasse": "Am Sportplatz",
            "hausnummer": "2",
        },
        "nds Norderstedt Adenauerplatz": {
            "service": "nds",
            "ort": "Norderstedt",
            "strasse": "Distelweg",
        },
        "nds Norderstedt Friedrichsgaber Weg (house number range as street)": {
            "service": "nds",
            "ort": "Norderstedt",
            "strasse": "Friedrichsgaber Weg 1 - 57",
        },
        "una Bergkamen, Agnes-Miegel-Str.": {
            "service": "unna",
            "ort": "Bergkamen",
            "strasse": "Agnes-Miegel-Str.",
        },
        "Pinneberg Kummerfeld, Dorfstraße": {
            "service": "pi",
            "ort": "Kummerfeld",
            "strasse": "Dorfstraße",
        },
        "Cuxhaven": {
            "service": "cux",
            "ort": "Cuxhaven",
            "strasse": "Zur Holter Höhe",
        },
        "frankenthal, Am Martinspfad": {
            "service": "frankenthal",
            "ort": "Frankenthal",
            "strasse": "Am Martinspfad",
        },
        "Solingen, Katternberger Straße 95 (street split by district)": {
            "service": "solingen",
            "ort": "Solingen",
            "strasse": "Katternberger Straße",
            "hausnummer": "95",
        },
        "Mannheim, A 1": {
            "service": "mannheim",
            "ort": "Mannheim",
            "strasse": "A 1",
            "hausnummer": "1",
        },
    }

    PARAMS = (
        text_field("service", "Service"),
        text_field("ort", "Ort"),
        text_field("strasse", "Straße", optional=True),
        text_field("hausnummer", "Hausnummer", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Pick the 'service' id for your region from the source's list of "
            "municipalities, then enter your town ('ort'), and where required "
            "the street ('strasse') and house number ('hausnummer')."
        ),
        "de": (
            "Wählen Sie die 'service'-Kennung Ihrer Region aus der Liste der "
            "Kommunen, geben Sie dann Ihren Ort an und, falls erforderlich, "
            "die Straße ('strasse') und Hausnummer ('hausnummer')."
        ),
    }

    retrieve = AbfallnaviRetriever(
        service="service",
        city="ort",
        street="strasse",
        house_number="hausnummer",
    )
    parse = AbfallnaviParser()
    transform = ICSTransformer(
        type_value_map=_TYPE_VALUE_MAP,
        clean=german_bin_label_cleaner(_TYPE_VALUE_MAP),
        carry_raw_label=True,
    )
    # A street lists every rhythm and size of a bin, often on the same day.
    IGNORE_DUPLICATES_DEFAULT = True

    def __init__(
        self,
        service: str,
        ort: str,
        strasse: str | None = None,
        hausnummer: str | int | None = None,
    ):
        super().__init__(
            service=service,
            ort=ort,
            strasse=strasse,
            hausnummer=(str(hausnummer) if isinstance(hausnummer, int) else hausnummer),
        )
