"""Geometric reader for the MOHU-template Hungarian annual waste calendar.

Since 2023 the local collectors working for the national concessionaire MOHU
publish one PDF per settlement in a common PowerPoint template: the heading
"2026. évi hulladéknaptár - <Település>", a table with a column per month
(twelve, or six in a half-year calendar) and a row per separately collected
waste type ("szelektív", "zöldhulladék"), each cell listing days ("8, 22",
"05,") or full dates ("01.06."), and below it the weekday of the weekly mixed
waste round ("Vegyes hulladékgyűjtési nap: SZERDA").

:mod:`HuWasteCalendar` reads the same template from the PDF's layout text, one
table row per text line. That is not enough where cells wrap onto several
lines, the row label is printed once in the middle of a tall cell, the text
order of the PDF is reversed, or a town prints one row per district. This
module reads the table by geometry instead: words are assigned to a month by
the nearest month header and to a row by the table cell rectangle the row label
sits in (by the midpoint between labels where the row has no cell rectangle).

Rules:

* A two-day window ("09-10") is the first day, when the bin must be out.
* The mixed waste day is expanded weekly over the period the calendar covers.
  Where it depends on the street (several weekdays, "Szerződés szerint") it is
  left out.
* Towns split into districts or collection programmes print one row per
  district ("Kisterenye" / "Nagybátony, Maconka"; "Szelektív A. program";
  "Vizslás-Újlak- CSÜTÖRTÖK"). The ``district`` parameter picks the user's
  rows; several names are separated by ";". A row printed under the
  settlement's own name is the default for a waste type no given name matches.
  The district is carried on each event as its description.
* A row with more collections in a month than one household can have (a
  town-wide list whose street plan is on another page) is rejected.

:class:`GridCalendarParser` returns ``IcsEvent`` records labelled
:data:`MIXED`, :data:`SELECTIVE` and :data:`GREEN` for an ``ICSTransformer``.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentException,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )

MIXED = "Vegyes"
SELECTIVE = "Szelektív"
GREEN = "Zöldhulladék"

# The year in the PDF heading: "2026. évi hulladéknaptár", "2025. 1. féléves".
_PDF_YEAR = re.compile(
    r"(20\d\d)\.\s*(?:(?:[12]|I{1,2})\.\s*)?(?:fél)?év", re.IGNORECASE
)
# The settlement as the PDF heading prints it: "hulladéknaptár – Szirák".
_PDF_TITLE = re.compile(r"hulladéknaptár\s*[-–]\s*(\S[^\n]*)", re.IGNORECASE)
# The weekly mixed-waste day under the table (older calendars: "KOMMUNÁLIS").
_MIXED_DAY = re.compile(
    r"(?:Vegyes\s+hulladékgyűjtési|Kommunális\s+hulladék\s+gyűjtési)\s+nap\s*:?"
    r"(.{0,160})",
    re.IGNORECASE | re.DOTALL,
)
_MIXED_DAY_END = re.compile(
    r"Kérjük|Szolgáltató|Utca|Lomtalanítás|Hulladékudvar", re.IGNORECASE
)
_FULL_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.")
_DAY = re.compile(r"\d{1,2}")
# Header words of the table's label columns (not districts).
_LABEL_WORDS = {
    "telepules",
    "telepulesresz",
    "tele",
    "pules",
    "neve",
    "hulladek",
    "tipusa",
    "s",
}
# More collections of one type than this in a month is a town-wide list.
_MAX_PER_MONTH = 6


def _loose(text: str) -> str:
    return lookups.normalize_loose(text)


def _letters(text: str) -> str:
    return _loose(text).replace(" ", "")


@dataclass
class _Row:
    waste_type: str
    label: PdfTextFragment
    y0: float
    y1: float
    group: str = ""


@dataclass
class Document:
    year: int
    first: datetime.date
    last: datetime.date
    rows: list[tuple[datetime.date, str, str]] = field(default_factory=list)
    town_wide: bool = False


def _type_of(text: str) -> str | None:
    word = _loose(text)
    if word.startswith("szelektiv"):
        return SELECTIVE
    if word.startswith("zoldhulladek"):
        return GREEN
    return None


def _month_of(text: str) -> int | None:
    word = text.strip(".:,")
    if not 3 <= len(word) <= 10:
        return None
    return recurrence.month(word, "hu", abbreviated=True)


def _cell(item: PdfTextFragment, vectors: Sequence[PdfVector]) -> PdfVector | None:
    """The smallest table cell rectangle containing a word."""
    around = [
        v
        for v in vectors
        if v.x0 - 1 <= item.x <= v.x1 + 1 and v.y0 - 1 <= item.y <= v.y1 + 1
    ]
    return min(around, key=lambda v: (v.x1 - v.x0) * (v.y1 - v.y0), default=None)


def _month_columns(words: Sequence[PdfTextFragment]) -> list[tuple[float, int]]:
    """The month header: [(x, month)] for twelve (or six) consecutive months."""
    months = [(w, m) for w in words if (m := _month_of(w.text))]
    for word, _month in months:
        found: dict[int, float] = {}
        for other, month in months:
            if abs(other.y - word.y) < 12:
                found.setdefault(month, other.x)
        columns = sorted((x, month) for month, x in found.items())
        order = [month for _x, month in columns]
        if order in (list(range(1, 13)), list(range(1, 7)), list(range(7, 13))):
            return columns
    return []


def _rows(
    words: Sequence[PdfTextFragment],
    vectors: Sequence[PdfVector],
    header_y: float,
    data_left: float,
    settlement: set[str],
) -> list[_Row]:
    label_area = [w for w in words if w.x < data_left and w.y < header_y - 2]
    # The table's left edge is its first header cell; text further left is a
    # sidebar ("Vegyes hulladékgyűjtési nap: Szerződés szerint" in Jászberény).
    header_cells = [
        w.x
        for w in words
        if w.x < data_left
        and abs(w.y - header_y) < 15
        and _letters(w.text) in _LABEL_WORDS
    ]
    left = min(header_cells) - 30 if header_cells else float("-inf")
    # The table ends where the mixed-waste note below it starts; that line also
    # carries "reggel 6 óráig" further right, which is not a day.
    footer = [
        w.y
        for w in label_area
        if w.x >= left and _loose(w.text).startswith(("vegyes", "kommunalis"))
    ]
    bottom = max(footer) + 6 if footer else float("-inf")

    labels = sorted(
        (w for w in label_area if bottom < w.y and _type_of(w.text)),
        key=lambda w: -w.y,
    )
    rows: list[_Row] = []
    for index, label in enumerate(labels):
        cell = _cell(label, vectors)
        if cell is not None and cell.y1 - cell.y0 < 150:
            y0, y1 = cell.y0, cell.y1
        else:
            above = labels[index - 1].y if index else header_y
            below = labels[index + 1].y if index + 1 < len(labels) else label.y - 60
            y0, y1 = (label.y + below) / 2, (label.y + above) / 2
        rows.append(_Row(_type_of(label.text) or "", label, max(y0, bottom), y1))
    for upper, lower in pairwise(rows):
        if upper.y0 < lower.y1:
            upper.y0 = lower.y1 = (upper.label.y + lower.label.y) / 2

    # A row's district: the other label-column words whose cell covers the row
    # label (a cell covering every row is the settlement name), or, without a
    # cell, that lie in the row's band.
    for row in rows:
        parts = []
        for word in label_area:
            if word is row.label or word.x < left or word.y <= bottom:
                continue
            if _letters(word.text) in _LABEL_WORDS:
                continue
            cell = _cell(word, vectors)
            if cell is None:
                if not row.y0 - 1 <= word.y <= row.y1 + 1:
                    continue
            elif not cell.y0 - 1 <= row.label.y <= cell.y1 + 1 or (
                len(rows) > 1
                and all(cell.y0 - 1 <= r.label.y <= cell.y1 + 1 for r in rows)
            ):
                continue
            parts.append(word)
        parts.sort(key=lambda w: (-round(w.y), w.x))
        group = " ".join(w.text for w in parts).strip(" ,;:-")
        # The settlement name wrapped onto two lines ("Pusztam-" "onostor").
        if not _letters(group) or any(_letters(group) in name for name in settlement):
            group = ""
        else:
            group = " ".join(
                part for part in group.split() if _letters(part) not in settlement
            ).strip(" ,;:-")
        row.group = group
    return rows


def _cell_dates(text: str, year: int, month: int) -> list[datetime.date]:
    if _FULL_DATE.search(text):  # "01.06., 01.20."
        pairs = [(int(m), int(d)) for m, d in _FULL_DATE.findall(text)]
    else:
        # "09-10": a two-day window, the bin goes out on the first day;
        # "30-" / "-01": a window running into the next month.
        text = re.sub(r"(\d{1,2})\s*-\s*\d{1,2}", r"\1", text)
        text = re.sub(r"(?<![\d.])-\s*\d{1,2}", " ", text)
        pairs = [(month, int(day)) for day in _DAY.findall(text)]
    dates = []
    for m, d in pairs:
        try:
            dates.append(datetime.date(year, m, d))
        except ValueError:
            continue  # a stray number, not a day
    return dates


def _read_table(
    words: Sequence[PdfTextFragment],
    vectors: Sequence[PdfVector],
    document: Document,
    settlement: set[str],
) -> None:
    columns = _month_columns(words)
    if not columns:
        return
    header_y = max(w.y for w in words if _month_of(w.text) == columns[0][1])
    spacing = (columns[-1][0] - columns[0][0]) / (len(columns) - 1)
    data_left = columns[0][0] - spacing / 2
    data_right = columns[-1][0] + spacing / 2
    document.first = datetime.date(document.year, columns[0][1], 1)
    document.last = (
        datetime.date(document.year + 1, 1, 1)
        if columns[-1][1] == 12
        else datetime.date(document.year, columns[-1][1] + 1, 1)
    ) - datetime.timedelta(days=1)

    rows = _rows(words, vectors, header_y, data_left, settlement)
    cells: dict[tuple[int, int], list[PdfTextFragment]] = {}
    for word in words:
        if not data_left < word.x < data_right or word.y >= header_y - 2:
            continue
        if not re.search(r"\d", word.text):
            continue
        index = next(
            (i for i, r in enumerate(rows) if r.y0 - 1 <= word.y <= r.y1 + 1), None
        )
        if index is not None:
            month = min(columns, key=lambda column: abs(column[0] - word.x))[1]
            cells.setdefault((index, month), []).append(word)

    found: list[tuple[datetime.date, str, str]] = []
    for (index, month), cell_words in cells.items():
        cell_words.sort(key=lambda w: (-round(w.y), w.x))
        text = " ".join(w.text for w in cell_words)
        for when in _cell_dates(text, document.year, month):
            found.append((when, rows[index].waste_type, rows[index].group))

    per_month: dict[tuple[str, str, int], int] = {}
    for when, kind, group in set(found):
        key = (kind, group, when.month)
        per_month[key] = per_month.get(key, 0) + 1
    town_wide = {(k, g) for (k, g, _m), n in per_month.items() if n > _MAX_PER_MONTH}
    document.town_wide = document.town_wide or bool(town_wide)
    document.rows.extend(r for r in found if (r[1], r[2]) not in town_wide)


def _read_mixed(text: str, document: Document, settlement: set[str]) -> None:
    match = _MIXED_DAY.search(text)
    if not match:
        return
    note = re.sub(r"\s+", " ", _MIXED_DAY_END.split(match[1], maxsplit=1)[0])
    day_pattern = "|".join(recurrence.weekday_names("hu"))
    # "Vizslás- PÉNTEK, Vizslás-Újlak- CSÜTÖRTÖK": a weekday per district.
    rules: list[tuple[str, int | None]] = [
        (name.strip(), recurrence.weekday(day, "hu"))
        for name, day in re.findall(
            rf"([^,]+?)\s*-\s*({day_pattern})\b", note, re.IGNORECASE
        )
    ]
    if not rules:
        found = {
            recurrence.weekday(day, "hu")
            for day in re.findall(rf"\b({day_pattern})\b", note, re.IGNORECASE)
        }
        if len(found) != 1:
            return  # the day depends on the street
        rules = [("", found.pop())]
    for name, weekday in rules:
        if weekday is None:
            continue
        group = "" if _letters(name) in settlement else name
        start = recurrence.next_weekday(weekday, on_or_after=document.first)
        for when in recurrence.recurring_within(
            start,
            datetime.timedelta(weeks=1),
            not_before=document.first,
            until=document.last,
        ):
            document.rows.append((when, MIXED, group))


def read_document(layout: PdfWordLayout, settlement_param: str) -> Document:
    text = "\n".join(line.text for line in layout.lines)
    year = _PDF_YEAR.search(text)
    if not year:
        raise ValueError("the calendar PDF names no year")
    title = _PDF_TITLE.search(text)
    names = [settlement_param, title[1] if title else ""]
    settlement = {
        _letters(part)
        for name in names
        for part in [name, *re.split(r"[\s,-]+", name)]
        if _letters(part)
    }
    document = Document(
        int(year[1]),
        datetime.date(int(year[1]), 1, 1),
        datetime.date(int(year[1]), 12, 31),
    )
    for page in sorted({word.page for word in layout.words}):
        words = [w for w in layout.words if w.page == page]
        vectors = [
            v
            for v in layout.vectors
            if v.page == page and 3 < v.y1 - v.y0 < 200 and v.x1 - v.x0 > 3
        ]
        _read_table(words, vectors, document, settlement)
    _read_mixed(text, document, settlement)
    return document


def choose_districts(
    rows: list[tuple[datetime.date, str, str]],
    wanted: str | None,
    argument: str = "district",
) -> list[tuple[datetime.date, str, str]]:
    """Keep each waste type's rows for the configured district(s)."""
    names = [_loose(name) for name in (wanted or "").split(";") if _loose(name)]
    keep: set[tuple[str, str]] = set()
    for kind in sorted({kind for _when, kind, _group in rows}):
        groups = sorted({group for _when, k, group in rows if k == kind})
        if len(groups) == 1:
            keep.add((kind, groups[0]))
            continue
        named = [g for g in groups if g]
        if not names:
            if "" in groups:
                keep.add((kind, ""))
                continue
            raise SourceArgumentRequiredWithSuggestions(
                argument, f"the {kind} collection differs by district", named
            )
        matched = [
            g
            for g in named
            if any(re.search(rf"\b{re.escape(n)}\b", _loose(g)) for n in names)
        ]
        if len(matched) > 1:
            raise SourceArgAmbiguousWithSuggestions(argument, wanted, matched)
        if matched:
            keep.add((kind, matched[0]))
        elif "" in groups:
            keep.add((kind, ""))
        else:
            raise SourceArgumentNotFoundWithSuggestions(argument, wanted, named)
    return [row for row in rows if (row[1], row[2]) in keep]


def current_calendars(
    calendars: Mapping[str, Mapping[int, str]],
    value: object,
    *,
    argument: str = "municipality",
) -> list[str]:
    """The calendar URLs of one settlement from this year on, oldest first.

    For a ``Lookup`` pick that has collected an index page's calendars as
    ``{settlement name: {year: url}}``. The name is matched ignoring case,
    accents and punctuation; a miss raises
    ``SourceArgumentNotFoundWithSuggestions`` listing the settlements. Next
    year's calendar is included as soon as it is published. When nothing is
    current (this year's calendar is not out yet) the newest one is returned.
    """
    by_year = lookups.resolve(
        {name: years for name, years in calendars.items() if years},
        value,
        argument=argument,
        normalize=lookups.normalize_loose,
    )
    this_year = datetime.date.today().year
    current = [by_year[year] for year in sorted(by_year) if year >= this_year]
    return current or [by_year[max(by_year)]]


class GridCalendarParser(Parser["list[IcsEvent]"]):
    """Decode MOHU-template calendar PDF(s) into ``IcsEvent`` records.

    Accepts one response or a list of responses (one PDF per year or
    half-year). Each PDF is read on its own and the events are concatenated.

    Args:
        municipality: name of the source parameter holding the settlement
            (used to tell the settlement's own row from district rows).
        district: name of the optional source parameter selecting district
            rows, or ``None`` when the source has no such parameter.
        min_words: minimum number of words a calendar PDF must contain.
    """

    def __init__(
        self,
        *,
        municipality: str = "municipality",
        district: str | None = "district",
        min_words: int = 50,
    ) -> None:
        self.municipality = municipality
        self.district = district
        self.layout = parsers.PdfWordLayoutParser(min_words=min_words)

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        params = source.params if source is not None else {}
        wanted = params.get(self.district) if self.district else None
        responses = response if isinstance(response, (list, tuple)) else [response]
        events: list[IcsEvent] = []
        for item in responses:
            for layout in self.layout(item, source):
                document = read_document(layout, params.get(self.municipality) or "")
                if not document.rows and document.town_wide:
                    raise SourceArgumentException(
                        self.municipality,
                        "This town's calendar lists the collection days of the "
                        "whole town, with a street plan on a separate page; "
                        "street-level schedules are not supported.",
                    )
                for when, kind, group in choose_districts(
                    document.rows, wanted, self.district or "district"
                ):
                    events.append(IcsEvent(when, kind, None, group or None))
        return events
