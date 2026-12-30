"""Reader for the district calendars of Dunakeszi Közüzemi Nonprofit Kft.

A district's calendar is one landscape PDF page holding a table with a column
per month and a row per waste type::

    Hulladék típus | Január   | Február  | Március  | ... | December
    Szelektív      | 14 28    | 11 25    | 11 25    | ... | 2 16 30
    Zöld           | -  -  -  | -  -  -  | 4 18     | ... | -  -  -
    Kommunális     |            Minden héten szerdán!

The year is printed in the title ("... az Ön körzetében 2026."). The mixed
waste row names the weekday; in one district some streets have another one::

    Minden héten KEDDEN 2025.04.01-től!
    HÉTFŐN: Felsőtabán köz; Felsőtabán u.; Forrás dűlő; ...

:class:`DunakesziCalendarParser` returns ``(date, label)`` rows, the labels
being the row names :data:`SELECTIVE`, :data:`GREEN` and :data:`MIXED`, for an
``ICSTransformer``. A mixed waste row it cannot read completely gives no mixed
dates and a warning. 1 January gets a mixed collection only where the calendar
prints another one on that day. A day number that falls on a Sunday is a
misprint and is left out: nothing is collected on Sundays, and the 2026
calendar of "Mátyás király utcai körzet" prints 5 and 19 July where the
provider's table of all streets has the Mondays after them. This module issues no requests.
"""

from __future__ import annotations

import datetime
import logging
import re
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import lookups, recurrence
from waste_collection_schedule.parsers import (
    Parser,
    PdfTextFragment,
    PdfWordLayout,
    PdfWordLayoutParser,
)

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

SELECTIVE = "Szelektív"
GREEN = "Zöld"
MIXED = "Kommunális"

# Words of one table row have the same height up to a few points.
_ROW_TOLERANCE = 6.0
_TITLE_YEAR = re.compile(r"(20\d\d)\.?")
# The heading of the street list under the table.
_STREET_LIST = "Körzet:"
_EVERY_WEEK = re.compile(
    r"minden héten (?P<day>\w+)"
    r"(?: (?P<since>20\d\d\.\s?\d\d\.\s?\d\d)\.?\s?-?t[őo]l)?\s*!?",
    re.IGNORECASE,
)
_SOME_STREETS = re.compile(r"(?P<day>\w+)\s*:\s*(?P<streets>.+)", re.DOTALL)
_WEEKDAYS = {
    "hetfon": 0,
    "kedden": 1,
    "szerdan": 2,
    "csutortokon": 3,
    "penteken": 4,
    "szombaton": 5,
}


def street_key(name: object) -> str:
    """A street name as compared: no case, accents or punctuation, "utca" = "u."."""
    return re.sub(r"\butca\b", "u", lookups.normalize_loose(name))


def _weekday(word: str) -> int | None:
    return _WEEKDAYS.get(lookups.normalize_loose(word))


def _months(words: list[PdfTextFragment]) -> tuple[float, list[float]]:
    """The height of the month heading and the twelve months' centres."""
    found: dict[int, PdfTextFragment] = {}
    for word in words:
        month = recurrence.month(word.text, "hu") if word.text.isalpha() else None
        if month:
            found.setdefault(month, word)
    if len(found) != 12:
        raise ValueError("the calendar has no heading with twelve months")
    centres = [found[month].x for month in range(1, 13)]
    heights = [word.y for word in found.values()]
    if centres != sorted(centres) or max(heights) - min(heights) > _ROW_TOLERANCE:
        raise ValueError("the months are not the columns of one table")
    return sum(heights) / 12, centres


def _label(words: list[PdfTextFragment], text: str, left_of: float) -> float:
    """The height of the row called ``text``."""
    for word in words:
        if word.text == text and word.x < left_of:
            return word.y
    raise ValueError(f"the calendar has no row {text!r}")


def _dates(
    words: list[PdfTextFragment], height: float, centres: list[float], year: int
) -> list[datetime.date]:
    """The day numbers of one row, each in the month whose heading is nearest."""
    width = (centres[-1] - centres[0]) / 11
    dates = []
    for word in words:
        if abs(word.y - height) > _ROW_TOLERANCE or not word.text.isdigit():
            continue
        month = min(range(12), key=lambda i: abs(centres[i] - word.x))
        if abs(centres[month] - word.x) > width / 2 + 1:
            raise ValueError(f"the day {word.text} is outside the month columns")
        when = datetime.date(year, month + 1, int(word.text))
        if when.weekday() == 6:
            _LOGGER.warning("%s is a Sunday, a misprint: left out", when)
            continue
        dates.append(when)
    if len(set(dates)) != len(dates):
        raise ValueError("the calendar prints a day twice in one row")
    return sorted(dates)


def _mixed_rule(
    lines: list[str], street: object
) -> tuple[int, datetime.date | None] | None:
    """The street's mixed waste weekday and its first day, ``None`` if unclear."""
    text = " ".join(lines)
    match = _EVERY_WEEK.match(text)
    if match is None or (weekday := _weekday(match["day"])) is None:
        return None
    since = None
    if match["since"]:
        since = datetime.date(*(int(n) for n in re.findall(r"\d+", match["since"])))
    rest = text[match.end() :].strip()
    if rest:
        other = _SOME_STREETS.fullmatch(rest)
        # A second weekday in the list would be read as a street.
        if other is None or ":" in other["streets"]:
            return None
        if (other_day := _weekday(other["day"])) is None:
            return None
        listed = {street_key(name) for name in other["streets"].split(";")}
        if street_key(street) in listed:
            return other_day, None
    return weekday, since


def read_calendar(
    layout: PdfWordLayout, street: object
) -> list[tuple[datetime.date, str]]:
    """The ``(date, label)`` rows of one district calendar for ``street``."""
    words = [word for word in layout.words if word.page == 0]
    top, centres = _months(words)
    years = {
        int(match[1])
        for word in words
        if word.y > top and (match := _TITLE_YEAR.fullmatch(word.text))
    }
    if len(years) != 1:
        raise ValueError(f"the calendar's title names no single year: {sorted(years)}")
    year = years.pop()
    left = centres[0] - (centres[1] - centres[0]) / 2
    rows = [
        (when, label)
        for label in (SELECTIVE, GREEN)
        for when in _dates(words, _label(words, label, left), centres, year)
    ]
    if not rows:
        raise ValueError("the calendar prints no collection days")

    # The mixed waste cell: the lines between the row above and the street list.
    middle = _label(words, MIXED, left)
    upper = (_label(words, GREEN, left) + middle) / 2
    below = [w.y for w in words if w.text == _STREET_LIST and w.y < middle]
    lower = max(below, default=middle - (upper - middle)) + 1
    lines = [
        line.text
        for line in sorted(layout.lines, key=lambda line: -line.y)
        if line.page == 0 and lower < line.y < upper and line.x > left
    ]
    rule = _mixed_rule(lines, street)
    if rule is None:
        _LOGGER.warning("the mixed waste days are not understood: %s", lines)
        return rows
    weekday, since = rule
    printed = {when for when, _label_text in rows}
    new_year = datetime.date(year, 1, 1)
    first = max(new_year, since or new_year)
    when = first + datetime.timedelta((weekday - first.weekday()) % 7)
    while when.year == year:
        if when != new_year or when in printed:
            rows.append((when, MIXED))
        when += recurrence.WEEKLY
    return rows


class DunakesziCalendarParser(Parser["list[tuple[datetime.date, str]]"]):
    """Decode district calendars (one per year) into ``(date, label)`` rows.

    Reads the source's ``street`` param for the mixed waste day.
    """

    _layout = PdfWordLayoutParser(min_words=40)

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[tuple[datetime.date, str]]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        street = source.params.get("street") if source is not None else None
        return [
            row
            for item in responses
            for layout in self._layout(item, source)
            for row in read_calendar(layout, street)
        ]
