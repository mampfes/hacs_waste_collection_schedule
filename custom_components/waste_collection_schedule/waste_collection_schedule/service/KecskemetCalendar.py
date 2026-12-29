"""Reader for the waste calendar of Kecskemét (DTKH Nonprofit Kft.).

DTKH's other settlements have a table per collection weekday. Kecskemét's lists
the districts of the town, one table for recyclables and one for garden waste::

    SZELEKTÍV ... - VÁROSRÉSZ       | NAP   | JANUÁR | FEBRUÁR | ...
    PETŐFIVÁROS,SZELEIFALU,ÚRIHEGY, | HÉTFŐ | 11,25, | 8,22,   | ...
    TÁRSASHÁZI: BELVÁROS            | SZERDA| 6,20   | 3,17,   | ...

    VÁROSRÉSZ                       | NAP   | JANUÁR CSAK FENYŐ | FEBRUÁR | ...

"TÁRSASHÁZI" rows are for blocks of flats and are districts of their own here
("Társasházi Belváros"); they have no garden waste row. The day and the dates
stand on the last line of a row. January's garden waste days are for Christmas
trees only.

The calendar does not say on which weekday a household's mixed waste goes, only
"on the usual days", so the user may add it: "Petőfiváros (szerda)".

This module issues no requests.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Iterator, Sequence
from itertools import combinations
from typing import NamedTuple

from waste_collection_schedule import lookups, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import PdfTextFragment

_LOGGER = logging.getLogger(__name__)

TOWN = "Kecskemét"
_WORKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek")
SELECTIVE = "selective"
GREEN = "green"
TREE = "tree"
MIXED = "mixed"

_TITLE_YEAR = re.compile(r"(20\d\d)\.")
_FLATS = "tarsashazi"
_DAYS = re.compile(r"\s*\(([^()]*)\)\s*$")
# Printed names that are misspelt or run together, as compared by _key.
_NAMES = {
    "hetenykulsobelsonyir": ("Hetény", "Külsőnyír", "Belsőnyír"),
    "kulsobelsonyir": ("Külsőnyír", "Belsőnyír"),
    "kossuthveros": ("Kossuthváros",),
    "homobanya": ("Homokbánya",),
    "halasiiutihobbik": ("Halasi Úti Hobbik",),
}


class District(NamedTuple):
    """A district as printed first, and its ``{waste type: dates}``."""

    name: str
    dates: dict[str, list[datetime.date]]


def _key(name: object) -> str:
    """A name as compared: no case, accents, punctuation or spaces."""
    return lookups.normalize_loose(name).replace(" ", "")


def _names(lines: Sequence[str]) -> list[str]:
    """The districts of a row. Lines wrap inside names, also without a hyphen."""
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    prefix = ""
    if _key(text).startswith(_FLATS):
        prefix = "Társasházi "
        text = re.sub(r"^\S+\s*:?\s*", "", text)
    names: list[str] = []
    for part in text.split(","):
        if key := _key(part):
            names += _NAMES.get(key, (part.strip(" .").title(),))
    return [f"{prefix}{name}" for name in names]


def _cell_dates(
    words: Sequence[PdfTextFragment],
    months: Sequence[tuple[int, float]],
    year: int,
    weekday: int,
) -> list[datetime.date]:
    dates = []
    for word in words:
        month = min(months, key=lambda column: abs(column[1] - word.x))[0]
        dates += [
            datetime.date(year, month, int(day))
            for day in re.findall(r"\d+", word.text)
        ]
    right = sorted(date for date in dates if date.weekday() == weekday)
    # (A misread column would put most dates on another weekday.)
    if len(right) < 0.8 * len(dates) or len({date.month for date in right}) != 12:
        raise ValueError("the dates of a row do not fit its weekday")
    for date in set(dates) - set(right):
        _LOGGER.warning("%s is not on the weekday of its row: left out", date)
    return right


def read_districts(
    words: Sequence[PdfTextFragment],
) -> tuple[int, dict[str, District]]:
    """The year and ``{compared name: district}`` of a calendar."""
    heads = sorted(
        (word for word in words if word.text == "NAP"), key=lambda word: -word.y
    )
    if len(heads) != 2:
        raise ValueError("the calendar of Kecskemét does not have two tables")
    words = [word for word in words if word.page == heads[0].page]
    months = [
        (month, word.x)
        for word in words
        if abs(word.y - heads[0].y) < 3 and (month := recurrence.month(word.text, "hu"))
    ]
    year = next(
        (int(m[1]) for word in words if (m := _TITLE_YEAR.fullmatch(word.text))), None
    )
    if year is None or [month for month, _ in sorted(months)] != list(range(1, 13)):
        raise ValueError("the calendar of Kecskemét has no year or month row")

    days = sorted(
        (
            (word, weekday)
            for word in words
            if abs(word.x - heads[0].x) < 15
            and (weekday := recurrence.weekday(word.text)) is not None
        ),
        key=lambda item: -item[0].y,
    )
    # The first month column is wide enough to divide text, day and dates.
    first = min(x for _, x in months)
    left = heads[0].x - (first - heads[0].x) / 2
    districts: dict[str, District] = {}
    top = heads[0].y
    for word, weekday in days:
        green = word.y < heads[1].y
        if green and top > heads[1].y:
            top = heads[1].y
        lines: dict[float, list[PdfTextFragment]] = {}
        for text in words:
            if text.x < left and word.y - 3 < text.y < top - 3:
                lines.setdefault(round(text.y), []).append(text)
        names = _names(
            [
                " ".join(t.text for t in sorted(lines[y], key=lambda t: t.x))
                for y in sorted(lines, reverse=True)
            ]
        )
        if not names:
            raise ValueError("a row of the calendar of Kecskemét names no district")
        cells = [w for w in words if w.x > first - 20 and abs(w.y - word.y) < 3]
        dates = _cell_dates(cells, months, year, weekday)
        for name in names:
            district = districts.setdefault(_key(name), District(name, {}))
            if green:
                district.dates[TREE] = [date for date in dates if date.month == 1]
                district.dates[GREEN] = [date for date in dates if date.month != 1]
            else:
                district.dates[SELECTIVE] = dates
        top = word.y
    return year, districts


def _with_weekdays(name: str) -> list[str]:
    """The answers a district can be given as.

    The calendar does not tell the mixed waste day, so it is a part of the
    answer. Blocks of flats ("Társasházi Belváros") are served twice a week.
    """
    answers = [name, *(f"{name} ({day})" for day in _WORKDAYS)]
    if name.casefold().startswith("társasház"):
        answers += [
            f"{name} ({', '.join(pair)})" for pair in combinations(_WORKDAYS, 2)
        ]
    return answers


def read_kecskemet(
    words: Sequence[PdfTextFragment], district: object
) -> Iterator[tuple[datetime.date, str]]:
    """The collections of a district, with those of the weekdays added to it."""
    year, districts = read_districts(words)
    suggestions = sorted(item.name for item in districts.values())
    wanted = str(district or "").strip()
    if not wanted:
        raise SourceArgumentRequiredWithSuggestions(
            "district",
            "in Kecskemét the collection days depend on the district",
            [answer for name in suggestions for answer in _with_weekdays(name)],
        )
    chosen = _DAYS.search(wanted)
    found = districts.get(_key(wanted[: chosen.start()] if chosen else wanted))
    if found is None:
        raise SourceArgumentNotFoundWithSuggestions("district", wanted, suggestions)
    for label, dates in found.dates.items():
        yield from ((date, label) for date in dates)
    if chosen is None:
        return
    for name in filter(None, re.split(r"[,\s]+", chosen[1])):
        weekday = recurrence.weekday(name)
        if weekday is None:
            raise SourceArgumentNotFoundWithSuggestions(
                "district",
                wanted,
                [f"{found.name} ({day})" for day in _WORKDAYS],
            )
        date = datetime.date(year, 1, 1)
        date += datetime.timedelta((weekday - date.weekday()) % 7)
        while date.year == year:
            yield date, MIXED
            date += recurrence.WEEKLY
