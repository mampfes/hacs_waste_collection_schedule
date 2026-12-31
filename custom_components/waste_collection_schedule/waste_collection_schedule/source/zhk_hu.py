"""Zempléni Z.H.K. Hulladékkezelési Közszolgáltató Nonprofit Kft. (Hungary).

The home page lists 137 settlements, each with its calendar PDFs of two years::

    <li><b>Mád</b><a href="https://zhk.hu/wp-content/uploads/2027HULLNAP/2027_Mad_hulladeknaptar.pdf">2027</a>
    <a href="https://zhk.hu/wp-content/uploads/2026HULLNAP/M%C3%A1d.pdf">2026</a></li>

It is a temporary page ("under development"), so the previous layout, a
drop-down per year with the PDF links as option values, is still read too.

The year is the folder's. Every year from the current one on is read, so next
year's calendar is used as soon as it is there.

The PDFs are read by
:class:`~waste_collection_schedule.service.HuDayGrid.ZhkCalendarParser`. Encs,
Sárospatak, Sátoraljaújhely, Szerencs, Taktaharkány, Tiszalúc and Tiszaújváros
print the rounds of all their streets in one grid and list the streets of each
weekday below it: they need the ``street``. One part of Szerencs has its streets
below the Tuesday list without a day of their own; they are read as part of it,
with the name of that part before the street.

"Z+" days (extra green waste rounds in January, November and December) are
garden waste too.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import quote

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality, street
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuDayGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_CALENDAR = re.compile(r"/(20\d\d)HULLNAP/[^/]+\.pdf$", re.IGNORECASE)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendar of each year from this one on (else the newest)."""
    by_year: dict[int, dict[str, str]] = {}
    for item in parsers.HtmlParser("li:has(> b), option[value]")(response):
        # (A name in the old drop-down ended in a stray quotation mark.)
        name = (item.find("b") or item).get_text(" ", strip=True).strip("\"'”„ ")
        links = [a["href"] for a in item.find_all("a", href=True)]
        for url in map(str, links or [item.get("value", "")]):
            if match := _CALENDAR.search(url):
                by_year.setdefault(int(match[1]), {})[name] = quote(url, safe=":/%")
    if not by_year:
        raise ValueError(f"no waste calendar listed on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    wanted = lookups.normalize_loose(params.get("municipality") or "")
    found = [
        url
        for year in years
        for name, url in by_year[year].items()
        if lookups.normalize_loose(name) == wanted
    ]
    if not found:
        raise SourceArgumentNotFoundWithSuggestions(
            "municipality", params.get("municipality"), sorted(by_year[years[-1]])
        )
    return found


@final
class Source(BaseSource):
    TITLE = "Zempléni Z.H.K. Nonprofit Kft."
    DESCRIPTION = (
        "Source for Zempléni Z.H.K. Nonprofit Kft. waste calendars: settlements in "
        "Borsod-Abaúj-Zemplén county, Hungary."
    )
    URL = "https://zhk.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Abaújalpár": {"municipality": "Abaújalpár"},
        # Its 2027 calendar is printed smaller.
        "Vizsoly": {"municipality": "vizsoly"},
        "Encs, district collected on another day from 2027": {
            "municipality": "Encs",
            "street": "Abaújdevecser",
        },
        "Sárospatak, waste types on different days": {
            "municipality": "Sárospatak",
            "street": "Halászhomok",
        },
        "Szerencs, split street": {
            "municipality": "Szerencs",
            "street": "Rákóczi utca (kedd)",
        },
        "Tiszaújváros, three days a week": {
            "municipality": "Tiszaújváros",
            "street": "Béke út",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Budapest"},
        "Encs without street": {"municipality": "Encs"},
        "Szerencs, split street without day": {
            "municipality": "Szerencs",
            "street": "Rákóczi utca",
        },
    }

    PARAMS = (municipality(), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'Hulladéknaptár' on "
            "https://zhk.hu (accents optional, e.g. 'Abaújalpár'). Leave 'Street' "
            "empty except in Encs, Sárospatak, Sátoraljaújhely, Szerencs, "
            "Taktaharkány, Tiszalúc and Tiszaújváros: there enter your street as "
            "listed at the bottom of the calendar, e.g. 'Béke út'. If a street is "
            "listed on two days, add yours in brackets, e.g. 'Rákóczi utca "
            "(kedd)'; the error message lists the choices." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://zhk.hu oldalon a "
            "„Hulladéknaptár” listájában szerepel (az ékezetek "
            "elhagyhatók), például „Abaújalpár”. Az „Utca” mezőt csak Encsen, "
            "Sárospatakon, Sátoraljaújhelyen, Szerencsen, Taktaharkányban, "
            "Tiszalúcon és Tiszaújvárosban töltsd ki, úgy, ahogy az utca a naptár "
            "alján szerepel, például „Béke út”. Ha az utca két napnál is szerepel, "
            "írd mögé zárójelben a tiédet, például „Rákóczi utca (kedd)”; a "
            "választható napokat a hibaüzenet felsorolja." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup("https://zhk.hu/", pick=_calendars),
        targets=lambda source, calendars: calendars,
        fetch=retrievers.Request(lambda calendar, calendars, **_: calendar),
    )
    parse = grid.ZhkCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
