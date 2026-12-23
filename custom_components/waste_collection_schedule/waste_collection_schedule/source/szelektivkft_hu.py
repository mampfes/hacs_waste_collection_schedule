"""Szelektív Nonprofit Kft. (Hatvan, Hungary).

Szelektív serves about 180 settlements in Heves, Nógrád, Jász-Nagykun-Szolnok
and Pest county. The settlement list (``/telepulesek``) links one page per
settlement (``/telepules/<slug>``), and each settlement page links its waste
calendars as documents named in the link text: "Szirák – 2026. évi
hulladéknaptár", or two half-year calendars ("2025. I. félévi hulladéknaptár").
The document URLs (``/megtekintes/<id>``) carry no year, so the calendars are
picked by their link text, from the current year on (next year's calendar is
read as soon as it is linked).

Every calendar is a PowerPoint-style PDF table: a column per month (twelve, or
six in a half-year calendar), a row per waste type ("szelektív",
"zöldhulladék"), each cell listing days ("8, 22", "05,") or full dates ("01.06.",
in some towns). Cells wrap onto several text lines and the row label is printed
once in the middle of a tall cell, so the table is read geometrically: words are
assigned to a month by the nearest month header and to a row by the table cell
rectangle the row label sits in (by the midpoint between labels where the row
has no cell rectangle). A two-day window ("09-10") is the first day, when the
bin must be out.

The mixed waste (vegyes) day is printed below the table as a weekday
("Vegyes hulladékgyűjtési nap: SZERDA") and is expanded weekly over the period
the calendar covers. Where it depends on the street (several weekdays, or
"Szerződés szerint") it is left out.

Towns split into districts or collection programmes print one row per district
(Bátonyterenye: "Kisterenye" / "Nagybátony, Maconka"; Jászberény: "Szelektív
A. program", "Zöldhulladék 3. program"; Vizslás: "Vizslás-Újlak- CSÜTÖRTÖK").
The optional ``district`` parameter picks the user's rows; several names are
separated by ";" ("B. program; 3. program"). A row printed under the
settlement's own name is the default for a waste type no given name matches.
The district is carried on each collection as its description.

Eger and Hatvan print every day the trucks run anywhere in town (up to ten a
month), with the street plan on a later page. That is not one household's
schedule, so those rows are rejected rather than returned.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, recurrence, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentException,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import PdfTextFragment, PdfVector, PdfWordLayout
from waste_collection_schedule.service.ICS import IcsEvent
from waste_collection_schedule.transformers import ICSTransformer

_SETTLEMENTS_URL = "https://szelektivkft.hu/telepulesek"

_MIXED = "Vegyes"
_SELECTIVE = "Szelektív"
_GREEN = "Zöldhulladék"

# "Szirák – 2026. évi hulladéknaptár", "Szirák – 2025. II. félévi hulladéknaptár".
_CALENDAR_LINK = re.compile(
    r"(20\d\d)\.\s*(?:I{1,2}\.\s*)?(?:fél)?évi\s+hulladéknaptár", re.IGNORECASE
)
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


# --------------------------------------------------------------------------
# Lookup pick (pure: it only reads the reply the declared request got)
# --------------------------------------------------------------------------


def _calendar_links(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The settlement page's calendars from this year on (else the newest year)."""
    by_year: dict[int, list[tuple[int, str]]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _CALENDAR_LINK.search(anchor.get_text(" ", strip=True))
        if not match:
            continue
        url = urljoin(str(response.url), str(anchor["href"]))
        links = by_year.setdefault(int(match[1]), [])
        if all(url != known for _number, known in links):
            number = re.search(r"(\d+)/?$", url)
            links.append((int(number[1]) if number else 0, url))
    if not by_year:
        raise ValueError(f"no waste calendar linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    # A year has one calendar, or two half-year calendars.
    return [url for year in years for _number, url in sorted(by_year[year])]


# --------------------------------------------------------------------------
# Reading the PDF table
# --------------------------------------------------------------------------


@dataclass
class _Row:
    waste_type: str
    label: PdfTextFragment
    y0: float
    y1: float
    group: str = ""


@dataclass
class _Document:
    year: int
    first: datetime.date
    last: datetime.date
    rows: list[tuple[datetime.date, str, str]] = field(default_factory=list)
    town_wide: bool = False


def _type_of(text: str) -> str | None:
    word = _loose(text)
    if word.startswith("szelektiv"):
        return _SELECTIVE
    if word.startswith("zoldhulladek"):
        return _GREEN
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
    document: _Document,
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


def _read_mixed(text: str, document: _Document, settlement: set[str]) -> None:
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
            document.rows.append((when, _MIXED, group))


def _read_document(layout: PdfWordLayout, settlement_param: str) -> _Document:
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
    document = _Document(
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


def _choose_districts(
    rows: list[tuple[datetime.date, str, str]], wanted: str | None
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
                "district", f"the {kind} collection differs by district", named
            )
        matched = [
            g
            for g in named
            if any(re.search(rf"\b{re.escape(n)}\b", _loose(g)) for n in names)
        ]
        if len(matched) > 1:
            raise SourceArgAmbiguousWithSuggestions("district", wanted, matched)
        if matched:
            keep.add((kind, matched[0]))
        elif "" in groups:
            keep.add((kind, ""))
        else:
            raise SourceArgumentNotFoundWithSuggestions("district", wanted, named)
    return [row for row in rows if (row[1], row[2]) in keep]


def _read_calendar(
    layouts: Iterable[PdfWordLayout], source: BaseSource
) -> list[IcsEvent]:
    """One calendar PDF's collections, as (date, type) events with the district."""
    events = []
    for layout in layouts:
        document = _read_document(layout, source.params["municipality"])
        if not document.rows and document.town_wide:
            raise SourceArgumentException(
                "municipality",
                "This town's calendar lists the collection days of the whole "
                "town, with a street plan on a separate page; street-level "
                "schedules are not supported.",
            )
        for when, kind, group in _choose_districts(
            document.rows, source.params.get("district")
        ):
            events.append(IcsEvent(when, kind, None, group or None))
    return events


@final
class Source(BaseSource):
    TITLE = "Szelektív Nonprofit Kft."
    DESCRIPTION = (
        "Source for Szelektív Nonprofit Kft. (Hatvan) waste calendars: "
        "settlements in Heves, Nógrád, Jász-Nagykun-Szolnok and Pest county, "
        "Hungary."
    )
    URL = "https://szelektivkft.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Szirák": {"municipality": "Szirák"},
        "Aldebrő": {"municipality": "Aldebro"},
        "Bátonyterenye Kisterenye": {
            "municipality": "Bátonyterenye",
            "district": "Kisterenye",
        },
        "Vizslás-Újlak": {"municipality": "Vizslás", "district": "Vizslás-Újlak"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Bátonyterenye without district": {"municipality": "Bátonyterenye"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on https://szelektivkft.hu/telepulesek "
            "(accents optional, e.g. 'Szirák'). Leave 'District' empty unless your "
            "town's calendar has several districts or programmes (e.g. "
            "Bátonyterenye: 'Kisterenye'; Jászberény: 'B. program; 3. program', "
            "the selective and the green-waste programme separated by ';'). "
            "Towns that publish only a street plan (Eger, Hatvan) are not supported."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(
                _SETTLEMENTS_URL,
                pick=lookups.link_pick("municipality", href=r"/telepules/"),
            ),
            retrievers.Lookup(lambda page, **_: page, pick=_calendar_links),
        ),
        targets=lambda source, context: context[1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    parse = parsers.EachResponse(
        parsers.PdfWordLayoutParser(min_words=50), then=_read_calendar
    )
    transform = ICSTransformer(
        type_value_map={
            _MIXED: wt.GENERAL_WASTE,
            _SELECTIVE: wt.RECYCLABLES,
            _GREEN: wt.GARDEN_WASTE,
        }
    )
