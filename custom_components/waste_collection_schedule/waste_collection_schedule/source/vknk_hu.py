"""Várpalotai Közszolgáltató Nonprofit Kft. (Várpalota, Hungary).

The calendar page lists every calendar as a download named
"8414_Olaszfalu_Hulladéknaptár2027" (the postcode prefix is not always
there): the settlement and the year are read from that name. The links are
opaque ``/download-attachment/<token>`` addresses redirecting to the PDF.
The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Várpalota's calendar is not supported: the names of its town district rows
also carry the mixed waste day, so the parser rejects it with an argument
error rather than guess. Where the mixed waste round runs on
several weekdays (Pétfürdő) it is left out.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://vknk.hu/hulladeknaptar-szelektiv/"
# "8414_Olaszfalu_Hulladéknaptár2027", "Porva_Hulladéknaptár2026".
_CALENDAR_NAME = re.compile(
    r"^(?:\d{4}[_\s]+)?(.+?)[_\s]+Hullad[ée]knapt[áa]r[_\s]*(20\d\d)", re.IGNORECASE
)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars, by the name of each download."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a.attachment-link[href]")(response):
        named = _CALENDAR_NAME.match(
            str(anchor.get("title") or anchor.get_text(" ", strip=True)).strip()
        )
        if named:
            name = named[1].replace("_", " ").strip()
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(name, {}).setdefault(int(named[2]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, params.get("municipality"))


@final
class Source(BaseSource):
    TITLE = "Várpalotai Közszolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for Várpalotai Közszolgáltató Nonprofit Kft. waste calendars: "
        "Pétfürdő, Berhida and the other settlements around Várpalota in "
        "Veszprém and Fejér county, Hungary."
    )
    URL = "https://www.vknk.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Olaszfalu": {"municipality": "Olaszfalu"},
        "Ősi": {"municipality": "osi"},
        "Berhida": {"municipality": "Berhida"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Várpalota is not supported": {"municipality": "Várpalota"},
    }

    PARAMS = (municipality(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as named in the calendar list on "
            "https://vknk.hu/hulladeknaptar-szelektiv/ (accents optional, e.g. "
            "'Olaszfalu'). The town of Várpalota itself is not supported (its "
            "district calendar cannot be read reliably). In Pétfürdő, whose "
            "mixed waste is collected on two weekdays, only the selective "
            "collections are returned."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = grid.GridCalendarParser(district=None)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
