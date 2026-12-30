"""Reader for the calendar and the street list of Göd (godihulladek.hu).

Gödi Hulladékgazdálkodási Nonprofit Kft. publishes one PDF per year for the
whole town. Its table has a block per mixed waste weekday::

    Szállítási terület | Hulladék típusa    | Január        | Február | Március | ...
                       | szelektív          | 14, 28        | 11, 25  | 11, 25  |
    SZERDA             | zöldhulladék 120 L | fenyőfa 7, 21 |         |         |
                       | zöldhulladék 240 L | fenyőfa 7, 21 |         |         |

A household's garden waste bin holds 120 or 240 litres, and the larger one is
emptied less often. January is for Christmas trees only.

A second PDF, valid until it is replaced, lists the mixed waste weekday of every
street::

    2132 | ADY ENDRE UTCA           | Péntek
    2131 | BÉKE ÚT 1-20. és 2-24.   | Kedd
    2131 | BÉKE ÚT 29-TŐL és 26-TÓL | Csütörtök

A split street is a row per part. The parts of four streets are in a table of
house numbers at the end instead, with four columns for each of two weekdays;
they are named like the others here ("FÜZIKE UTCA 2-52, 1-39").

The last streets stand below "Kommunális hulladék esetén:" ("for mixed waste").
They are the district Nevelek, whose recyclables are collected on one weekday
in the whole district, as a sentence of the calendar says.

This module issues no requests.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any, NamedTuple

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import IcsEvent, Parser, PdfTextFragment

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

MIXED = "vegyes"
SELECTIVE = "szelektív"
GREEN = "zöldhulladék"
#: The garden waste bins in litres, the one emptied on most days first.
BINS = ("120", "240")

#: Part of the file name of the street list.
STREET_LIST = "napok-utca-szerint"

_TITLE = re.compile(r"(20\d\d)\. évi hulladéknaptár", re.IGNORECASE)
_DAY = re.compile(r"(\d{1,2})[.,]?")
_TREE = "fenyőfa"
_TREES_ONLY = "Csak fenyőfa"
_POSTCODE = re.compile(r"\d{4}")
_MIXED_ONLY = "Kommunális hulladék esetén"
_SPLIT = "bontva"
# "Nevelek városrész teljes szállítási területén, minden páratlan héten a hétfői napon."
_NEVELEK = re.compile(r"Nevelek városrész[^.]*?\ba (\w+)i napon", re.IGNORECASE)


def _lines(words: Iterable[PdfTextFragment]) -> list[list[PdfTextFragment]]:
    """The words of each text line, page by page and top to bottom."""
    lines: list[list[PdfTextFragment]] = []
    for word in sorted(words, key=lambda word: (word.page, -word.y)):
        if (
            lines
            and lines[-1][0].page == word.page
            and lines[-1][0].y - word.y < 5  # (rows are 14 points or more apart)
        ):
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda word: word.x) for line in lines]


def _text(line: Iterable[PdfTextFragment]) -> str:
    return " ".join(word.text for word in line)


def _words(response: Any) -> list[PdfTextFragment]:
    parser = parsers.PdfWordLayoutParser(reading_order=False, include_form_text=True)
    return parser(response)[0].words


class Street(NamedTuple):
    """The mixed waste weekday of a street, and whether it is in Nevelek."""

    weekday: int
    nevelek: bool


def read_streets(words: Sequence[PdfTextFragment]) -> dict[str, Street]:
    """``{printed name: street}`` of the street list."""
    streets: dict[str, Street] = {}
    split: set[str] = set()
    nevelek = False
    halves: list[int] = []
    for line in _lines(words):
        texts = [word.text for word in line]
        weekday = recurrence.weekday(texts[-1])
        if _text(line).startswith(_MIXED_ONLY):
            nevelek = True
        elif _POSTCODE.fullmatch(texts[0]):
            name = " ".join(texts[1:-1])
            if weekday is not None:
                streets[name] = Street(weekday, nevelek)
            elif texts[-1] == _SPLIT:
                split.add(name)
            else:
                raise ValueError(f"no weekday in the street list: {_text(line)!r}")
        elif len(texts) == 2 and weekday is not None:
            first = recurrence.weekday(texts[0])
            halves = [first, weekday] if first is not None else []
        elif len(texts) > 8 and texts[-8:][0].isdigit() and len(halves) == 2:
            name = " ".join(texts[:-8]).upper()
            split.discard(name)
            for day, part in zip(halves, (texts[-8:-4], texts[-4:]), strict=True):
                low, high, odd_low, odd_high = part
                streets[f"{name} {low}-{high}, {odd_low}-{odd_high}"] = Street(
                    day, nevelek
                )
    if not streets or split:
        raise ValueError(f"the street list is not understood: {sorted(split)}")
    return streets


def _street_key(name: object) -> str:
    """A street name as compared: no case, accents or punctuation, "u." = "utca"."""
    return re.sub(r"\bu\b", "utca", lookups.normalize_loose(name))


def find_street(streets: dict[str, Street], wanted: object) -> Street:
    """The street of this name, or an error listing the names that start like it."""
    key = _street_key(wanted)
    for name, street in streets.items():
        if _street_key(name) == key:
            return street
    near = [name for name in streets if key and _street_key(name).startswith(key)]
    raise SourceArgumentNotFoundWithSuggestions(
        "street", wanted, near or sorted(streets)
    )


class Calendar(NamedTuple):
    """One year: ``{(weekday, row label): [(date, is a tree day)]}``."""

    year: int
    rows: dict[tuple[int, str], list[tuple[datetime.date, bool]]]
    nevelek: int | None


def read_calendar(words: Sequence[PdfTextFragment]) -> Calendar:
    """The table of a year's calendar."""
    lines = _lines(words)
    text = " ".join(_text(line) for line in lines)
    title = _TITLE.search(text)
    head = next(
        (
            [(m, word.x) for word in line if (m := recurrence.month(word.text, "hu"))]
            for line in lines
            if "Január" in _text(line) and "December" in _text(line)
        ),
        [],
    )
    if title is None or [month for month, _ in head] != list(range(1, 13)):
        raise ValueError("no table of twelve months in the calendar of Göd")
    year = int(title[1])
    first = head[0][1] - (head[1][1] - head[0][1]) / 2

    rows: dict[tuple[int, str], list[tuple[datetime.date, bool]]] = {}
    page = next(word.page for word in words if word.text == "Január")
    top = next(word.y for word in words if word.text == "Január")
    table = [word for word in words if word.page == page and word.y < top - 5]
    labels = [
        (_label(line), line[0].y)
        for line in _lines(word for word in table if word.x < first)
        if _label(line)
    ]
    starts = [y for label, y in labels if label == SELECTIVE]
    weekdays = [
        (day, word.y)
        for word in table
        if word.x < first and (day := recurrence.weekday(word.text)) is not None
    ]
    if len(starts) != len(weekdays) or len(labels) != len(starts) * (1 + len(BINS)):
        raise ValueError("the blocks of the calendar of Göd are not understood")
    for label, level in labels:
        # A block starts with its recyclables row; the weekday is beside it.
        start = min(y for y in starts if y >= level)
        weekday = max((y, day) for day, y in weekdays if y < start)[1]
        dates = []
        cells = [w for w in table if w.x > first and abs(w.y - level) < 5]
        trees = {_month(head, word) for word in cells if word.text == _TREE}
        for word in cells:
            if word.text == _TREE:
                continue
            number = _DAY.fullmatch(word.text)
            if number is None:
                raise ValueError(f"unknown text in the calendar: {word.text!r}")
            month = _month(head, word)
            dates.append((datetime.date(year, month, int(number[1])), month in trees))
        on_day = sum(when.weekday() == weekday for when, _ in dates)
        # (A holiday may move one; a misread column would move most.)
        if on_day < 0.8 * len(dates) or not dates:
            raise ValueError(f"the {label} dates do not fit their weekday")
        rows[weekday, label] = sorted(dates)
    note = _NEVELEK.search(text)
    return Calendar(year, rows, recurrence.weekday(note[1]) if note else None)


def _label(line: Sequence[PdfTextFragment]) -> str:
    """The waste type of a row: "szelektív", or the litres of the garden bin."""
    texts = [word.text for word in line]
    if SELECTIVE in texts:
        return SELECTIVE
    return next((bin_ for bin_ in BINS if GREEN in texts and bin_ in texts), "")


def _month(head: Sequence[tuple[int, float]], word: PdfTextFragment) -> int:
    return min(head, key=lambda column: abs(column[1] - word.x))[0]


class GodCalendarParser(Parser["list[IcsEvent]"]):
    """Read the street list and the calendars, one response each.

    Mixed waste is collected every week on the street's weekday. On 1 January
    only if the calendar has another collection on that day.
    """

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        params = source.params if source is not None else {}
        responses = response if isinstance(response, (list, tuple)) else [response]
        documents = [_words(item) for item in responses]
        lists = [words for words in documents if not _TITLE.search(_text(words[:200]))]
        if len(lists) != 1:
            raise ValueError("the street list of Göd is missing")
        street = find_street(read_streets(lists[0]), params.get("street"))
        litres = str(params.get("green_bin_volume") or BINS[0])
        events: list[IcsEvent] = []
        for words in documents:
            if words is lists[0]:
                continue
            year, rows, nevelek = read_calendar(words)
            selective = (
                nevelek if street.nevelek and nevelek is not None else street.weekday
            )
            marked = [
                *((when, SELECTIVE, None) for when, _ in rows[selective, SELECTIVE]),
                *(
                    (when, GREEN, _TREES_ONLY if tree else None)
                    for when, tree in rows[street.weekday, litres]
                ),
            ]
            events += [
                IcsEvent(when, label, None, note) for when, label, note in marked
            ]
            when = datetime.date(year, 1, 1)
            when += datetime.timedelta((street.weekday - when.weekday()) % 7)
            if when == datetime.date(year, 1, 1) and when not in {m[0] for m in marked}:
                when += recurrence.WEEKLY
            while when.year == year:
                events.append(IcsEvent(when, MIXED))
                when += recurrence.WEEKLY
        return sorted(events, key=lambda event: event.date)
