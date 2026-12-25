"""Szegedi Hulladékgazdálkodási Nonprofit Kft. (Szeged, Hungary).

The provider serves Szeged and about twenty settlements around it in
Csongrád-Csanád and Bács-Kiskun county. Its home page holds a calendar search
by postal code: one hidden link per postal code
(``<a class="waste-calendar-result" data-postal-code="6422">``) to that area's
calendar PDF. Neither the page nor the link names the settlement or the year,
so the calendar is chosen by postal code (Szeged alone has thirteen) and every
calendar linked for the code is read; the year comes from the PDF heading
("2026. évi hulladéknaptár – Tompa").

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Calendars with a row per district (Dóc: "belterület" / "külterület"; Szeged
quarters) need the ``district`` parameter with the full printed name. Where the
waste types, or the mixed waste lines, name the same area differently, give
every name, separated by ";" ("Móraváros Moszkvai krt; Móraváros"). The error
message lists the names.

Known gaps. Only the recyclables are returned in 6720, 6721, 6722, for the
panel and housing estate rows of 6723 and 6724 ("Panel, Felsőváros, Tarján,
Gedó", "Lakótelep", "Lakópark"), "Odessza" in 6726 and "külterület" in 6765.
Mixed waste on two or more weekdays is left out (also 6760, and "Külterület" in
6758 and 6762). The 6710 calendar prints the same garden days for August and
September (7, 21), which looks like a misprint; they are read as printed. In
6725 the households of "Boldogasszony sgt" and "Bécsi krt, Moszkvai krt" must
give the name on their mixed waste line besides the names of the other rows,
or the mixed waste day of "Alsóváros" or "Móraváros" is returned for them.
"""

from __future__ import annotations

from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, postcode
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://www.szegedihulladek.hu/"


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The calendar(s) linked for the postal code."""
    found: dict[str, list[str]] = {}
    for anchor in parsers.HtmlParser("a.waste-calendar-result[data-postal-code][href]")(
        response
    ):
        url = urljoin(str(response.url), str(anchor["href"]))
        urls = found.setdefault(str(anchor["data-postal-code"]).strip(), [])
        if url not in urls:
            urls.append(url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return lookups.resolve(found, params.get("postcode"), argument="postcode")


@final
class Source(BaseSource):
    TITLE = "Szegedi Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = (
        "Source for Szegedi Hulladékgazdálkodási Nonprofit Kft. waste "
        "calendars: Szeged and the settlements around it in Csongrád-Csanád "
        "and Bács-Kiskun county, Hungary."
    )
    URL = "https://www.szegedihulladek.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Tompa": {"postcode": "6422"},
        "Nagyér": {"postcode": 6917},
        "Dóc belterület": {"postcode": "6766", "district": "belterület"},
        "Szeged Móraváros": {
            "postcode": "6725",
            "district": "Móraváros Moszkvai krt; Móraváros",
        },
        "Röszke belterület": {"postcode": "6758", "district": "Belterület"},
        "Tápé": {"postcode": "6753", "district": "Tápé, Tápéi kiskertek"},
        "Csengele belterület": {"postcode": "6765", "district": "belterület"},
        "Szeged 6721": {"postcode": "6721"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Dóc without district": {"postcode": "6766"},
        "Unknown postal code": {"postcode": "1011"},
    }

    PARAMS = (postcode(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the four-digit postal code you would type into the "
            "'Hulladéknaptár' search on https://www.szegedihulladek.hu (e.g. "
            "'6422' for Tompa). Leave 'District' empty unless the calendar of "
            "your postal code has a row per district; the error message then "
            "lists the names. Enter the full name as listed, and where the same "
            "area has different names for different waste types enter all of "
            "them separated by ';', e.g. 6758: 'Belterület'; 6725: 'Móraváros; "
            "Móraváros Moszkvai krt'. In 6725, households on Boldogasszony sgt, "
            "Bécsi krt or Moszkvai krt must also enter the name on their mixed "
            "waste line (e.g. 'Alsóváros; Alsóváros Bécsi krt; Bécsi krt, "
            "Moszkvai krt'), otherwise another area's mixed waste day is shown; "
            "their own two days are not listed. Some areas get no mixed or "
            "garden waste dates because the calendar's days cannot be read for "
            "them."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_calendars),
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
