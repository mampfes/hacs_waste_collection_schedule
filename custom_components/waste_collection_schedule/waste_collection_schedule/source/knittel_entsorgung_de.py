"""Knittel Entsorgung, Germany (Landkreis Neu-Ulm, Alb-Donau-Kreis, Leipheim)."""

from typing import ClassVar, final

from waste_collection_schedule import field_terms, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.regions import region
from waste_collection_schedule.service.KnittelCalendar import (
    RETRIEVE,
    KnittelCalendarParser,
    discover_choices,
)
from waste_collection_schedule.transformers import ICSTransformer

_MUNICIPALITIES = (
    "Allmendingen",
    "Altenstadt",
    "Altheim",
    "Balzheim",
    "Bellenberg",
    "Buch",
    "Dietenheim",
    "Ehingen",
    "Elchingen",
    "Emeringen",
    "Emerkingen",
    "Erbach",
    "Griesingen",
    "Grundsheim",
    "Hausen am Bussen",
    "Holzheim",
    "Hüttisheim",
    "Illerkirchberg",
    "Illerrieden",
    "Illertissen",
    "Kellmünz",
    "Lauterach",
    "Leipheim",
    "Munderkingen",
    "Nersingen",
    "Neu-Ulm",
    "Oberdischingen",
    "Obermarchtal",
    "Oberroth",
    "Oberstadion",
    "Öpfingen",
    "Osterberg",
    "Pfaffenhofen",
    "Rechtenstein",
    "Roggenburg",
    "Rottenacker",
    "Schelklingen",
    "Schnürpflingen",
    "Senden",
    "Staig",
    "Untermarchtal",
    "Unterroth",
    "Unterstadion",
    "Unterwachingen",
    "Vöhringen",
    "Weißenhorn",
)


@final
class Source(BaseSource):
    TITLE = "Knittel Entsorgung"
    DESCRIPTION = (
        "Source for Knittel Entsorgung collection calendars in the districts of "
        "Neu-Ulm and Alb-Donau and in Leipheim, Germany."
    )
    URL = "https://shop.knittel-entsorgung.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Bellenberg": {"gemeinde": "Bellenberg"},
        "Illertissen-Ost": {"gemeinde": "Illertissen", "gebiet": "Illertissen-Ost"},
        "Elchingen Thalfingen gerade Wochen": {
            "gemeinde": "Elchingen",
            "gebiet": "Thalfingen",
            "tour": "gerade",
        },
        "Staig": {"gemeinde": "Staig"},
    }

    PARAMS = (
        cascading_select(
            ("gemeinde", field_terms.MUNICIPALITY),
            ("gebiet", field_terms.DISTRICT),
            ("tour", "Residual waste tour"),
        ),
    )

    REGIONS = tuple(region(name, gemeinde=name) for name in _MUNICIPALITIES)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Open the current calendar on https://shop.knittel-entsorgung.de and "
            "enter the municipality (`Gemeinde`) as listed there, for example "
            "`Bellenberg`. Where the municipality has several collection areas "
            "(`Abfuhrgebiet`), also enter the area, for example "
            "`Illertissen-Ost`. Where residual waste is collected in two tours "
            "(Elchingen), set `tour` to `gerade` (even calendar weeks) or "
            "`ungerade` (odd calendar weeks)."
        ),
        "de": (
            "Öffnen Sie den aktuellen Kalender auf "
            "https://shop.knittel-entsorgung.de und geben Sie die Gemeinde so an, "
            "wie sie dort aufgeführt ist, zum Beispiel `Bellenberg`. Hat die "
            "Gemeinde mehrere Abfuhrgebiete, geben Sie zusätzlich das Gebiet an, "
            "zum Beispiel `Illertissen-Ost`. Wird der Restmüll in zwei Touren "
            "abgeholt (Elchingen), setzen Sie `tour` auf `gerade` oder "
            "`ungerade` (Kalenderwochen)."
        ),
    }

    retrieve = RETRIEVE
    parse = parsers.EachResponse(KnittelCalendarParser(), skip_failures_from=1)
    transform = ICSTransformer(
        type_value_map={
            "RM": wt.GENERAL_WASTE,
            "BIO": wt.ORGANIC,
            "PT": wt.PAPER,
            "GS": wt.RECYCLABLES,
            "GT": wt.RECYCLABLES,
        }
    )

    @classmethod
    def get_choices(
        cls, field: str, selections: dict
    ) -> list[str] | list[tuple[str, str]]:
        return discover_choices(field, selections)
