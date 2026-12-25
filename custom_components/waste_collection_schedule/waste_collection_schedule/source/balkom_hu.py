"""Balatonalmádi Kommunális és Szolgáltató Nonprofit Kft. (BALKOM), Hungary.

The "Hulladéknaptár" menu links one page per settlement ("Hulladéknaptár
Balatonfűzfő"; Alsóörs and Lovas have a "falu" and a "hegy" page linking the
same calendar). Each page links the settlement's calendar, whose file name
carries the year and an unpredictable revision suffix
(``8175_Balatonfuzfo_Hulladeknaptar2026_01.pdf``), so it is always read off
the page. The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Balatonalmádi prints one block per district ("I. körzet" .. "IV. körzet"),
chosen with the ``district`` parameter by its full printed name
("I. körzet HÉTFŐ", "II. körzet KEDD", "III. körzet SZERDA",
"IV. körzet PÉNTEK"). Balatonfűzfő needs it too, its mixed waste day differing
between "Fűzfőfürdő, Tobruk" and "Fűzfőgyártelep" (two days a week there, so
no mixed waste dates). Alsóörs, Lovas and Balatonakarattya, whose mixed waste
day depends on the area or the season, get no mixed waste dates.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = "https://balkom.hu/hulladeknaptar-telepulesenkent/"
_PAGE = re.compile(r"/hulladeknaptar-(?!telepulesenkent)[a-z-]+/?$")
# "Hulladéknaptár Alsóörs falu" -> "Alsóörs".
_PAGE_NAME = re.compile(r"^Hulladéknaptár\s+(.+?)(?:\s+(?:falu|hegy))?$", re.IGNORECASE)


def _settlement_page(response: Any, *_keys: Any, **params: Any) -> str:
    """The settlement's page, from the "Hulladéknaptár" menu."""
    pages: dict[str, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        href = urljoin(str(response.url), str(anchor["href"]))
        name = _PAGE_NAME.match(anchor.get_text(" ", strip=True))
        if name and _PAGE.search(href):
            pages.setdefault(name[1].strip(), href)
    if not pages:
        raise ValueError(f"no settlement page linked on {response.url}")
    return lookups.resolve(
        pages,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


@final
class Source(BaseSource):
    TITLE = "Balatonalmádi Kommunális és Szolgáltató Nonprofit Kft. (BALKOM)"
    DESCRIPTION = (
        "Source for BALKOM waste calendars: Balatonalmádi, Balatonfűzfő, "
        "Balatonakarattya, Alsóörs, Lovas and Királyszentistván in Veszprém "
        "county, Hungary."
    )
    URL = "https://balkom.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Királyszentistván": {"municipality": "kiralyszentistvan"},
        "Balatonakarattya": {"municipality": "Balatonakarattya"},
        "Alsóörs": {"municipality": "Alsóörs"},
        "Balatonalmádi II. körzet KEDD": {
            "municipality": "Balatonalmádi",
            "district": "II. körzet KEDD",
        },
        "Balatonfűzfő Fűzfőfürdő": {
            "municipality": "Balatonfűzfő",
            "district": "Fűzfőfürdő, Tobruk",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Balatonalmádi without district": {"municipality": "Balatonalmádi"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as named in the 'Hulladéknaptár' menu on "
            "https://balkom.hu (accents optional, e.g. 'Balatonfűzfő'; for "
            "Alsóörs and Lovas the name without 'falu' / 'hegy'). 'District' is "
            "only for Balatonalmádi ('I. körzet HÉTFŐ', 'II. körzet KEDD', 'III. "
            "körzet SZERDA' or 'IV. körzet PÉNTEK'; its streets are listed on the "
            "calendar's second page) and Balatonfűzfő ('Fűzfőfürdő, Tobruk' or "
            "'Fűzfőgyártelep'); enter the full name. No mixed waste dates are "
            "returned for Fűzfőgyártelep, Alsóörs, Lovas and Balatonakarattya."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(_INDEX_URL, pick=_settlement_page),
            retrievers.Lookup(
                lambda page, **_: page,
                pick=retrievers.yearly_links(r"Hulladeknaptar[_-]?(20\d\d)[^/]*\.pdf"),
            ),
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
