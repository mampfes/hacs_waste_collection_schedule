"""Kaposvári Hulladékgazdálkodási Nonprofit Kft. (KHG; Kaposvár region, Hungary).

KHG serves about 120 settlements around Kaposvár in Somogy, Baranya and Tolna
county. The site menu links one page per year ("Kaposvár Régió 2027",
``/kaposvar-regio-2027``), and a year page links one PDF per settlement, named
by its file: ``Ág_Hulladéknaptár2026.pdf``,
``7191_Hőgyész_Hulladéknaptár2027.pdf`` (since 2027 with the postcode in
front). The year pages are read from the current year on, so next year's
calendar is picked up as soon as its page is in the menu.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Kaposvár itself is not in the regional list: the town has its own pages
(``/kaposvar-2027``) with a street table of weekdays instead of a calendar, and
is not supported.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import unquote, urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://www.khg.hu/"
_YEAR_PAGE = re.compile(r"/kaposvar-regio-(20\d\d)")
# "Ág_Hulladéknaptár2026.pdf", "7191_Hőgyész_Hulladéknaptár2027.pdf".
_CALENDAR = re.compile(
    r"/(?:\d{4}_)?([^/_]+)_Hullad[ée]knapt[áa]r[_-]?20\d\d\.pdf$", re.IGNORECASE
)


def _year_pages(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The regional year pages in the menu from this year on (else the newest)."""
    pages: dict[int, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _YEAR_PAGE.search(str(anchor["href"]))
        if match:
            url = urljoin(str(response.url), str(anchor["href"]))
            pages.setdefault(int(match[1]), url)
    if not pages:
        raise ValueError(f"no 'Kaposvár Régió' year page linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(pages) if year >= this_year] or [max(pages)]
    return [pages[year] for year in years]


def _calendar(response: Any, page: str, pages: list[str], **params: Any) -> str | None:
    """The settlement's PDF on one year page.

    A settlement missing from an older page only (it joined the region later)
    has no calendar for that year; missing from the newest page it is unknown.
    """
    found: dict[str, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _CALENDAR.search(unquote(str(anchor["href"])))
        if match:
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(match[1].strip(), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    try:
        return lookups.resolve(
            found,
            params.get("municipality"),
            argument="municipality",
            normalize=lookups.normalize_loose,
        )
    except SourceArgumentNotFoundWithSuggestions:
        if page == pages[-1]:
            raise
        return None


@final
class Source(BaseSource):
    TITLE = "Kaposvári Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = (
        "Source for Kaposvári Hulladékgazdálkodási Nonprofit Kft. (KHG) waste "
        "calendars: settlements of the Kaposvár region in Somogy, Baranya and "
        "Tolna county, Hungary."
    )
    URL = "https://www.khg.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    # Over HTTP/2 the server sends an Upgrade header, which curl rejects (error 92).
    HTTP_VERSION = "1.1"

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Ág": {"municipality": "Ág"},
        "Hőgyész": {"municipality": "hogyesz"},
        "Zselicszentpál": {"municipality": "Zselicszentpál"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Kaposvár (street table, not listed)": {"municipality": "Kaposvár"},
    }

    PARAMS = (municipality(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'Hulladékszállítási naptár' > "
            "'Kaposvár Régió' on https://www.khg.hu (accents optional, e.g. "
            "'Hőgyész'). The town of Kaposvár has a street table instead of a "
            "calendar and is not supported."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.khg.hu oldalon a "
            "„Hulladékszállítási naptár” > „Kaposvár Régió” alatt szerepel (az "
            "ékezetek elhagyhatók), például „Hőgyész”. Kaposvár városnak naptár "
            "helyett utcatáblázata van, ezért a forrás nem kezeli."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_year_pages),
        targets=lambda source, pages: pages,
        fetch=retrievers.Request(
            lambda page, pages, pdf, **_: pdf,
            before=(retrievers.Lookup(lambda page, pages, **_: page, pick=_calendar),),
            when=lambda page, pages, pdf, **_: pdf is not None,
        ),
    )
    parse = grid.GridCalendarParser(district=None)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
