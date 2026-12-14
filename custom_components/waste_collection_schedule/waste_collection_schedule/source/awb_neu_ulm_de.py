"""Abfallwirtschaftsbetrieb des Landkreises Neu-Ulm (AWB), Germany.

The AWB publishes one yearly PDF calendar per municipality on
https://www.awb-neu-ulm.de/abfuhrtermine: a column per month, a row per day,
the collections drawn as small coloured bins beside the day (grey residual
waste, brown organic waste, yellow packaging, blue paper). A municipality
divided into collection districts (Illertissen, Weißenhorn, Buch, Pfaffenhofen
a. d. Roth) gets one bin per district, the district's number printed inside
it; the calendar's header lists the streets and villages of each district.

The calendar week printed at the end of each Monday row reads like a day
number and sits close to the next month's days, so the months are taken from
the order of the day columns rather than from the headings above them; the
printed weekdays check every date.
"""

from typing import ClassVar, final

from waste_collection_schedule import config_params, lookups, recurrence, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.field_terms import as_text
from waste_collection_schedule.regions import region
from waste_collection_schedule.service.PdfMarkerCalendar import (
    Marker,
    MarkerCalendarParser,
)
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://www.awb-neu-ulm.de"
_INDEX_URL = f"{_URL}/abfuhrtermine"

GENERAL = "Restmüll"
ORGANIC = "Biotonne"
PACKAGING = "Gelbe Tonne"
PAPER = "Papiertonne"

# The body of a bin; its lid and handle are separate, smaller shapes.
_BIN = {"width": (6.0, 10.0), "height": (5.0, 9.0)}

_MUNICIPALITIES = (
    "Altenstadt",
    "Buch",
    "Holzheim",
    "Illertissen",
    "Kellmünz a. d. Iller",
    "Oberroth",
    "Osterberg",
    "Pfaffenhofen a. d. Roth",
    "Roggenburg",
    "Unterroth",
    "Weißenhorn",
)


@final
class Source(BaseSource):
    TITLE = "AWB Landkreis Neu-Ulm"
    DESCRIPTION = (
        "Source for the Abfallwirtschaftsbetrieb des Landkreises Neu-Ulm "
        "collection calendars, Germany."
    )
    URL = _URL
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.PAPER,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Illertissen Bezirk 1": {"gemeinde": "Illertissen", "bezirk": 1},
        "Weißenhorn Bezirk 7": {"gemeinde": "Weißenhorn", "bezirk": "7"},
        "Buch Bezirk 2": {"gemeinde": "Buch", "bezirk": "2"},
        "Kellmünz a. d. Iller": {"gemeinde": "Kellmünz a. d. Iller"},
    }

    PARAMS = (
        config_params.municipality("gemeinde"),
        config_params.text_field(
            "bezirk", "Collection district (Bezirk)", optional=True, coerce=as_text
        ),
    )

    REGIONS = tuple(region(name, gemeinde=name) for name in _MUNICIPALITIES)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter your municipality as listed on "
            "https://www.awb-neu-ulm.de/abfuhrtermine, for example `Illertissen` "
            "or `Kellmünz a. d. Iller`. Illertissen, Weißenhorn, Buch and "
            "Pfaffenhofen a. d. Roth are divided into collection districts: "
            "open your municipality's calendar, look up your street or village "
            "in its header and enter the number of its `Bezirk`, for example "
            "`1`. Leave the district empty for the other municipalities. Only "
            "the municipalities listed on that page are covered; the city of "
            "Neu-Ulm has its own source, `neu_ulm_de`."
        ),
        "de": (
            "Geben Sie Ihre Gemeinde so an, wie sie auf "
            "https://www.awb-neu-ulm.de/abfuhrtermine aufgeführt ist, zum "
            "Beispiel `Illertissen` oder `Kellmünz a. d. Iller`. Illertissen, "
            "Weißenhorn, Buch und Pfaffenhofen a. d. Roth sind in Abfuhrbezirke "
            "eingeteilt: Öffnen Sie den Kalender Ihrer Gemeinde, suchen Sie Ihre "
            "Straße oder Ihren Ortsteil im Kopf des Kalenders und geben Sie die "
            "Nummer des Bezirks an, zum Beispiel `1`. Bei den übrigen Gemeinden "
            "bleibt der Bezirk leer. Unterstützt werden nur die auf dieser Seite "
            "aufgeführten Gemeinden; für die Stadt Neu-Ulm gibt es die eigene "
            "Quelle `neu_ulm_de`."
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                _INDEX_URL,
                # The footer links further PDFs (privacy notice, legal notes).
                pick=lookups.link_pick("gemeinde", selector="main a[href]"),
            ),
        ),
        url=lambda pdf_url, **_: pdf_url,
        timeout=60,
    )
    parse = MarkerCalendarParser(
        [
            Marker(GENERAL, (0.0, 0.0, 0.0, 0.25), **_BIN),
            Marker(ORGANIC, (0.12, 0.36, 0.72, 0.2), **_BIN),
            Marker(PACKAGING, (0.05, 0.0, 0.7, 0.0), **_BIN),
            Marker(PAPER, (0.525, 0.175, 0.0, 0.0), **_BIN),
        ],
        placement="row",
        year_pattern=r"Abfallkalender\s.*?(20\d{2})",
        weekdays=[
            name.upper() for name in recurrence.weekday_names("de", abbreviated=True)
        ],
        read_headings=False,
        # Seven districts fill the row up to the calendar week at its end.
        row_reach=120,
        symbol_text="bezirk",
    )
    transform = ICSTransformer(
        type_value_map={
            GENERAL: wt.GENERAL_WASTE,
            ORGANIC: wt.ORGANIC,
            PACKAGING: wt.RECYCLABLES,
            PAPER: wt.PAPER,
        }
    )
