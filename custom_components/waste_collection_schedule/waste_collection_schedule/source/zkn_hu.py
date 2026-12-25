"""Zalai Közszolgáltató Nonprofit Kft. (ZKN; Zala county and nearby, Hungary).

The "Hulladéknaptárak" article links one PDF per settlement, the settlement
name being the link text ("ALIBÁNFA"): ZKN's own settlements first, then the
Lenti area served by its subcontractor Lenti Hulladékkezelő Kft. The folder of
the files carries the two-digit year (``/images/telepules26/alibanfa.pdf``),
so next year's calendars are picked up as soon as they are linked.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Vasvár, Sárhida and Lenti print rows for parts of the settlement that cannot be
told apart reliably (a row that does not say which part it is for, or a part's
name split off its row), so the shared reader rejects them with an argument
error. No calendar published now has selectable districts; the optional
``district`` parameter is passed to the reader for calendars that do. Lenti is
covered by ``lentihuke_hu``. In Bocfölde and Csatár the mixed waste day differs
by street and is left out.

Zalaegerszeg's calendar has no month table: every waste type depends on the
street, listed in a 17-page appendix. It is rejected with an argument error.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak"
# "/images/telepules26/alibanfa.pdf": the calendars of 2026.
_CALENDAR = re.compile(r"/telepules(\d\d)/[^/]+\.pdf$", re.IGNORECASE)
# Calendars without a month table: a street plan for every waste type.
_STREET_PLANS = {"zalaegerszeg"}


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: "<a href=".../telepules26/x.pdf">NAME</a>"."""
    wanted = params.get("municipality")
    if lookups.normalize_loose(wanted) in _STREET_PLANS:
        raise SourceArgumentException(
            "municipality",
            f"The calendar of {wanted} gives the collection days street by "
            "street instead of a month table; it is not supported.",
        )
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        year = _CALENDAR.search(str(anchor["href"]).split("?")[0])
        name = anchor.get_text(" ", strip=True)
        if year and name:
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(name.title(), {}).setdefault(2000 + int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, wanted)


@final
class Source(BaseSource):
    TITLE = "Zalai Közszolgáltató Nonprofit Kft. (ZKN)"
    DESCRIPTION = (
        "Source for Zalai Közszolgáltató Nonprofit Kft. waste calendars: "
        "settlements around Zalaegerszeg, Lenti, Zalalövő, Vasvár and "
        "Őriszentpéter in western Hungary."
    )
    URL = "https://www.zkn.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Csöde": {"municipality": "Csöde"},
        "Zalalövő": {"municipality": "zalalovo"},
        "Hegyhátszentjakab": {"municipality": "Hegyhátszentjakab"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Vasvár (rows by part of town)": {"municipality": "Vasvár"},
        "Zalaegerszeg (street plan)": {"municipality": "Zalaegerszeg"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak "
            "(accents optional, e.g. 'Alibánfa'). Leave 'District' empty: no calendar "
            "published now needs it. Vasvár, Sárhida and Zalaegerszeg are not "
            "supported (their days depend on the part of town or the street); for "
            "Lenti use the Lenti Hulladékkezelő Kft. source."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = grid.GridCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
