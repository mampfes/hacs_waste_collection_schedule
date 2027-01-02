"""The bulky waste days of Szegedi Hulladékgazdálkodási Nonprofit Kft. (Hungary).

https://www.szegedihulladek.hu/szolgaltatasok/lomtalanitas/lomtalanitasi-informaciok
has a table per year under "2026. évi közterületi lomtalanítás időpontjai", a row
per settlement that has a day agreed with its council ("Klárafalva",
"2026.04.18"). Szeged's is on request. The calendars print no day, but their title
("2027. évi hulladéknaptár – Tompa") names the settlement of a postal code.

Only the tables of this year and later are used.
"""

from __future__ import annotations

import datetime
import logging
import re
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_URL = (
    "https://www.szegedihulladek.hu/szolgaltatasok/lomtalanitas/"
    "lomtalanitasi-informaciok"
)
_HEADING = re.compile(r"(20\d\d)\.\s*évi\s+közterületi\s+lomtalanítás", re.IGNORECASE)
_DAY = re.compile(r"(20\d\d)\.\s*(\d\d)\.\s*(\d\d)\.?")
_TITLE = re.compile(
    r"20\d\d\.\s*évi\s+hulladéknaptár\s*[-–]\s*([^\n(]+)", re.IGNORECASE
)

# The table, fetched beside the calendars; it only adds to them.
PAGE = retrievers.Request(_URL, optional=True)


def table_days(response: Any) -> list[tuple[str, datetime.date]]:
    """(settlement, day) of the tables of this year and later."""
    this_year = datetime.date.today().year
    rows = []
    for table in parsers.HtmlParser("table")(response):
        heading = table.find_previous(string=_HEADING)
        found = _HEADING.search(str(heading)) if heading else None
        if not found or int(found[1]) < this_year:
            continue
        for row in table.find_all("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
            day = _DAY.fullmatch(cells[1]) if len(cells) == 2 else None
            if not day or day[1] != found[1]:
                continue
            try:
                when = datetime.date(int(day[1]), int(day[2]), int(day[3]))
            except ValueError:  # no such day
                _LOGGER.warning("Unreadable bulky waste day: %s", " ".join(cells))
                continue
            rows.append((cells[0], when))
    return rows


def settlement(text: str) -> str | None:
    """The settlement a calendar's title names."""
    found = _TITLE.search(text)
    return " ".join(found[1].split()) if found else None


def _is_page(response: Any) -> bool:
    asked = getattr(getattr(response, "request", None), "url", None)
    return "lomtalanit" in f"{asked} {response.url}"


class WithTable(Parser["list[IcsEvent]"]):
    """The calendars read by ``parser``, and the days of the table among them."""

    def __init__(self, parser: Parser[list[IcsEvent]]) -> None:
        self.parser = parser
        self.text = parsers.PdfTextParser()

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        calendars = [item for item in response if not _is_page(item)]
        events = list(self.parser(calendars, source))
        if not events:
            return events  # the table alone is no schedule
        rows = [row for item in response if _is_page(item) for row in table_days(item)]
        if not rows:
            return events
        # Every calendar of the postal code has to name the same settlement.
        names = {
            lookups.normalize_loose(settlement(self.text(item, source)) or "")
            for item in calendars
        }
        if len(names) != 1:
            return events
        days = {d for name, d in rows if lookups.normalize_loose(name) in names}
        return events + [IcsEvent(day, BULKY) for day in sorted(days)]
