"""Balatonfüredi Hulladékgazdálkodási Nonprofit Kft. (Balatonfüred, Hungary).

The collection schedule page lists one link per settlement inside an
accordion titled with the year ("2026. évi hulladéknaptár"), the link text
being the settlement's name; the file name ends in the year
(``.../Aszofo2026.pdf``). The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Where the mixed waste day depends on the street (Balatonfüred, Tihany, Zánka
and other resort towns name several weekdays) only the selective and green
waste rounds are returned. Holiday changes published only as images on the
provider's site are not applied.

1 January is left out when the calendar does not say what happens on that day.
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

_CALENDARS_URL = "https://bfhullkft.hu/hulladekszallitasimenetrend/"
_FILE_YEAR = re.compile(r"(20\d\d)\.pdf$", re.IGNORECASE)
_TITLE_YEAR = re.compile(r"(20\d\d)\.\s*évi\s+hulladéknaptár", re.IGNORECASE)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: links in the "<year>. évi hulladéknaptár" lists."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("details a[href]")(response):
        href = str(anchor["href"])
        if ".pdf" not in href.lower():
            continue
        accordion = anchor.find_parent("details")
        summary = accordion.find("summary") if accordion else None
        title = _TITLE_YEAR.search(summary.get_text(" ", strip=True) if summary else "")
        year = title or _FILE_YEAR.search(href)
        name = anchor.get_text(" ", strip=True)
        if year and name:
            url = urljoin(str(response.url), href)
            found.setdefault(name, {}).setdefault(int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, params.get("municipality"))


@final
class Source(BaseSource):
    TITLE = "Balatonfüredi Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = (
        "Source for Balatonfüredi Hulladékgazdálkodási Nonprofit Kft. waste "
        "calendars: Balatonfüred and the settlements of the Balaton Uplands "
        "in Veszprém county, Hungary."
    )
    URL = "https://www.bfhullkft.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Aszófő": {"municipality": "Aszófő"},
        "Kővágóörs-Pálköve": {"municipality": "kovagoors palkove"},
        "Balatonfüred": {"municipality": "Balatonfüred"},
    }

    PARAMS = (municipality(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under the year's 'évi "
            "hulladéknaptár' heading on "
            "https://bfhullkft.hu/hulladekszallitasimenetrend/ (accents "
            "optional, e.g. 'Aszófő'). Where the mixed waste day depends on the "
            "street (e.g. Balatonfüred, Tihany) only the selective and green "
            "waste collections are returned. Holiday changes published only as "
            "images on the provider's site are not applied."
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
