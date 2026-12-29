"""Zempléni Z.H.K. Hulladékkezelési Közszolgáltató Nonprofit Kft. (Hungary).

The home page has a drop-down of 137 settlements per year ("Hulladéknaptár
kereső 2026:", "... 2027:"), whose options are the links of the calendar PDFs::

    <option value='https://zhk.hu/wp-content/uploads/2027HULLNAP/2027_Mad_hulladeknaptar.pdf'>Mád</option>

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

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuDayGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDAR = re.compile(r"/(20\d\d)HULLNAP/[^/]+\.pdf$", re.IGNORECASE)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendar of each year from this one on (else the newest)."""
    by_year: dict[int, dict[str, str]] = {}
    for option in parsers.HtmlParser("option[value]")(response):
        url = str(option["value"])
        if match := _CALENDAR.search(url):
            # (One name ends in a stray quotation mark.)
            name = option.get_text(" ", strip=True).strip("\"'”„ ")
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
    TITLE = "Zempléni Z.H.K. Hulladékkezelési Közszolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for Zempléni Z.H.K. Hulladékkezelési Közszolgáltató Nonprofit "
        "Kft. waste calendars: settlements in Borsod-Abaúj-Zemplén county, Hungary."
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

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        street={
            "en": (
                "The collection days differ by street here. Choose your street. If "
                "it is listed with two days, choose the one with yours."
            ),
            "hu": (
                "Itt a gyűjtési napok utcánként eltérnek. Válaszd ki az utcádat. Ha "
                "két nappal is szerepel, azt válaszd, amelyik mögött a te napod "
                "áll."
            ),
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'Hulladéknaptár kereső' on "
            "https://zhk.hu (accents optional, e.g. 'Abaújalpár'). Leave 'Street' "
            "empty except in Encs, Sárospatak, Sátoraljaújhely, Szerencs, "
            "Taktaharkány, Tiszalúc and Tiszaújváros: there enter your street as "
            "listed at the bottom of the calendar, e.g. 'Béke út'. If a street is "
            "listed on two days, add yours in brackets, e.g. 'Rákóczi utca "
            "(kedd)'; the error message lists the choices."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://zhk.hu oldalon a "
            "„Hulladéknaptár kereső” listájában szerepel (az ékezetek "
            "elhagyhatók), például „Abaújalpár”. Az „Utca” mezőt csak Encsen, "
            "Sárospatakon, Sátoraljaújhelyen, Szerencsen, Taktaharkányban, "
            "Tiszalúcon és Tiszaújvárosban töltsd ki, úgy, ahogy az utca a naptár "
            "alján szerepel, például „Béke út”. Ha az utca két napnál is szerepel, "
            "írd mögé zárójelben a tiédet, például „Rákóczi utca (kedd)”; a "
            "választható napokat a hibaüzenet felsorolja."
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
