"""Reader for Hungarian calendars that print one row per day.

Zempléni ZHK (zhk.hu) and MTKSZ (mtksz.hu) publish text PDFs with the months
side by side and the days below each other. A letter code beside a day names
the waste collected on it::

    JANUÁR             FEBRUÁR            MÁRCIUS
    1 P  K             1 H                1 H
    2 Szo              2 K  K             2 K  K    Z
    6 Sze K  SZ        3 Sze K  SZ        3 Sze K  SZ

ZHK prints the year on one page, MTKSZ a half-year on each of two.

"K", "V" and "P" are weekdays as well as codes ("K" is Tuesday and mixed waste,
"V" Sunday and mixed waste), so :func:`read_day_grid` goes by position: a
column starts at the day number, the weekday follows it, codes come after that.
Every day of a month has to be there with its right weekday, which catches a
misread column and a wrong year.

The streets of a ZHK town
-------------------------
Seven towns of ZHK have several rounds in one grid, told apart by weekday, and
list the streets of each day below it::

    A VEGYES HULLADÉK GYŰJTÉSÉNEK UTCASZINTŰ BEOSZTÁSA:
    HÉTFŐ: Barátszer utca, Benczúr Gyula utca, ...
    KEDD, PÉNTEK: Honvéd út, ...
    A ZÖLD ÉS SZELEKTÍV HULLADÉK GYŰJTÉSÉNEK UTCASZINTŰ BEOSZTÁSA:
    HÉTFŐ: ...

:class:`StreetDays` keeps a street's weekdays per waste type. A type without a
list of its own is collected on the same days in the whole town. Waste types in
brackets after some streets ("Halászhomok, Páterhomok (szelektív)") limit the
row to those types; the "even week" printed beside them only repeats the grid.
A street on two lists of one type is a street that is split ("Rákóczi utca" in
Szerencs): the calendar does not say where, so the user has to add the day.

This module issues no requests.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.exceptions import (
    Localized,
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import IcsEvent, Parser, PdfTextFragment

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

MIXED = "vegyes"
SELECTIVE = "szelektív"
PAPER = "papír"
GREEN = "zöld"
BULKY = "lom"

_WEEKDAYS = ("H", "K", "Sze", "Cs", "P", "Szo", "V")
_YEAR = re.compile(r"(20\d\d)\.?")
# The most a day number is off its column, and the room a column has before it.
_ALIGNED = 4.0
_COLUMN = 8.0
_TREES_ONLY = "Csak fenyőfa"

_DAY_NAMES = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
_ANY_DAY = "|".join(_DAY_NAMES)
_TITLE_DAY = _ANY_DAY.upper()
_LIST_TITLE = re.compile(r"\bA ([^:]*?)\s+GYŰJTÉSÉNEK UTCASZINTŰ BEOSZTÁSA:")
_LIST_ROW = re.compile(
    rf"(?:PÁROS HÉT |PÁRATLAN HÉT )?\b((?:{_TITLE_DAY})(?:, (?:{_TITLE_DAY}))*):"
)
# "(kommunális, zöld-páros hét kedd)", but not "Kandó Kálmán utca (lakótelep)".
_LIMIT = re.compile(r"\(([^()]*(?:kommunális|szelektív|zöld)[^()]*)\)")
_TOWN_PART = re.compile(r"\s(\w+) városrész:")
# "Petőfi utca. Pósaházi utca" is a misprinted comma.
_SEPARATOR = re.compile(r",|(?<=utca)\.\s")
_CHOSEN_DAY = re.compile(
    rf"\s*\(((?:{_ANY_DAY})(?:,\s*(?:{_ANY_DAY}))*)\)\s*$", re.IGNORECASE
)
_TYPE_WORDS = {
    "vegyes": MIXED,
    "kommunális": MIXED,
    "szelektív": SELECTIVE,
    "zöld": GREEN,
}

# Streets that Sátoraljaújhely's two lists spell differently, as compared.
_SPELLINGS = {
    "bajza ut": "bajza utca",
    "bezerdi utca": "bezeredi utca",
    "erdos utca": "erdos imre utca",
    "koossuth ter": "kossuth ter",
}


class DayGrid(NamedTuple):
    """The marked days of one calendar, and the text lines below its grid."""

    year: int
    days: list[tuple[datetime.date, str]]
    notes: list[str]


def _lines(words: Iterable[PdfTextFragment]) -> list[str]:
    """The words as lines of text, top to bottom."""
    lines: list[list[PdfTextFragment]] = []
    for word in sorted(words, key=lambda word: -word.y):
        if lines and lines[-1][0].y - word.y < 2:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [
        " ".join(word.text for word in sorted(line, key=lambda word: word.x))
        for line in lines
    ]


def _page_days(
    words: Sequence[PdfTextFragment], year: int, codes: frozenset[str]
) -> tuple[list[tuple[datetime.date, str]], list[str]] | None:
    """The marked days and the lines below the grid of a page, if it has one."""
    heads = sorted(
        (word.x, month, word.y)
        for word in words
        if (month := recurrence.month(word.text, "hu")) and word.text[0].isupper()
    )
    # The months stand in one row; the notes may name others.
    top = max((y for _, _, y in heads), default=0.0)
    months = [month for _, month, y in heads if top - y < 2]
    if len(months) < 2:
        return None
    body = [word for word in words if word.y < top - 2]
    firsts = [
        word
        for word in body
        if word.text == "1"
        and any(
            other.text in _WEEKDAYS
            and 0 < other.x - word.x < 25
            and abs(other.y - word.y) < 2
            for other in body
        )
    ]
    first_row = max((word.y for word in firsts), default=0.0)
    starts = sorted(word.x for word in firsts if first_row - word.y < 2)
    if len(starts) != len(months):
        raise ValueError("the day columns of the calendar do not fit its months")

    marked: list[tuple[datetime.date, str]] = []
    bottom = first_row
    for index, (month, start) in enumerate(zip(months, starts, strict=True)):
        end = starts[index + 1] if index + 1 < len(starts) else float("inf")
        column = [w for w in body if start - _COLUMN < w.x < end - _COLUMN]
        numbers = [w for w in column if abs(w.x - start) < _ALIGNED]
        pitch = _pitch(numbers)
        when = datetime.date(year, month, 1)
        while when.month == month:
            level = first_row - (when.day - 1) * pitch
            number = next(
                (
                    word
                    for word in numbers
                    if word.text == str(when.day) and abs(word.y - level) < pitch / 2
                ),
                None,
            )
            row = sorted(
                (
                    word
                    for word in column
                    if number
                    and abs(word.y - number.y) < pitch / 2
                    and word.x > number.x
                ),
                key=lambda word: word.x,
            )
            if number is None or not row or row[0].text != _WEEKDAYS[when.weekday()]:
                raise ValueError(f"{when} is not in the calendar with its weekday")
            bottom = min(bottom, number.y)
            for word in row[1:]:
                if word.text in codes:
                    marked.append((when, word.text))
                elif not word.text.isdigit():  # (a number is the ISO week)
                    _LOGGER.warning("unknown mark %r on %s", word.text, when)
            when += datetime.timedelta(1)
    return marked, _lines(word for word in body if word.y < bottom - pitch / 2)


def _pitch(numbers: Sequence[PdfTextFragment]) -> float:
    """The distance of two rows, from the day numbers 1 and 28 of a column."""
    ys = {word.text: word.y for word in sorted(numbers, key=lambda word: word.y)}
    if "1" not in ys or "28" not in ys:
        raise ValueError("a month of the calendar has no day 1 or 28")
    return (ys["1"] - ys["28"]) / 27


def read_day_grid(response: Any, codes: Iterable[str]) -> DayGrid:
    """The days marked with one of ``codes`` in a calendar PDF."""
    layout = parsers.PdfWordLayoutParser(reading_order=False)(response)[0]
    years = [
        int(match[1]) for word in layout.words if (match := _YEAR.fullmatch(word.text))
    ]
    if not years:
        raise ValueError("the calendar PDF names no year")
    days: list[tuple[datetime.date, str]] = []
    notes: list[str] = []
    for page in sorted({word.page for word in layout.words}):
        found = _page_days(
            [word for word in layout.words if word.page == page],
            years[0],
            frozenset(codes),
        )
        if found:
            days += found[0]
            notes += found[1]
    if not days:
        raise ValueError("no marked day in the calendar PDF")
    return DayGrid(years[0], days, notes)


def _street_key(name: object) -> str:
    """A street name as compared: no case, accents or punctuation, "u." = "utca"."""
    key = re.sub(r"\bu\b", "utca", lookups.normalize_loose(name))
    return _SPELLINGS.get(key, key)


def _types(text: str) -> frozenset[str]:
    return frozenset(
        label for word, label in _TYPE_WORDS.items() if word in text.lower()
    )


class _Row(NamedTuple):
    """The streets of one list row, their weekdays and waste types."""

    types: frozenset[str]
    weekdays: tuple[int, ...]
    streets: tuple[str, ...]


def _names(text: str) -> tuple[str, ...]:
    """The street names of a row; those of a part of the town carry its name."""
    main, *parts = _TOWN_PART.split(f" {text}")
    names = [name.strip() for name in _SEPARATOR.split(main)]
    for part, streets in zip(parts[::2], parts[1::2], strict=True):
        names += [
            f"{part}, {name.strip()}"
            for name in _SEPARATOR.split(streets)
            if name.strip()
        ]
    return tuple(dict.fromkeys(name for name in names if name))


class StreetDays:
    """The street lists below the grid of a town, empty for a village."""

    def __init__(self, notes: Sequence[str]) -> None:
        self.rows: list[_Row] = []
        #: The waste types that have a list, so differ from street to street.
        self.types: frozenset[str] = frozenset()
        _, *lists = _LIST_TITLE.split(" ".join(notes))
        for title, text in zip(lists[::2], lists[1::2], strict=True):
            types = _types(title)
            if not types:
                raise ValueError(f"no waste type in the street list {title!r}")
            self.types |= types
            _, *rows = _LIST_ROW.split(text)
            for days, streets in zip(rows[::2], rows[1::2], strict=True):
                weekdays = tuple(
                    _DAY_NAMES.index(day.strip().lower()) for day in days.split(",")
                )
                *limited, rest = _LIMIT.split(streets)
                for names, limit in zip(limited[::2], limited[1::2], strict=True):
                    self.rows.append(_Row(_types(limit), weekdays, _names(names)))
                if rest.strip():
                    self.rows.append(_Row(types, weekdays, _names(rest)))

    def names(self) -> list[str]:
        """All listed streets."""
        return sorted({name for row in self.rows for name in row.streets})

    def weekdays(self, street: str) -> dict[str, tuple[int, ...]]:
        """``{waste type: weekdays}`` of a street, for the types with a list."""
        chosen = _CHOSEN_DAY.search(street)
        name = street[: chosen.start()] if chosen else street
        wanted = _street_key(name)
        rows = [
            row
            for row in self.rows
            if any(_street_key(listed) == wanted for listed in row.streets)
        ]
        if not rows:
            listed = self.names()
            near = [other for other in listed if _street_key(other).startswith(wanted)]
            raise SourceArgumentNotFoundWithSuggestions(
                "street", street, near or listed
            )
        found: dict[str, tuple[int, ...]] = {}
        for label in sorted(self.types):
            days = {row.weekdays for row in rows if label in row.types}
            if len(days) > 1 and chosen:
                day = tuple(
                    _DAY_NAMES.index(part.strip().lower())
                    for part in chosen[1].split(",")
                )
                days &= {day}
            if not days and not chosen:
                _LOGGER.warning(
                    "%s is missing from the street list for %s: no dates", street, label
                )
            if len(days) > 1 or (not days and chosen):
                options = sorted(
                    {row.weekdays for row in rows if label in row.types}
                ) or sorted({row.weekdays for row in rows})
                raise SourceArgAmbiguousWithSuggestions(
                    "street",
                    street,
                    [
                        f"{name} ({', '.join(_DAY_NAMES[day] for day in option)})"
                        for option in options
                    ],
                )
            found[label] = days.pop() if days else ()
        return found


class ZhkCalendarParser(Parser["list[IcsEvent]"]):
    """Read the calendars of one ZHK settlement, one PDF per year.

    A town that lists its streets needs the ``street``. A street missing from
    an older calendar has no dates of that year; missing from the newest it is
    unknown.
    """

    CODES: ClassVar[dict[str, str]] = {
        "K": MIXED,
        "SZ": SELECTIVE,
        "Z": GREEN,
        "Z+": GREEN,
    }

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        street = str((source.params.get("street") if source else None) or "").strip()
        grids = sorted(
            (read_day_grid(item, self.CODES) for item in responses),
            key=lambda grid: grid.year,
        )
        events: list[IcsEvent] = []
        for grid in grids:
            lists = StreetDays(grid.notes)
            weekdays: dict[str, tuple[int, ...]] = {}
            if lists.rows:
                if not street:
                    raise SourceArgumentRequiredWithSuggestions(
                        "street",
                        Localized(
                            "in this town the collection days depend on the street",
                            hu="Ezen a településen a gyűjtési napok utcánként eltérnek.",
                        ),
                        lists.names(),
                    )
                try:
                    weekdays = lists.weekdays(street)
                except SourceArgumentNotFoundWithSuggestions:
                    if grid is grids[-1]:
                        raise
                    continue
            for when, code in grid.days:
                label = self.CODES[code]
                if label not in weekdays or when.weekday() in weekdays[label]:
                    events.append(IcsEvent(when, label))
        return events


class MtkszCalendarParser(Parser["list[IcsEvent]"]):
    """Read the calendars of one MTKSZ settlement, one PDF per year.

    Marcali marks its mixed waste rounds with their own codes: "T" for blocks
    of flats, "1" to "3" for the districts. They need the ``district``.
    """

    CODES: ClassVar[dict[str, str]] = {
        "V": MIXED,
        "M": SELECTIVE,
        "P": PAPER,
        "Z": GREEN,
        "K": GREEN,
    }
    DISTRICTS = ("T", "1", "2", "3")
    _BULKY = "LOM"
    # "LOM: 7. sz. főúttól É-ra: 2026.04.17.; 7. sz. főúttól D-re: 2026.04.24."
    _PART = re.compile(r"([^:;]+):\s*(20\d\d)\.(\d\d)\.(\d\d)\.")

    def _part_dates(self, notes: Sequence[str]) -> dict[datetime.date, str]:
        """The part of a settlement each bulky waste date is for, if printed."""
        return {
            datetime.date(int(year), int(month), int(day)): part.strip()
            for note in notes
            if f"{self._BULKY}:" in note
            for part, year, month, day in self._PART.findall(
                note.split(f"{self._BULKY}:", 1)[1]
            )
        }

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        chosen = str((source.params.get("district") if source else None) or "")
        district = chosen.strip().upper()
        events: list[IcsEvent] = []
        for item in responses:
            grid = read_day_grid(item, [*self.CODES, *self.DISTRICTS, self._BULKY])
            districts = sorted({code for _, code in grid.days} & {*self.DISTRICTS})
            if districts and not district:
                raise SourceArgumentRequiredWithSuggestions(
                    "district",
                    Localized(
                        "the mixed waste days of this town depend on the district",
                        hu="Ezen a településen a vegyes hulladék napjai körzetenként eltérnek.",
                    ),
                    districts,
                )
            if districts and district not in districts:
                raise SourceArgumentNotFoundWithSuggestions(
                    "district", chosen, districts
                )
            parts = self._part_dates(grid.notes)
            for when, code in grid.days:
                if code == self._BULKY:
                    events.append(IcsEvent(when, BULKY, None, parts.get(when)))
                elif code == "K":
                    events.append(IcsEvent(when, GREEN, None, _TREES_ONLY))
                elif code in self.CODES:
                    events.append(IcsEvent(when, self.CODES[code]))
                elif code == district:
                    events.append(IcsEvent(when, MIXED))
        return events
