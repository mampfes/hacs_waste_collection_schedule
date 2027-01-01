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
(``/kaposvar-2027``) with a table of the streets' weekdays instead of a
calendar, read with the ``street`` by
:class:`~waste_collection_schedule.service.KaposvarTable.KaposvarTableParser`.

The bulky waste day printed beside the table is read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`.
Kaposvár's table gives none.

1 January is left out when a PDF calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import unquote, urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality, street
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import KaposvarTable as town
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://www.khg.hu/"
_YEAR_PAGE = re.compile(r"/kaposvar-regio-(20\d\d)")
_TOWN = "Kaposvár"
_TOWN_PAGE = re.compile(r"/kaposvar-(20\d\d)$")
# "Ág_Hulladéknaptár2026.pdf", "7191_Hőgyész_Hulladéknaptár2027.pdf".
_CALENDAR = re.compile(
    r"/(?:\d{4}_)?([^/_]+)_Hullad[ée]knapt[áa]r[_-]?20\d\d\.pdf$", re.IGNORECASE
)


def _is_town(params: dict[str, Any]) -> bool:
    wanted = lookups.normalize_loose(params.get("municipality") or "")
    return wanted == lookups.normalize_loose(_TOWN)


def _year_pages(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The year pages in the menu from this year on (else the newest).

    Those of the town for Kaposvár, those of the region for any other name.
    """
    pattern = _TOWN_PAGE if _is_town(params) else _YEAR_PAGE
    pages: dict[int, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = pattern.search(str(anchor["href"]))
        if match:
            url = urljoin(str(response.url), str(anchor["href"]))
            pages.setdefault(int(match[1]), url)
    if not pages:
        raise ValueError(f"no year page of the calendars linked on {response.url}")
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
    wanted = params.get("municipality")
    normalize = lookups.normalize_loose
    if normalize(wanted) not in map(normalize, found):
        if page == pages[-1]:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipality", wanted, sorted([*found, _TOWN])
            )
        return None
    return lookups.resolve(found, wanted, argument="municipality", normalize=normalize)


@final
class Source(BaseSource):
    TITLE = "Kaposvári Hulladékgazd. Nonprofit Kft."
    DESCRIPTION = (
        "Source for Kaposvári Hulladékgazd. Nonprofit Kft. (KHG) waste calendars: "
        "Kaposvár and the settlements of its region in Somogy, Baranya and Tolna "
        "county, Hungary."
    )
    URL = "https://www.khg.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    # Over HTTP/2 the server sends an Upgrade header, which curl rejects (error 92).
    HTTP_VERSION = "1.1"

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Ág": {"municipality": "Ág"},
        "Hőgyész": {"municipality": "hogyesz"},
        "Zselicszentpál": {"municipality": "Zselicszentpál"},
        "Kaposvár, green waste by weekday": {
            "municipality": "Kaposvár",
            "street": "Ady Endre u.",
        },
        "Kaposvár, green waste three times a year": {
            "municipality": "kaposvar",
            "street": "Áfonya utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Budapest"},
        "Kaposvár without street": {"municipality": "Kaposvár"},
        "Kaposvár, street split by house number": {
            "municipality": "Kaposvár",
            "street": "Tókaji utca",
        },
    }

    PARAMS = (municipality(), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'Hulladékszállítási naptár' > "
            "'Kaposvár Régió' on https://www.khg.hu (accents optional, e.g. "
            "'Hőgyész'), and leave 'Street' empty. For the town of Kaposvár enter "
            "'Kaposvár' and also your street as listed under 'Kaposvár 2027' in "
            "the same menu, e.g. 'Ady Endre utca'. Where the list splits a street "
            "by house number, enter the whole name of your part, e.g. 'Benedek "
            "Elek utca 61-ig'. The error message lists the parts if you enter the "
            "street alone."
            "\n\n"
            "The bulky waste day printed in the settlement's calendar is returned too. "
            "There is none for the town of Kaposvár." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.khg.hu oldalon a "
            "„Hulladékszállítási naptár” > „Kaposvár Régió” alatt szerepel (az "
            "ékezetek elhagyhatók), például „Hőgyész”, az „Utca” mezőt pedig hagyd "
            "üresen. Kaposváron településnek azt írd be: „Kaposvár”, és add meg az "
            "utcát is, úgy, ahogy ugyanabban a menüben a „Kaposvár 2027” oldalon "
            "szerepel, például „Ady Endre utca”. Ha a lista házszám szerint "
            "megosztja az utcát, a te részed teljes nevét írd be, például „Benedek "
            "Elek utca 61-ig”. Ha csak az utcát írod be, a hibaüzenet felsorolja a "
            "részeit."
            "\n\n"
            "A település naptárába nyomtatott lomtalanítási napot is megkapod. "
            "Kaposvár városra nincs ilyen." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_year_pages),
        targets=lambda source, pages: pages,
        fetch=retrievers.Request(
            lambda page, pages, pdf, **_: pdf,
            before=(
                retrievers.Lookup(
                    lambda page, pages, **_: page,
                    pick=_calendar,
                    # The town's page is itself the calendar.
                    given=lambda page, pages, **_: (
                        page if _TOWN_PAGE.search(page) else None
                    ),
                ),
            ),
            when=lambda page, pages, pdf, **_: pdf is not None,
        ),
    )
    parse = bulky.WithBulkyDays(
        town.KaposvarTableParser(grid.GridCalendarParser(district=None))
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            town.MIXED: wt.GENERAL_WASTE,
            town.SELECTIVE: wt.RECYCLABLES,
            town.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
