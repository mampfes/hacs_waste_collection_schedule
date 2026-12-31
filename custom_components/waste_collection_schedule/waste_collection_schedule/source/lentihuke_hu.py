"""Lenti Hulladékkezelő Kft. (Lenti area, Zala county, Hungary).

The calendar page (``/szallitasi_naptar/oldal/14_``) has two drop-downs: the
year (``datumvalaszt``) and the settlement (``korvalaszt``, a numeric id per
settlement; the parts of Lenti and "Lovászi Lakótelep" are entries of their
own). Changing either posts both to ``naptarmutat.php``, which answers with the
year's month grids as HTML, the waste type being the CSS class of each
collection day. Every year offered from the current one on is requested, so
next year's calendar is read as soon as the site offers it. The answer prints
no year, so the request repeats it in the query string for the reader.

The grids are read by
:class:`~waste_collection_schedule.service.LentiCalendar.LentiCalendarParser`.
The PDFs linked next to the grid are not used: most have no text layer, and
some links point at another settlement's file.

``IMPERSONATE = None``: on 2026-12-25 the site answered the default
impersonated Chrome client with HTTP 429 on the page and on the calendar
request, every time, while a neutral client (plain curl, or the same session
without impersonation or with another User-Agent) got HTTP 200 at the same
moment.
"""

from __future__ import annotations

import datetime
from typing import Any, ClassVar, final

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.service import LentiCalendar as lenti
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_PAGE_URL = "https://www.lentihuke.hu/szallitasi_naptar/oldal/14_"
_CALENDAR_URL = "https://www.lentihuke.hu/naptarmutat.php"


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[tuple[str, int]]:
    """(settlement id, year) for each year offered from the current one on."""
    settlements = {
        option.get_text(" ", strip=True): str(option["value"])
        for option in parsers.HtmlParser("select#korvalaszt option[value]")(response)
        if str(option["value"]).isdigit() and int(str(option["value"]))
    }
    offered = sorted(
        int(str(option["value"]))
        for option in parsers.HtmlParser("select#datumvalaszt option[value]")(response)
        if str(option["value"]).isdigit() and int(str(option["value"]))
    )
    if not settlements or not offered:
        raise ValueError(f"no settlement or year list on {response.url}")
    settlement = lookups.resolve(
        settlements,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )
    this_year = datetime.date.today().year
    years = [year for year in offered if year >= this_year] or [offered[-1]]
    return [(settlement, year) for year in years]


@final
class Source(BaseSource):
    TITLE = "Lenti Hulladékkezelő Kft."
    DESCRIPTION = (
        "Source for Lenti Hulladékkezelő Kft. waste calendars: Lenti and the "
        "settlements around it in Zala county, Hungary."
    )
    URL = "https://www.lentihuke.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    # See the module docstring: the impersonated browser gets HTTP 429.
    IMPERSONATE = None

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.BULKY_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Alsószenterzsébet": {"municipality": "Alsószenterzsébet"},
        "Lenti": {"municipality": "lenti"},
        "Lovászi Lakótelep": {"municipality": "Lovaszi lakotelep"},
        "Baktüttös": {"municipality": "Baktüttös"},
    }

    PARAMS = (municipality(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed in the drop-down on "
            "https://www.lentihuke.hu/szallitasi_naptar/oldal/14_ (accents "
            "optional, e.g. 'Alsószenterzsébet'). The parts of Lenti are listed "
            "on their own: 'Lenti', 'Lentikápolna', 'Lentiszombathely', "
            "'Bárszentmihályfa', 'Máhomfa', 'Mumor'." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://www.lentihuke.hu/szallitasi_naptar/oldal/14_ oldal legördülő "
            "listájában szerepel (az ékezetek elhagyhatók), például "
            "„Alsószenterzsébet”. Lenti részei külön szerepelnek a listában: „Lenti”, "
            "„Lentikápolna”, „Lentiszombathely”, „Bárszentmihályfa”, „Máhomfa”, "
            "„Mumor”." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_PAGE_URL, pick=_calendars),
        targets=lambda source, calendars: calendars,
        fetch=retrievers.Request(
            _CALENDAR_URL,
            method="POST",
            # The reader takes the year from the response URL.
            params=lambda calendar, calendars, **_: {
                lenti.YEAR_FIELD: str(calendar[1])
            },
            data=lambda calendar, calendars, **_: {
                "korvalaszt": calendar[0],
                lenti.YEAR_FIELD: str(calendar[1]),
            },
        ),
    )
    parse = lenti.LentiCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            lenti.MIXED: wt.GENERAL_WASTE,
            lenti.SELECTIVE: wt.RECYCLABLES,
            lenti.ORGANIC: wt.ORGANIC,
            lenti.BULKY: wt.BULKY_WASTE,
        }
    )
