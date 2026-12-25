"""AVAR AJKA Nonprofit Kft. (Ajka, Veszprém county, Hungary).

The calendar article lists one link per settlement, the link text being the
settlement's name; the file name carries the year
(``/images/8497_adorjanhaza_hulladeknaptar2027.pdf``). Only one year is
listed at a time. The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Ajka and Devecser print one row per district (Ajka: "SZ1".."SZ4" for the
selective and "Z1".."Z4" for the green waste round; Devecser: "SZ1" / "SZ2"
for the selective and "V1" / "V2" for the mixed waste round; the streets of
each district are listed on the calendar's second page), chosen with the
optional ``district`` parameter: the full printed name of one district per
round, separated by ";" (Ajka's green waste districts are "Z1 és Z3" and
"Z2 és Z4"). Ajka's mixed waste days are published as a separate
street by street table ("Ajka - vegyes, háztartási hulladék"), which is not
read: Ajka returns the selective and green waste rounds only.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = (
    "https://avarajkakft.hu/component/content/article/9-hl/147-hulladeknaptarak.html"
)
_YEAR = re.compile(r"hulladeknaptar[_-]?(20\d\d)[^/]*\.pdf$", re.IGNORECASE)
# Ajka's street table of mixed waste days: not a calendar.
_STREET_TABLE = re.compile(r"haztartasi", re.IGNORECASE)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: "<a href=...2027.pdf>Adorjánháza</a>"."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        href = str(anchor["href"])
        year = _YEAR.search(href)
        # "Ajka - hulladék naptár" -> "Ajka".
        name = anchor.get_text(" ", strip=True).split(" - ")[0].strip()
        if year and name and not _STREET_TABLE.search(href):
            url = urljoin(str(response.url), href)
            found.setdefault(name, {}).setdefault(int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, params.get("municipality"))


@final
class Source(BaseSource):
    TITLE = "AVAR AJKA Nonprofit Kft."
    DESCRIPTION = (
        "Source for AVAR AJKA Nonprofit Kft. waste calendars: Ajka, Devecser "
        "and the surrounding settlements in Veszprém county, Hungary."
    )
    URL = "https://www.avarajkakft.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Adorjánháza": {"municipality": "Adorjánháza"},
        "Úrkút": {"municipality": "urkut"},
        "Devecser SZ2, V2": {"municipality": "Devecser", "district": "SZ2; V2"},
        "Ajka SZ1, Z1 és Z3": {"municipality": "Ajka", "district": "SZ1; Z1 és Z3"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Ajka without district": {"municipality": "Ajka"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'Hulladéknaptárak' on "
            "https://www.avarajkakft.hu (accents optional, e.g. 'Adorjánháza'). "
            "Leave 'District' empty except in Ajka and Devecser, whose calendar "
            "lists the streets of each district on its second page. Enter both "
            "district names in full, as printed, separated by ';': in Ajka the "
            "selective ('SZ1' .. 'SZ4') and the green waste district ('Z1 és Z3' "
            "or 'Z2 és Z4'), e.g. 'SZ1; Z1 és Z3'; in Devecser the selective "
            "and the mixed waste district, e.g. 'SZ1; V1' or 'SZ2; V2'. Ajka's "
            "mixed waste days are published per street and are not included."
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
