"""Inno-Szolnok Nonprofit Kft. (Kunszentmárton, Hungary).

Inno-Szolnok serves 14 settlements of the Tiszazug around Kunszentmárton and
Tiszaföldvár in Jász-Nagykun-Szolnok and Bács-Kiskun county. The site menu
links one page per year ("Hulladéknaptár 2027",
``hulladeknaptar-2027.html``), and a year page links one PDF per settlement.
Every link reads "Megtekintés", so the settlement is taken from the file name:
``hulladek2027/5462_Cibakháza_Hulladéknaptár2027.pdf``. The year pages are
read from the current year on, so next year's calendar is picked up as soon
as its page is in the menu.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
In Tiszaföldvár and Kunszentmárton the mixed-waste day depends on the street.
The optional ``street`` parameter, the name as printed in the calendar's street
list, adds that street's mixed-waste dates. A calendar without a readable list
(the 2026 ones) gives no mixed-waste dates for these two towns.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import unquote, urljoin

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://www.inno-szolnok.hu/"
# "hulladeknaptar-2027.html" (not the older "hulladeknaptar-2025-i-felev.html").
_YEAR_PAGE = re.compile(r"hulladeknaptar-(20\d\d)\.html$", re.IGNORECASE)
# "hulladek2027/5462_Cibakháza_Hulladéknaptár2027.pdf".
_CALENDAR = re.compile(
    r"/(?:\d{4}_)?([^/_]+)_Hullad[ée]knapt[áa]r[_-]?20\d\d[^/]*\.pdf$", re.IGNORECASE
)


def _year_pages(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The year pages in the menu from this year on (else the newest)."""
    pages: dict[int, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _YEAR_PAGE.search(str(anchor["href"]))
        if match:
            url = urljoin(str(response.url), str(anchor["href"]))
            pages.setdefault(int(match[1]), url)
    if not pages:
        raise ValueError(f"no 'Hulladéknaptár' year page linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(pages) if year >= this_year] or [max(pages)]
    return [pages[year] for year in years]


def _calendar(response: Any, page: str, pages: list[str], **params: Any) -> str | None:
    """The settlement's PDF on one year page.

    A settlement missing from an older page only has no calendar for that
    year; missing from the newest page it is unknown.
    """
    found: dict[str, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _CALENDAR.search("/" + unquote(str(anchor["href"])))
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
    TITLE = "Inno-Szolnok Nonprofit Kft."
    DESCRIPTION = (
        "Source for Inno-Szolnok Nonprofit Kft. waste calendars: settlements "
        "of the Tiszazug around Kunszentmárton and Tiszaföldvár in "
        "Jász-Nagykun-Szolnok and Bács-Kiskun county, Hungary."
    )
    URL = "https://www.inno-szolnok.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Cibakháza": {"municipality": "Cibakháza"},
        "Öcsöd": {"municipality": "ocsod"},
        "Tiszaug": {"municipality": "Tiszaug"},
        "Tiszaföldvár Lehel út": {
            "municipality": "Tiszaföldvár",
            "street": "Lehel út",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Szolnok"},
        "Unknown street": {
            "municipality": "Tiszaföldvár",
            "street": "Nincsilyen utca",
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints()

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on the 'Hulladéknaptár' page of "
            "the current year on https://www.inno-szolnok.hu (accents optional, "
            "e.g. 'Cibakháza'). Where the mixed-waste day depends on the street "
            "(Tiszaföldvár, Kunszentmárton), enter the street as printed in the "
            "calendar's street list (e.g. 'Lehel út') to add the mixed-waste "
            "dates."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.inno-szolnok.hu oldalon, az "
            "idei „Hulladéknaptár” oldalon szerepel (az ékezetek elhagyhatók), "
            "például „Cibakháza”. Ahol a vegyes hulladék napja utcánként más "
            "(Tiszaföldvár, Kunszentmárton), add meg az utcát is, úgy, ahogy a naptár "
            "utcajegyzékében áll, például „Lehel út”. Ettől jelennek meg a vegyes "
            "hulladék dátumai."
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
    parse = grid.GridCalendarParser(district=None, street="street")
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
