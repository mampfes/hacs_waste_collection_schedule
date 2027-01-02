"""The bulky waste days in the news of Szelektív Nonprofit Kft. (Hatvan, Hungary).

https://szelektivkft.hu/hirek has a post a month, "Lomtalanítás – 2026. november"
(once one post for March and April), with a table of days and settlements::

    2026. november 07. szombat | Jászfényszaru
    2026. április 27., hétfő   | Hatvan I. körzet

Only the first page of the news is read, and of it the posts of this month and
later, so a fetch costs one or two requests more. A settlement listed by district
(Hatvan) has no day: the districts are told apart by a street list that is not
read.
"""

from __future__ import annotations

import datetime
import logging
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_NEWS = "https://szelektivkft.hu/hirek"
_YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
_MONTH = re.compile("|".join(MONTHS), re.IGNORECASE)
_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
# "2026. április 18., szombat", "2026. augusztus 31. Hétfő", "2026 szeptember 12. Szombat"
_DAY = re.compile(
    rf"(20\d\d)\.?\s*({'|'.join(MONTHS)})\s+(\d{{1,2}})\.?\s*,?\s*"
    rf"({'|'.join(_WEEKDAYS)})",
    re.IGNORECASE,
)


def post_links(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The bulky waste posts of this month and later on the news page."""
    if response is None:  # the page did not answer
        return []
    today = datetime.date.today()
    links: list[str] = []
    for anchor in parsers.HtmlParser('a[href*="/hir/"]')(response):
        title = anchor.get_text(" ", strip=True)
        year = _YEAR.search(title)
        months = [MONTHS[name.lower()] for name in _MONTH.findall(title)]
        if "omtalan" not in title or not year or not months:
            continue
        url = urljoin(_NEWS, str(anchor["href"]))
        if (int(year[1]), max(months)) >= (today.year, today.month):
            if url not in links:
                links.append(url)
    return links


# The posts, fetched beside the calendars; they only add to them.
NEWS = retrievers.FanOutRetriever(
    prepare=retrievers.Lookup(_NEWS, pick=post_links, optional=True),
    targets=lambda source, links: links,
    fetch=retrievers.Request(lambda url, *_, **__: url, optional=True),
)


def bulky_days(response: Any, municipality: str) -> list[IcsEvent]:
    """The days of one post's tables that are the whole settlement's."""
    wanted = lookups.normalize_loose(municipality)
    days: list[datetime.date] = []
    for row in parsers.HtmlParser("tr")(response):
        cells = [
            " ".join(cell.get_text(" ", strip=True).split())
            for cell in row.find_all("td", recursive=False)
        ]
        if len(cells) != 2:
            continue
        name = lookups.normalize_loose(cells[1])
        if name != wanted:
            # "Hatvan II. körzet": by district, so no day for the whole town.
            if "körzet" in cells[1] and name.startswith(wanted):
                return []
            continue
        day = _DAY.fullmatch(cells[0])
        if not day:
            _LOGGER.warning("Unreadable bulky waste day: %s", " | ".join(cells))
            continue
        try:
            when = datetime.date(int(day[1]), MONTHS[day[2].lower()], int(day[3]))
        except ValueError:  # no such day
            when = None
        if when is None or _WEEKDAYS[when.weekday()] != day[4].lower():
            _LOGGER.warning("Unreadable bulky waste day: %s", " | ".join(cells))
            continue
        days.append(when)
    return [IcsEvent(day, BULKY) for day in days]


def _is_post(response: Any) -> bool:
    asked = getattr(getattr(response, "request", None), "url", None)
    return "/hir/" in f"{asked} {response.url}"


class WithNews(Parser["list[IcsEvent]"]):
    """The calendars read by ``parser``, and the days of the posts among them."""

    def __init__(self, parser: Parser[list[IcsEvent]]) -> None:
        self.parser = parser

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        posts = [item for item in response if _is_post(item)]
        events = list(
            self.parser([item for item in response if item not in posts], source)
        )
        if not events:
            return events  # a post alone is no schedule
        params = source.params if source is not None else {}
        municipality = str(params.get("municipality") or "")
        days: set[IcsEvent] = set()
        for item in posts:
            days.update(bulky_days(item, municipality))
        return events + sorted(days, key=lambda event: event.date)
