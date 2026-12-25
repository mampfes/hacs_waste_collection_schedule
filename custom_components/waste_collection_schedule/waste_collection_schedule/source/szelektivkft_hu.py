"""Szelektív Nonprofit Kft. (Hatvan, Hungary).

Szelektív serves about 180 settlements in Heves, Nógrád, Jász-Nagykun-Szolnok
and Pest county. The settlement list (``/telepulesek``) links one page per
settlement (``/telepules/<slug>``), and each settlement page links its waste
calendars as documents named in the link text: "Szirák – 2026. évi
hulladéknaptár", or two half-year calendars ("2025. I. félévi hulladéknaptár").
The document URLs (``/megtekintes/<id>``) carry no year, so the calendars are
picked by their link text, from the current year on (next year's calendar is
read as soon as it is linked).

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Towns split into districts or collection programmes (Bátonyterenye,
Jászberény, Vizslás) use the optional ``district`` parameter. Eger and Hatvan
print every day the trucks run anywhere in town, with the street plan on a
later page; those are rejected rather than returned.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_SETTLEMENTS_URL = "https://szelektivkft.hu/telepulesek"

# "Szirák – 2026. évi hulladéknaptár", "Szirák – 2025. II. félévi hulladéknaptár".
_CALENDAR_LINK = re.compile(
    r"(20\d\d)\.\s*(?:I{1,2}\.\s*)?(?:fél)?évi\s+hulladéknaptár", re.IGNORECASE
)


def _calendar_links(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The settlement page's calendars from this year on (else the newest year)."""
    by_year: dict[int, list[tuple[int, str]]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _CALENDAR_LINK.search(anchor.get_text(" ", strip=True))
        if not match:
            continue
        url = urljoin(str(response.url), str(anchor["href"]))
        links = by_year.setdefault(int(match[1]), [])
        if all(url != known for _number, known in links):
            number = re.search(r"(\d+)/?$", url)
            links.append((int(number[1]) if number else 0, url))
    if not by_year:
        raise ValueError(f"no waste calendar linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    # A year has one calendar, or two half-year calendars.
    return [url for year in years for _number, url in sorted(by_year[year])]


@final
class Source(BaseSource):
    TITLE = "Szelektív Nonprofit Kft."
    DESCRIPTION = (
        "Source for Szelektív Nonprofit Kft. (Hatvan) waste calendars: "
        "settlements in Heves, Nógrád, Jász-Nagykun-Szolnok and Pest county, "
        "Hungary."
    )
    URL = "https://szelektivkft.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Szirák": {"municipality": "Szirák"},
        "Aldebrő": {"municipality": "Aldebro"},
        "Bátonyterenye Kisterenye": {
            "municipality": "Bátonyterenye",
            "district": "Kisterenye",
        },
        "Vizslás-Újlak": {"municipality": "Vizslás", "district": "Vizslás-Újlak"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Bátonyterenye without district": {"municipality": "Bátonyterenye"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on https://szelektivkft.hu/telepulesek "
            "(accents optional, e.g. 'Szirák'). Leave 'District' empty unless your "
            "town's calendar has several districts or programmes (e.g. "
            "Bátonyterenye: 'Kisterenye'; Jászberény: 'B. program; 3. program', "
            "the selective and the green-waste programme separated by ';'). "
            "Towns that publish only a street plan (Eger, Hatvan) are not supported."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(
                _SETTLEMENTS_URL,
                pick=lookups.link_pick("municipality", href=r"/telepules/"),
            ),
            retrievers.Lookup(lambda page, **_: page, pick=_calendar_links),
        ),
        targets=lambda source, context: context[1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    parse = grid.GridCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
