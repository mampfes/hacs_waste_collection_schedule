"""GESPA S.p.A. (ex SERIT), Verona Nord, Italy.

GESPA publishes a dated yearly PDF calendar per municipality / zone
for the Verona Nord area (see ``service/Gespa.py``), linked from one
index page. The source resolves the configured calendar's link from
that index at every fetch, so it follows the index when next year's
calendars replace this year's; the booklet's final page already
carries the following January. Public holidays are already reflected
in the printed dates. Containers are put out the evening before
collection (the booklet prints 21:00-24:00).

Verified on 2026-12-22 against the live index: 76 PDFs, 82
municipality-zone listings (``doc/regions/gespaspa_it.yaml``), all
downloading and parsing into a full dated schedule.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, regions, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.preprocessors import Compose, Deduplicate
from waste_collection_schedule.service.Gespa import (
    BASE_URL,
    CALENDAR_NAMES,
    INDEX_URL,
    GespaBooklet,
    calendar_pattern,
)
from waste_collection_schedule.transformers import ICSTransformer


@final
class Source(BaseSource):
    TITLE = "GESPA S.p.A."
    DESCRIPTION = (
        "Waste collection schedule for the municipalities served by "
        "GESPA (ex SERIT) in Verona Nord, Italy."
    )
    URL = BASE_URL
    COUNTRY = "it"
    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@ElDany90"]

    TEST_CASES: ClassVar[dict] = {
        "Affi": {"calendar": "Affi"},
        "Fumane Zona A": {"calendar": "Fumane Zona A"},
        "Valeggio sul Mincio Zona B": {"calendar": "Valeggio sul Mincio Zona B"},
    }

    PARAMS = (dropdown("calendar", CALENDAR_NAMES, label="Calendar"),)

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.PLASTIC,
        wt.METAL,
        wt.GLASS,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your municipality and, where the calendar is split, "
            "your zone or user type, as listed on "
            "https://www.gespaspa.it/it/page/calendari. Put containers "
            "out the evening before collection, between 21:00 and 24:00."
        ),
        "it": (
            "Scegli il comune e, dove il calendario è diviso, la zona o "
            "il tipo di utenza, come indicato su "
            "https://www.gespaspa.it/it/page/calendari. Esporre i "
            "contenitori la sera precedente la raccolta, dalle 21:00 "
            "alle 24:00."
        ),
    }

    REGIONS = regions.from_yaml("gespaspa_it", calendar="calendar")

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            INDEX_URL,
            pick=retrievers.yearly_links(calendar_pattern),
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = parsers.EachResponse(
        parsers.PdfLayoutParser(min_fragments=500),
        then=GespaBooklet(),
    )
    preprocess = Compose(Deduplicate())
    transform = ICSTransformer(
        type_value_map={
            "SECCO": wt.GENERAL_WASTE,
            "UMIDO": wt.ORGANIC,
            "CARTA": wt.PAPER,
            "GR. UT. CARTA": wt.PAPER,
            "PLASTICA": wt.PLASTIC,
            "LATTINE": wt.METAL,
            "PLASTICA E LATTINE": [wt.PLASTIC, wt.METAL],
            "PLASTICA LATTINE": [wt.PLASTIC, wt.METAL],
            "VETRO": wt.GLASS,
            "VERDE": wt.GARDEN_WASTE,
            "INGOMBRANTI": wt.BULKY_WASTE,
        }
    )
