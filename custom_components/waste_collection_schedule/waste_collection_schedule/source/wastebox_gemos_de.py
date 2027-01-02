from typing import ClassVar, final

from waste_collection_schedule import field_terms, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    cascading_select,
    dropdown,
    text_field,
)
from waste_collection_schedule.regions import region
from waste_collection_schedule.service.GemosWasteBox import address_choices, retriever
from waste_collection_schedule.transformers import (
    ICSTransformer,
    german_bin_label_cleaner,
)

_TYPES = {
    "Restabfall 40 l bis 240 l": wt.GENERAL_WASTE,
    "Restabfallbehälter": wt.GENERAL_WASTE,
    "Restabfallsammlung": wt.GENERAL_WASTE,
    # The shared label cleaner does not strip "1x" / "2x" rhythms (Schwerin).
    "Restabfall 1x wöchentlich": wt.GENERAL_WASTE,
    "Restabfall 2x wöchentlich": wt.GENERAL_WASTE,
    "Hausmülltonne Alle Tonnen": wt.GENERAL_WASTE,
    "Hausmülltonne 60 l bis 120 l": wt.GENERAL_WASTE,
    "Hausmülltonne 240 l bis 1.100 l": wt.GENERAL_WASTE,
    "Gelbe Tonne Alle Tonnen": wt.RECYCLABLES,
    "Gelber Container": wt.RECYCLABLES,
    "Leichtverpackung": wt.RECYCLABLES,
    "Altpapier und Pappe": wt.PAPER,
    "Papiercontainer": wt.PAPER,
    "Abfuhr Biotonne": wt.ORGANIC,
    "Grünabfallsammlung": wt.GARDEN_WASTE,
    "EAW Grünabfallsack": wt.GARDEN_WASTE,
    "Grünabfall Big Bag": wt.GARDEN_WASTE,
    "Weihnachtsbaumabholung": wt.GARDEN_WASTE,
    # Bin cleaning: the bin has to be put out, but no waste stream is collected.
    "Biotonnenreinigung": wt.OTHER,
    "Biotonnen-Reinigung": wt.OTHER,
    "Reinigung Biotonne": wt.OTHER,
    # Fee payment reminders, not collections.
    "Abfallgebühren Jahreszahlung": None,
    "Abfallgebühren Quartalszahlung": None,
}


@final
class Source(BaseSource):
    TITLE = "GeMoS WasteBox"
    DESCRIPTION = "Source for waste calendars published with GeMoS WasteBox."
    URL = "https://www.gemos-management.de"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@dMopp"]

    TEST_CASES: ClassVar[dict] = {
        "APM Altbensdorf": {"provider": "apm", "city": "Altbensdorf"},
        "ABIKW Trueben": {"provider": "abikw", "city": "Trüben"},
        "ALP Alt Brenz": {"provider": "lwl", "city": "Alt Brenz"},
        "SDS Ahornstrasse 3": {
            "provider": "sds",
            "street": "Ahornstraße",
            "house_number": "3",
        },
        "EAW Sangerhausen Markt": {
            "provider": "eaw",
            "city": "Sangerhausen",
            "street": "Markt",
        },
        "EAW Helbra 4-weekly": {
            "provider": "eaw",
            "city": "Helbra",
            "rhythm": "4-wöchentlich",
        },
    }
    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown town": {"provider": "apm", "city": "Nirgendwo"},
    }

    REGIONS: ClassVar[list] = [
        region(
            "Abfallwirtschaft Potsdam-Mittelmark (WasteBox)",
            url="https://www.apm-niemegk.de",
            provider="apm",
        ),
        region(
            "Landkreis Anhalt-Bitterfeld (WasteBox)",
            url="https://www.abikw.de",
            provider="abikw",
        ),
        region(
            "Abfallwirtschaft Ludwigslust-Parchim (WasteBox)",
            url="https://alp-lup.de",
            provider="lwl",
        ),
        region(
            "SDS Schwerin (WasteBox)",
            url="https://www.sds-schwerin.de",
            provider="sds",
        ),
        region(
            "Landkreis Mansfeld-Südharz (WasteBox)",
            url="https://www.abfallwirtschaft-msh.de",
            provider="eaw",
        ),
    ]

    PARAMS = (
        dropdown(
            "provider",
            [
                ("Anhaltisch-Bitterfelder Kreiswerke (ABIKW)", "abikw"),
                ("APM Potsdam-Mittelmark", "apm"),
                ("EAW Mansfeld-Südharz", "eaw"),
                ("Abfallwirtschaft Ludwigslust-Parchim", "lwl"),
                ("SDS Schwerin", "sds"),
            ],
            label=field_terms.SERVICE_PROVIDER,
        ),
        cascading_select(
            ("city", field_terms.CITY),
            ("street", field_terms.STREET),
            ("house_number", field_terms.HOUSE_NUMBER),
        ),
        text_field("rhythm", term=field_terms.COLLECTION_RHYTHM, optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your town, and your street or house number if the provider "
            "asks for them. Names are those shown on the provider's WasteBox "
            "page (Schwerin starts with the street and has no town). Leave "
            "the collection frequency empty to get all rhythms, routes and bin "
            "sizes offered for your address; name yours (e.g. "
            "'4-wöchentlich') to keep only those, separating several with "
            "commas. Bins you do not have, such as "
            "1.100 l containers, can be hidden afterwards in the integration "
            "options under Waste types > Advanced rule selection."
        ),
        "de": (
            "Wählen Sie Ihren Ort und, falls abgefragt, Straße oder Hausnummer. "
            "Es gelten die Namen der WasteBox-Seite Ihres Anbieters (Schwerin "
            "beginnt mit der Straße und hat keinen Ort). Lassen Sie den "
            "Abfuhrrhythmus leer, um alle für Ihre Adresse angebotenen "
            "Rhythmen, Touren und Behältergrößen zu erhalten; mit der Angabe "
            "Ihres Rhythmus (z. B. '4-wöchentlich', mehrere mit ',' getrennt) "
            "bleiben nur diese. Behälter, die Sie nicht haben, etwa "
            "1.100-l-Container, blenden Sie danach in den Optionen der "
            "Integration unter Abfallarten > Erweiterte Regelauswahl aus."
        ),
    }

    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.PAPER,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
        wt.OTHER,
    ]

    # The same stream in two rhythms or bin sizes often falls on one day.
    IGNORE_DUPLICATES_DEFAULT = True

    retrieve = retriever()
    parse = parsers.EachResponse(parsers.IcsParser())
    transform = ICSTransformer(
        type_value_map=_TYPES,
        clean=german_bin_label_cleaner(_TYPES),
        carry_raw_label=True,
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[str]:
        """Town, street and house number dropdowns for the config flow."""
        return list(address_choices(field, selections))
