"""Real Luzern (real-luzern.ch), Switzerland.

Demonstrates: a two-step flow where the lookup page (keyed by municipality +
optional street id) is scraped for a tour id and its enabled waste-type
categories, which are then folded into the final ICS-download requests via
``FanOutRetriever``. One download is made for every year offered by the
download form. The category set varies per municipality.
"""

from typing import Any, ClassVar, final
from urllib.parse import urlencode

from bs4 import BeautifulSoup
from waste_collection_schedule import parsers, preprocessors
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.retrievers import FanOutRetriever, Lookup, Request
from waste_collection_schedule.transformers import ICSTransformer, label_cleaner

_API_URL = "https://real-luzern.ch/abfall/abfallkalender/"

# New fetcher uses different (longer) names; remapped to the original short
# names before mapping, so existing customisations / TEST_CASES keep working.
_OLD_WASTE_NAME = {
    "Kehrichtsammlung": "Kehricht",
    "Grüngutsammlung": "Grüngut",
    "Papiersammlung": "Papier",
    "Kartonsammlung": "Karton",
    "Alteisen/Metallsammlung": "Altmetall",
}


def _schedule_urls(lookup: Any, **_: Any) -> list[str]:
    soup = BeautifulSoup(lookup.text, features="html.parser")
    data_div = soup.select_one("div.abfk-calendar.abfk-colors")
    if not data_div:
        raise ValueError("No data found")

    tour_id = data_div.get("data-tourid")
    if not tour_id:
        raise ValueError("No tour id found")
    categories = data_div.get("data-categories")
    if not categories:
        raise ValueError("No categories found")

    params = {
        "abfk_calendar_download": "1",
        "calendar[tourId]": str(tour_id),
        "calendar[gemeinde]": "Luzern",
        "calendar[format]": "ics",
        **{
            f"calendar[{category}]": category for category in str(categories).split(",")
        },
    }

    years = dict.fromkeys(
        str(option.get("value"))
        for option in soup.select('select[name="calendar[year]"] option[value]')
        if option.get("value")
    )
    if not years:
        return [f"{_API_URL}?{urlencode(params)}"]
    return [
        f"{_API_URL}?{urlencode({**params, 'calendar[year]': year})}" for year in years
    ]


@final
class Source(BaseSource):
    TITLE = "Real Luzern"
    DESCRIPTION = "Source script for Real Luzern, Switzerland"
    URL = "https://www.real-luzern.ch"
    COUNTRY = "ch"

    TEST_CASES: ClassVar[dict] = {
        "Luzern - Heimatweg": {"municipality_id": 13, "street_id": 766},
        "Luzern - Pliatusblick": {"municipality_id": 13, "street_id": 936},
        "Emmen": {"municipality_id": 6},
    }

    PARAMS = (
        text_field("municipality_id", label="Municipality ID"),
        text_field("street_id", label="Street ID", optional=True),
    )

    RAISE_ON_EMPTY = True

    retrieve = FanOutRetriever(
        prepare=Lookup(
            lambda municipality_id, street_id=None, **_: (
                f"{_API_URL}?gemid={municipality_id}&strid={street_id}"
            ),
            pick=_schedule_urls,
        ),
        targets=lambda source, urls: urls,
        fetch=Request(lambda url, urls, **_: url),
    )
    parse = parsers.EachResponse(parsers.IcsParser())
    preprocess = preprocessors.Deduplicate()

    transform = ICSTransformer(
        type_value_map={
            "Kehricht": wt.GENERAL_WASTE,
            "Grüngut": wt.ORGANIC,
            "Papier": wt.PAPER,
            "Karton": wt.PAPER,
            "Altmetall": wt.RECYCLABLES,
        },
        clean=label_cleaner(remap=_OLD_WASTE_NAME),
    )
