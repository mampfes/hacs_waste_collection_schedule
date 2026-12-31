"""The bulky waste days of Budapest, one page per district.

https://mohubudapest.hu/ii-keruleti-lomtalanitasi-korzetek.html has a table under
the heading "Lomkikészítés napja 2026 - II. kerület": a row per sector ("1. körzet:",
"augusztus 4., kedd"), or a single one for a district that is not divided
("V. kerület:"). The day is the one to put the waste out on, after 18:00; it is taken
the day after. MOHU announces the districts one by one during the year on the same
pages. Which sector an address is in is only shown on a map.
"""

from __future__ import annotations

import datetime
import logging
import re
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import parsers
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuWasteCalendar import MONTHS

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

BULKY = "Lomtalanítás"
NOTE = "Kirakás 18 óra után, másnap viszik el."

_ROMAN = (
    "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx xxi xxii "
    "xxiii"
).split()
# Collected in one day in 2026, so there is no sector to ask for.
_UNDIVIDED = ("i", "v")

_HEADING = re.compile(r"Lomkikészítés napja (20\d\d)")
_SECTOR = re.compile(r"(\d+)\. ?körzet:?")
_WHOLE = re.compile(r"[IVX]+\. ?kerület:?")
_DAY = re.compile(rf"({'|'.join(MONTHS)}) (\d{{1,2}})\b", re.IGNORECASE)


def _district(postcode: Any) -> str | None:
    """The district of a Budapest postcode: "xi" for 1114."""
    match = re.fullmatch(r"1(\d\d)\d", str(postcode).strip())
    number = int(match[1]) if match else 0
    return _ROMAN[number - 1] if 1 <= number <= len(_ROMAN) else None


def page_url(district: Any, **_params: Any) -> str:
    return (
        f"https://mohubudapest.hu/{_district(district)}"
        "-keruleti-lomtalanitasi-korzetek.html"
    )


def is_wanted(district: Any, bulky_sector: Any = None, **_params: Any) -> bool:
    """Whether the page can answer: the sector is known, or there is only one."""
    name = _district(district)
    return name is not None and (bulky_sector not in (None, "") or name in _UNDIVIDED)


class BulkyDaysParser(Parser["list[dict[str, str]]"]):
    """The day of the configured ``bulky_sector``, as a record of the calendar API."""

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, str]]:
        if response.status_code == 404:
            # The weekly collections must not be lost with a page that moved.
            _LOGGER.warning("MOHU BUDAPEST has no bulky waste page at %s", response.url)
            return []
        response.raise_for_status()
        year: int | None = None
        days: dict[str, datetime.date] = {}
        undated: set[str] = set()
        for row in parsers.HtmlParser("tr")(response):
            cells = [
                " ".join(cell.get_text(" ", strip=True).split())
                for cell in row.find_all("td", recursive=False)
            ]
            if heading := _HEADING.search(cells[0] if cells else ""):
                year = int(heading[1])
            if year is None or len(cells) != 2:
                continue
            sector = _SECTOR.fullmatch(cells[0])
            if not sector and not _WHOLE.fullmatch(cells[0]):
                continue
            day = _DAY.match(cells[1])  # ("május 13, szerda" is printed too)
            if not day:
                _LOGGER.warning("Unreadable bulky waste day: %s", " ".join(cells))
                undated.add(sector[1] if sector else "")
            else:
                days[sector[1] if sector else ""] = datetime.date(
                    year, MONTHS[day[1].lower()], int(day[2])
                )
        if not days:
            return []  # not announced yet
        if set(days) == {""}:
            return [self._record(days[""])]
        wanted = (source.params if source else {}).get("bulky_sector")
        if wanted in (None, ""):
            return []
        number = re.sub(r"\D", "", str(wanted)).lstrip("0")
        if number in undated - set(days):
            return []  # a sector of the district, only without a readable day
        if number not in days:
            raise SourceArgumentNotFoundWithSuggestions(
                "bulky_sector", wanted, list(days)
            )
        return [self._record(days[number])]

    @staticmethod
    def _record(day: datetime.date) -> dict[str, str]:
        return {
            "collectionDate": day.isoformat(),
            "wasteStream": BULKY,
            "description": NOTE,
        }
