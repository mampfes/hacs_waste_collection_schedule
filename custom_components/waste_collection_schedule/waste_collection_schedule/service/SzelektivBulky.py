"""The bulky waste days in the news of Szelektív Nonprofit Kft. (Hatvan, Hungary).

https://szelektivkft.hu/hirek has a post a month, "Lomtalanítás – 2026. november"
(once one post for March and April), with a table of days and settlements::

    2026. november 07. szombat | Jászfényszaru
    2026. április 27., hétfő   | Hatvan I. körzet

Only the first page of the news is read, and of it the posts of this month and
later, so a fetch costs one or two requests more. A settlement listed by district
(Hatvan, "Hatvan II. körzet") has a day only for a ``street`` that the street
list of the districts, linked on the settlement's page, puts in one of them.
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
from waste_collection_schedule.service.HuBulkyStreets import district_of
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_NEWS = "https://szelektivkft.hu/hirek"
# Marks the address of the districts' street list (the server ignores it).
LIST_MARK = "?lomtalanitas-utcalista"
_LIST_LINK = re.compile(r"lomtalanítás\s+körzetek\s+utcalist", re.IGNORECASE)
_ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")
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


def list_link(page: Any) -> str | None:
    """The street list of the districts on a settlement's page, marked."""
    for anchor in parsers.HtmlParser("a[href]")(page):
        # (The first one is the current one, the archive follows.)
        if _LIST_LINK.search(anchor.get_text(" ", strip=True)):
            return urljoin(str(page.url), str(anchor["href"])) + LIST_MARK
    return None


def bulky_days(
    response: Any, municipality: str, district: int | None = None
) -> list[IcsEvent]:
    """The days of one post's tables that are the household's.

    The whole settlement's, or, where it is listed by district, those of
    ``district``.
    """
    wanted = lookups.normalize_loose(municipality)
    own = (
        lookups.normalize_loose(f"{municipality} {_ROMAN[district - 1]}. körzet")
        if district
        else None
    )
    days: list[datetime.date] = []
    for row in parsers.HtmlParser("tr")(response):
        cells = [
            " ".join(cell.get_text(" ", strip=True).split())
            for cell in row.find_all("td", recursive=False)
        ]
        if len(cells) != 2:
            continue
        name = lookups.normalize_loose(cells[1])
        if name != wanted and name != own:
            # "Hatvan II. körzet": by district, so no day for the whole town.
            if "körzet" in cells[1] and name.startswith(wanted) and not own:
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


def _address(response: Any) -> str:
    asked = getattr(getattr(response, "request", None), "url", None)
    return f"{asked} {response.url}"


def _is_post(response: Any) -> bool:
    return "/hir/" in _address(response)


class WithNews(Parser["list[IcsEvent]"]):
    """The calendars read by ``parser``, and the days of the posts among them."""

    def __init__(self, parser: Parser[list[IcsEvent]]) -> None:
        self.parser = parser

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        posts = [item for item in response if _is_post(item)]
        lists = [item for item in response if LIST_MARK in _address(item)]
        events = list(
            self.parser(
                [item for item in response if item not in posts + lists], source
            )
        )
        if not events:
            return events  # a post alone is no schedule
        params = source.params if source is not None else {}
        municipality = str(params.get("municipality") or "")
        street = str(params.get("street") or "")
        district = None
        for item in lists:
            try:
                district = district_of(item, street)
            except Exception as error:  # a broken PDF raises any of many
                _LOGGER.warning("The list %s could not be read: %s", item.url, error)
        days: set[IcsEvent] = set()
        for item in posts:
            days.update(bulky_days(item, municipality, district))
        return events + sorted(days, key=lambda event: event.date)
