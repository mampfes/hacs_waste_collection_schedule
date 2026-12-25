"""Kisalföldi Hulladékgazdálkodási Nonprofit Kft. (Mosonmagyaróvár, Hungary).

The calendar page lists one calendar per settlement and year in two forms: a
plain list of PDF links named by the settlement under the heading of the year
("2027-es hulladéknaptárak"), and download cards titled "Acsalag
Hulladéknaptár 2026" whose button carries the download address (the address
itself names a misleading year). Settlements sharing a calendar ("Püski,
Dunaremete") are listed under each of their names. The calendars are
MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Mosonmagyaróvár's calendar prints no collection dates (the days depend on the
street and are published as a separate route plan), so the town is rejected.
Rajka prints the days of two street groups in one row and is rejected by the
parser. Where the mixed waste day depends on the street (Csorna, Levél) it is
left out.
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

_CALENDARS_URL = "https://kisalfoldikhk.hu/hulladeknaptarak/"
# The card title: "Acsalag Hulladéknaptár 2026", "Csorna Hulladéknaptár 2026.".
_CARD_TITLE = re.compile(r"^(.+?)\s+hulladéknaptár\s+(20\d\d)\b", re.IGNORECASE)
# The heading above a plain list: "2027-es hulladéknaptárak".
_HEADING_YEAR = re.compile(r"\b(20\d\d)\b.*hulladéknaptár", re.IGNORECASE)
# The one-time token the page adds to every download address.
_REFRESH = re.compile(r"&refresh=\w+")
# The seat's calendar has no dates: "a 2026. évben megszokott napok szerint".
_NO_DATES = {"mosonmagyarovar"}


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars from the year lists and the download cards."""
    wanted = params.get("municipality")
    if lookups.normalize_loose(wanted) in _NO_DATES:
        raise SourceArgumentException(
            "municipality",
            f"The calendar of {wanted} prints no collection dates (the days "
            "depend on the street); it is not supported.",
        )
    found: dict[str, dict[int, str]] = {}

    def add(names: str, year: str, url: object) -> None:
        # "Püski, Dunaremete": one calendar for both.
        for name in names.split(","):
            if name.strip() and url:
                address = _REFRESH.sub("", urljoin(str(response.url), str(url)))
                found.setdefault(name.strip(), {}).setdefault(int(year), address)

    for card in parsers.HtmlParser("div.card")(response):
        title = card.select_one(".package-title")
        button = card.select_one("a[data-downloadurl]")
        named = _CARD_TITLE.match(title.get_text(" ", strip=True)) if title else None
        if named and button:
            add(named[1], named[2], button["data-downloadurl"])
    for anchor in parsers.HtmlParser("ul > li > a[href]")(response):
        # The list follows its heading; other lists (menus, the footer) do not.
        listing = anchor.find_parent("ul")
        heading = listing.find_previous_sibling("h2") if listing else None
        year = _HEADING_YEAR.search(heading.get_text()) if heading else None
        if year and re.search(r"\.pdf$", str(anchor["href"]), re.IGNORECASE):
            add(anchor.get_text(" ", strip=True), year[1], anchor["href"])
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, wanted)


@final
class Source(BaseSource):
    TITLE = "Kisalföldi Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = (
        "Source for Kisalföldi Hulladékgazdálkodási Nonprofit Kft. waste "
        "calendars: settlements around Mosonmagyaróvár and Csorna in "
        "Győr-Moson-Sopron county, Hungary."
    )
    URL = "https://kisalfoldikhk.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Acsalag": {"municipality": "Acsalag"},
        "Bősárkány": {"municipality": "bosarkany"},
        "Dunaremete": {"municipality": "Dunaremete"},
        "Jánossomorja": {"municipality": "Jánossomorja"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Mosonmagyaróvár": {"municipality": "Mosonmagyaróvár"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://kisalfoldikhk.hu/hulladeknaptarak/ (accents optional, e.g. "
            "'Acsalag'). Leave 'District' empty: no calendar published now needs "
            "it. Mosonmagyaróvár and Rajka are not supported: their calendars "
            "print no dates of a single street."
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
