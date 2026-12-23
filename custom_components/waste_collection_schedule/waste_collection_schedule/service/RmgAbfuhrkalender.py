"""Read RMG Rohstoffmanagement's two-page Gelbe Tonne calendar PDFs.

RMG publishes one PDF per Munich Stadtbezirk (``Abfuhrkalender_2027_Gelbe_
Tonne_06_Sendling.pdf``). Both pages are read from the positioned words of
:class:`~waste_collection_schedule.parsers.PdfTableParser`:

* Page 1, "Ihre Abfuhrtermine": one block per Abfuhrbezirk, each a row of
  month headings ("Jan" .. "Dez"), a heading "1 Mittwoch" / "gerade Woche" in
  the left margin and the day numbers ("13.") below the month they belong to.
  A day moved by a public holiday carries its new weekday ("Do 04."). The
  blocks end at the footnote "Blau hinterlegt: Wegen eines Feiertags (6.1.,
  26.3., ...)", whose dates are not collection days.
* Page 2, "Straßenverzeichnis": one heading per Abfuhrbezirk ("2 Donnerstag
  ungerade Woche" ... "82 Straßen") followed by its streets, printed either
  in columns (one street per cell, long names wrapped into the next line of
  the same column) or as one running list separated by middle dots.

Everything the PDF prints about itself is checked, so a changed layout fails
loudly instead of returning wrong dates: the number of streets per
Abfuhrbezirk, the printed weekday of every date (a holiday move by exactly one
day allowed), the 14-day rhythm and the even/odd calendar week.
"""

from __future__ import annotations

import datetime
import itertools
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field

from waste_collection_schedule import lookups
from waste_collection_schedule.parsers import PdfRow, PdfTableParser, PdfWord

_WEEKDAYS = {
    "Montag": 0,
    "Dienstag": 1,
    "Mittwoch": 2,
    "Donnerstag": 3,
    "Freitag": 4,
    "Samstag": 5,
}
_SHORT_WEEKDAYS = {"Mo": 0, "Di": 1, "Mi": 2, "Do": 3, "Fr": 4, "Sa": 5}
_MONTHS = {
    "Jan": 1,
    "Feb": 2,
    "Mär": 3,
    "Apr": 4,
    "Mai": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Okt": 10,
    "Nov": 11,
    "Dez": 12,
}

_YEAR = re.compile(r"\bAbfuhrkalender\s+(20\d\d)\b")
_ROUND = re.compile(rf"^(\d+)\s+({'|'.join(_WEEKDAYS)})\b")
_PARITY = re.compile(r"\b(un)?gerade Woche\b")
_STREET_COUNT = re.compile(r"^(\d+)\s+Straßen?$")
# A piece of an Abfuhrbezirk heading ("5", "Freitag ungerade Woche", ...).
_HEADING_PART = re.compile(
    rf"^(?:\d+\s*)?(?:(?:{'|'.join(_WEEKDAYS)})\s*)?(?:(?:un)?gerade Woche)?$"
)
_DATE = re.compile(rf"^(?:({'|'.join(_SHORT_WEEKDAYS)})\s+)?(\d{{1,2}})\.$")
_FOOTNOTE = re.compile(r"^Blau hinterlegt|Wegen eines Feiertags")
_FOOTER = re.compile(r"^Fragen zur Gelben Tonne")
_RANGE_OPEN = re.compile(r"[-–]$")
# Gap (points) between two x0 values that starts a new street column.
_COLUMN_GAP = 20.0
_RHYTHM = datetime.timedelta(days=14)


def normalize(text: str) -> str:
    """NFKC, so the ligatures some PDFs print ("Kaﬂerstr.") become letters."""
    return unicodedata.normalize("NFKC", text)


# Parser for one calendar PDF: positioned words with ligatures resolved.
PARSER = PdfTableParser(min_words=60, decode=normalize)


@dataclass
class _Round:
    weekday: int
    even_week: bool | None = None
    days: list[tuple[datetime.date, int | None]] = field(default_factory=list)


@dataclass(frozen=True)
class RmgCalendar:
    """One district's calendar: collection dates and streets per Abfuhrbezirk."""

    year: int
    dates: dict[int, list[datetime.date]]
    streets: dict[str, int]


def _text(words: Iterable[PdfWord]) -> str:
    return " ".join(word.text.strip() for word in words).strip()


def _page(rows: list[PdfRow], page: int) -> list[PdfRow]:
    return sorted((row for row in rows if row.page == page), key=lambda r: -r.y)


def _centre(word: PdfWord) -> float:
    return (word.x0 + word.x1) / 2


def _read_year(rows: list[PdfRow]) -> int:
    for row in rows:
        match = _YEAR.search(_text(row.words))
        if match:
            return int(match.group(1))
    raise ValueError("RMG calendar: no 'Abfuhrkalender <year>' heading found")


def _read_dates(rows: list[PdfRow], year: int) -> dict[int, list[datetime.date]]:
    rounds: dict[int, _Round] = {}
    months: list[tuple[float, int]] = []
    current: _Round | None = None
    for row in _page(rows, 0):
        text = _text(row.words)
        if _FOOTNOTE.search(text):
            current = None
            continue
        heads = [w for w in row.words if w.text.strip() in _MONTHS]
        if len(heads) == 12:
            months = [(_centre(w), _MONTHS[w.text.strip()]) for w in heads]
            current = None
            continue
        if not months:
            continue
        left_edge = min(x for x, _ in months) - 25
        margin = _text(w for w in row.words if w.x1 < left_edge)
        if match := _ROUND.match(margin):
            number = int(match.group(1))
            if number in rounds:
                raise ValueError(f"RMG calendar: Abfuhrbezirk {number} printed twice")
            current = rounds[number] = _Round(_WEEKDAYS[match.group(2)])
        if current is None:
            continue
        if match := _PARITY.search(margin):
            current.even_week = match.group(1) is None
        for word in row.words:
            if word.x1 < left_edge:
                continue
            day = _DATE.match(word.text.strip())
            if day is None:
                continue
            month = min(months, key=lambda m: abs(m[0] - _centre(word)))[1]
            moved_to = _SHORT_WEEKDAYS[day.group(1)] if day.group(1) else None
            current.days.append(
                (datetime.date(year, month, int(day.group(2))), moved_to)
            )
    if not rounds:
        raise ValueError("RMG calendar: no Abfuhrbezirk found on the schedule page")
    return {number: _check_round(number, r, year) for number, r in rounds.items()}


def _check_round(number: int, rnd: _Round, year: int) -> list[datetime.date]:
    """Validate one Abfuhrbezirk against its printed weekday, rhythm and week."""
    where = f"RMG calendar: Abfuhrbezirk {number}"
    regular: list[datetime.date] = []
    for day, moved_to in sorted(rnd.days):
        if moved_to is None:
            if day.weekday() != rnd.weekday:
                raise ValueError(f"{where}: {day} is not on the printed weekday")
            regular.append(day)
        else:
            if day.weekday() != moved_to or moved_to != (rnd.weekday + 1) % 7:
                raise ValueError(f"{where}: {day} is not a one-day holiday move")
            regular.append(day - datetime.timedelta(days=1))
    if not regular:
        raise ValueError(f"{where}: no dates")
    for before, after in itertools.pairwise(regular):
        if after - before != _RHYTHM:
            raise ValueError(f"{where}: {before} -> {after} breaks the 14-day rhythm")
    # The first round may skip New Year's Day (1.1.2027 is a Friday and the
    # service starts that day), so allow up to three weeks at either end.
    slack = datetime.timedelta(days=20)
    if (
        regular[0] > datetime.date(year, 1, 1) + slack
        or regular[-1] < datetime.date(year, 12, 31) - slack
    ):
        raise ValueError(f"{where}: dates do not cover the whole year")
    if rnd.even_week is not None:
        even = regular[0].isocalendar().week % 2 == 0
        if even != rnd.even_week:
            raise ValueError(f"{where}: dates do not match the printed week parity")
    return [day for day, _ in sorted(rnd.days)]


def _join(head: str, tail: str) -> str:
    """Join a street name wrapped onto the next line."""
    if _RANGE_OPEN.search(head):
        return head + tail
    return f"{head} {tail}"


def _incomplete(entry: str) -> bool:
    return bool(_RANGE_OPEN.search(entry)) or entry.count("(") > entry.count(")")


def _dotted_streets(lines: list[list[PdfWord]]) -> list[str]:
    text = ""
    for line in lines:
        part = _text(line)
        text = _join(text, part) if text else part
    return [name.strip() for name in text.split("·") if name.strip()]


def _column_streets(lines: list[list[PdfWord]]) -> list[str]:
    starts: list[float] = []
    for x0 in sorted(word.x0 for line in lines for word in line):
        if not starts or x0 - starts[-1] > _COLUMN_GAP:
            starts.append(x0)
    columns: list[list[str]] = [[] for _ in starts]
    for line in lines:
        for word in line:
            index = max(i for i, x in enumerate(starts) if x <= word.x0 + 0.5)
            columns[index].append(word.text.strip())
    entries: list[str] = []
    for fragment in (f for column in columns for f in column if f):
        # A range printed on its own line ("(Nr. 17, 19–43)") belongs to the
        # street above it.
        if entries and (_incomplete(entries[-1]) or fragment.startswith("(")):
            entries[-1] = _join(entries[-1], fragment)
        else:
            entries.append(fragment)
    return entries


def _read_streets(rows: list[PdfRow]) -> dict[str, int]:
    blocks: list[tuple[int, int, list[list[PdfWord]]]] = []
    for row in _page(rows, 1):
        text = _text(row.words)
        if _FOOTER.search(text):
            break
        count = [w for w in row.words if _STREET_COUNT.match(w.text.strip())]
        if count and _ROUND.match(text):
            heading = _ROUND.match(text)
            assert heading is not None
            # A Bezirk with a single street may print it on the heading line.
            rest = [
                w
                for w in row.words
                if w not in count and not _HEADING_PART.match(w.text.strip())
            ]
            blocks.append(
                (
                    int(heading.group(1)),
                    int(_STREET_COUNT.match(count[0].text.strip()).group(1)),  # type: ignore[union-attr]
                    [rest] if rest else [],
                )
            )
        elif blocks:
            blocks[-1][2].append(list(row.words))
    if not blocks:
        raise ValueError("RMG calendar: no Abfuhrbezirk found in the street index")
    streets: dict[str, int] = {}
    for number, expected, lines in blocks:
        dotted = any("·" in w.text for line in lines for w in line)
        names = _dotted_streets(lines) if dotted else _column_streets(lines)
        if len(names) != expected:
            raise ValueError(
                f"RMG calendar: Abfuhrbezirk {number} lists {expected} streets, "
                f"read {len(names)}"
            )
        for name in names:
            if streets.get(name, number) != number:
                raise ValueError(f"RMG calendar: {name!r} is in two Abfuhrbezirke")
            streets[name] = number
    return streets


def read_calendar(rows: list[PdfRow]) -> RmgCalendar:
    """Read and validate both pages of one RMG calendar PDF."""
    year = _read_year(rows)
    dates = _read_dates(rows, year)
    streets = _read_streets(rows)
    missing = sorted(set(streets.values()) - set(dates))
    if missing:
        raise ValueError(f"RMG calendar: no dates for Abfuhrbezirk {missing}")
    return RmgCalendar(year, dates, streets)


def street_names(rows: list[PdfRow]) -> list[str]:
    """The street index of one calendar PDF, sorted, for a config-flow dropdown."""
    return sorted(_read_streets(rows))


def _street_key(value: object) -> str:
    key = lookups.normalize_loose(normalize(str(value)))
    return re.sub(r"strasse\b", "str", key)


class RmgStreetCalendar:
    """``EachResponse`` ``then``: the dates of the configured street's Abfuhrbezirk.

    Yields ``(date, label)`` rows for a ``RowTransformer``. The street is
    matched exactly as printed first, then ignoring case, accents, punctuation
    and "Straße"/"Str.", and an unknown street raises
    ``SourceArgumentNotFoundWithSuggestions`` listing the printed index.
    """

    def __init__(self, street_field: str = "street", label: str = "Gelbe Tonne"):
        self.street_field = street_field
        self.label = label

    def __call__(self, rows: list[PdfRow], source=None) -> list[tuple]:
        calendar = read_calendar(rows)
        wanted = (source.params if source else {}).get(self.street_field)
        number = calendar.streets.get(normalize(str(wanted or "")).strip())
        if number is None:
            number = lookups.resolve(
                calendar.streets,
                wanted,
                argument=self.street_field,
                normalize=_street_key,
            )
        return [(day, self.label) for day in calendar.dates[number]]
