"""Reader for the street table of the town of Kaposvár (khg.hu).

Kaposvári Hulladékgazdálkodási Nonprofit Kft. publishes PDF calendars for the
settlements around Kaposvár, and for the town itself one HTML page per year,
"Hulladékszállítási naptár 2027 Kaposvár". Its first table has a row per
street::

    Utcanév            | Kommunális      | Szelektív | Zöld
    48-as Ifjúság útja | hétfő-csütörtök | hétfő     | (link) ... pénteki gyűjtési napokon
    Áfonya utca        | hétfő           | szerda    | 2027.05.04., 2027.08.10., 2027.11.02.,

and one table per weekday below it lists the green waste dates of that day's
streets, after the Christmas tree dates in January.

The mixed waste column names one or two weekdays: "hétfő-csütörtök" is Monday
*and* Thursday, and recyclables are collected every week (both confirmed by a
resident). Holidays do not change the weekly rounds: the provider's notice of
11 December 2026 says that the usual days stay in the holiday period. This
module issues no requests.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from bs4 import BeautifulSoup, Tag

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
)
from waste_collection_schedule.parsers import IcsEvent, Parser

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_YEAR = re.compile(r"naptár\s+(20\d\d)\s+Kaposvár", re.IGNORECASE)
_HEADER = ("utcanév", "kommunális", "szelektív", "zöld")
_DAY_LINK = re.compile(r"(\w+?)i gyűjtési napokon", re.IGNORECASE)
_DATE = re.compile(r"(20\d\d)\.\s*(\d\d)\.\s*(\d\d)\.")
_MONTH_DAY = re.compile(r"(\w+)\s+(\d{1,2})\.")
_TREES = "fenyőfa"
_TREES_ONLY = "Csak fenyőfa"


def _texts(row: Tag) -> list[str]:
    return [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]


def street_key(name: object) -> str:
    """A street name as compared: no case, accents or punctuation, "u." = "utca"."""
    return re.sub(r"\bu\b", "utca", lookups.normalize_loose(name))


def _weekdays(text: str) -> list[int]:
    """The weekdays of "kedd-péntek": [1, 4]."""
    days = [recurrence.weekday(part.strip()) for part in text.split("-")]
    found = [day for day in days if day is not None]
    if len(found) != len(days):
        raise ValueError(f"no weekday in the street table's {text!r}")
    return found


def _weekly(year: int, weekday: int) -> Iterable[datetime.date]:
    first = datetime.date(year, 1, 1)
    when = first + datetime.timedelta((weekday - first.weekday()) % 7)
    while when.year == year:
        yield when
        when += recurrence.WEEKLY


def _green_tables(tables: list[Tag], year: int) -> dict[int, list[tuple[Any, str]]]:
    """``{weekday: [(date, description)]}`` of the tables below the streets."""
    result: dict[int, list[tuple[Any, str]]] = {}
    for table in tables:
        rows = [_texts(row) for row in table.find_all("tr")]
        weekday = recurrence.weekday(rows[0][0]) if rows and rows[0] else None
        if weekday is None:
            raise ValueError("a green waste table names no weekday")
        dates: list[tuple[Any, str]] = []
        note = ""
        for text in (text for row in rows[1:] for text in row if text):
            match = _MONTH_DAY.fullmatch(text)
            if match is None:
                note = _TREES_ONLY if _TREES in text.lower() else ""
                continue
            month = recurrence.month(match[1], "hu")
            if month is None:
                raise ValueError(f"no date in the green waste table: {text!r}")
            when = datetime.date(year, month, int(match[2]))
            if when.weekday() != weekday:
                _LOGGER.warning("%s is not a %s: left out", when, rows[0][0])
                continue
            dates.append((when, note))
        result[weekday] = dates
    return result


def _printed_dates(text: str, year: int) -> list[datetime.date]:
    """The dates of "2026.05.07., 2026.08.13., 2025.11.05.,".

    A date of another year is a misprint. It is left out unless the page's own
    year puts it on the weekday of the others.
    """
    found = [tuple(int(part) for part in match) for match in _DATE.findall(text)]
    dates = [datetime.date(*parts) for parts in found if parts[0] == year]
    days = {when.weekday() for when in dates}
    for printed, month, day in found:
        if printed != year:
            when = datetime.date(year, month, day)
            if days == {when.weekday()}:
                dates.append(when)
            else:
                _LOGGER.warning(
                    "%s-%02d-%02d in the table of %s is a misprint: left out",
                    printed,
                    month,
                    day,
                    year,
                )
    return sorted(dates)


def read_street_table(markup: str, street: object) -> list[IcsEvent]:
    """The street's collections on one year page.

    Raises ``SourceArgumentNotFoundWithSuggestions`` for a street that is not
    listed, with the names that start like it if there are any (a street that
    the table splits by house number).
    """
    soup = BeautifulSoup(markup, "html.parser")
    tables = soup.find_all("table")
    # The heading, not the menu: that names the calendars of every year.
    years = {
        int(match[1])
        for heading in soup.find_all(["h1", "h2", "h3"])
        if (match := _YEAR.search(heading.get_text(" ", strip=True)))
    }
    if len(years) != 1 or not tables:
        raise ValueError("no street table of one year on the page of Kaposvár")
    (year,) = years
    rows = [_texts(row) for row in tables[0].find_all("tr")]
    if [text.lower().split()[0] for text in rows[0] if text] != list(_HEADER):
        raise ValueError(f"unexpected columns in the street table: {rows[0]}")
    streets = {row[0]: row[1:] for row in rows[1:] if len(row) == 4 and row[0]}
    wanted = street_key(street)
    row = next((v for name, v in streets.items() if street_key(name) == wanted), None)
    if row is None:
        near = [name for name in streets if street_key(name).startswith(wanted)]
        raise SourceArgumentNotFoundWithSuggestions(
            "street", street, near or list(streets)
        )

    mixed, selective, green = row
    events = [
        IcsEvent(when, label)
        for label, days in ((_HEADER[1], mixed), (_HEADER[2], selective))
        for weekday in _weekdays(days)
        for when in _weekly(year, weekday)
    ]
    if link := _DAY_LINK.search(green):
        weekday = recurrence.weekday(link[1])
        dates = _green_tables(tables[1:], year).get(-1 if weekday is None else weekday)
        if dates is None:
            raise ValueError(f"no green waste table for {green!r}")
    else:
        dates = [(when, "") for when in _printed_dates(green, year)]
        if not dates:
            _LOGGER.warning("the green waste days are not understood: %s", green)
    events += [IcsEvent(when, _HEADER[3], None, note or None) for when, note in dates]
    return sorted(events, key=lambda event: event.date)


MIXED, SELECTIVE, GREEN = _HEADER[1:]


class KaposvarTableParser(Parser["list[IcsEvent]"]):
    """Read the year pages of Kaposvár, any other responses with ``calendars``.

    Accepts the list of responses of one settlement: the town's HTML pages, or
    the PDF calendars of a settlement of the region. A street missing from an
    older page only has no dates for that year; missing from the newest it is
    unknown.
    """

    def __init__(self, calendars: Parser[Any]) -> None:
        self.calendars = calendars

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        if all(parsers.is_pdf(item) for item in responses):
            return self.calendars(responses, source)
        street = source.params.get("street") if source is not None else None
        if not street or not str(street).strip():
            raise SourceArgumentRequired(
                "street", "in Kaposvár the collection days depend on the street"
            )
        events: list[IcsEvent] = []
        for item in responses:
            try:
                events += read_street_table(item.text, street)
            except SourceArgumentNotFoundWithSuggestions:
                if item is responses[-1]:
                    raise
        return events
