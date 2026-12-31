"""Reader for the DTKH towns whose calendar mixes several weekdays.

Most DTKH settlements have a table per collection weekday, read by the source
itself. In these towns one table row holds the dates of several weekdays, or the
calendar is not on the usual template:

* Kalocsa, Kiskunhalas: the green waste of every weekday in one block.
* Mindszent, Paks: the selective waste of two weekdays in one row, the green waste
  the same for the whole town.
* Dunapataj: a table per weekday, one more for Szelid, below a wrapped heading.
* Gyál: a presentation (PPTX) with a table of ten rounds ("Hétfő I.") and the
  streets of each.

A round is its weekday (``district``), in Gyál the one its street list names
(``street``). Only the printed dates are read. The calendars name nothing but a
weekday for the mixed waste, and Kalocsa and Kiskunhalas a rule for the selective
waste ("Páros heteken ..."); neither is given.

This module issues no requests.
"""

from __future__ import annotations

import datetime
import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree  # nosec B405

from waste_collection_schedule import lookups, parsers, preprocessors
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser, PdfWordLayout
from waste_collection_schedule.service.KecskemetCalendar import GREEN, SELECTIVE, TREE

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek")
_ROWS = {"szelektiv": SELECTIVE, "zold": GREEN, "fenyo": TREE}
_YEAR = re.compile(r"(20\d\d)\. évi hulladéknaptár")

Rows = list[tuple[datetime.date, str]]


@dataclass
class TownCalendar:
    """The dated rows of each round, and the streets of a town that lists them."""

    rounds: dict[str, Rows] = field(default_factory=dict)
    streets: list[tuple[str, str]] = field(default_factory=list)

    def rows(self, district: str | None, street: str | None) -> Rows:
        """The dated rows of one household."""
        if self.streets and not district:
            return self.rounds[self._round_of(street)]
        return self.rounds[
            _pick({name: name for name in self.rounds}, "district", district)
        ]

    def _round_of(self, street: str | None) -> str:
        """The round of a street; one listed in several is told apart by the round."""
        listed = Counter(
            lookups.normalize_loose(name) for name, _round in set(self.streets)
        )
        answers = {
            name
            if listed[lookups.normalize_loose(name)] == 1
            else f"{name} ({round_})": round_
            for name, round_ in sorted(
                self.streets, key=lambda entry: lookups.normalize_loose(entry[0])
            )
        }
        return _pick(answers, "street", street)


def _pick(answers: Mapping[str, str], argument: str, value: str | None) -> str:
    if not value:
        raise SourceArgumentRequiredWithSuggestions(
            argument, f"the collection days differ by {argument}", list(answers)
        )
    wanted = lookups.normalize_loose(value)
    for answer, meaning in answers.items():
        if lookups.normalize_loose(answer) == wanted:
            return meaning
    raise SourceArgumentNotFoundWithSuggestions(argument, value, list(answers))


# --- shared pieces -------------------------------------------------------------


def _entries(text: str) -> list[str]:
    """The streets of a running text, house numbers in brackets kept with them."""
    text = re.sub(r"(\d-) (?=as\b)", r"\1", " ".join(text.split()))
    text = re.sub(r",\s*\(", " (", text)
    # A missing comma: "Ilona u. Irányi D. u."
    text = re.sub(r"(\bu\.)\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ])", r"\1, ", text)
    parts = re.split(r",(?![^()]*\))", text)
    return [name for part in parts if (name := part.strip(" ,;"))]


def _on_weekdays(dates: Iterable[datetime.date], days: set[int]) -> None:
    """Refuse dates that are not on exactly the given weekdays."""
    found = {date.weekday() for date in dates}
    if found != days:
        raise ValueError(f"dates on the weekdays {found} instead of {days}")


def _label(text: str) -> str | None:
    folded = lookups.normalize_loose(text)
    return next(
        (kind for start, kind in _ROWS.items() if folded.startswith(start)), None
    )


def _table(layout: PdfWordLayout) -> list[preprocessors.GridBlock]:
    grid = preprocessors.PdfRoundMonthGrid(
        labels=_label,
        block_start=SELECTIVE,
        year_pattern=_YEAR.pattern,
        stop_pattern=r"^(?:vegyes|kerjuk)",
        row_tolerance=None,
        side_margin=40,
        loose_days=True,
    )
    return grid([layout])


# --- the towns -----------------------------------------------------------------


def _split_selective(layout: PdfWordLayout) -> TownCalendar:
    """Mindszent and Paks: the selective waste on two weekdays of one row."""
    rows = [row for block in _table(layout) for row in block.rows]
    green = [date for date, kind in rows if kind in (GREEN, TREE)]
    selective = [date for date, kind in rows if kind == SELECTIVE]
    green_day = Counter(date.weekday() for date in green).most_common(1)[0][0]
    if len({date.weekday() for date in selective} - {green_day}) > 1:
        # A tall cell's first line is nearer to the row above; its weekday is not.
        green += [date for date in selective if date.weekday() == green_day]
        selective = [date for date in selective if date.weekday() != green_day]
    _on_weekdays(green, {green_day})
    days = sorted({date.weekday() for date in selective})
    if len(days) != 2 or days[-1] >= len(_WEEKDAYS):
        raise ValueError("the selective waste is not on two weekdays")
    return TownCalendar(
        {
            _WEEKDAYS[day].capitalize(): [
                *((date, SELECTIVE) for date in selective if date.weekday() == day),
                *((date, GREEN) for date in green),
            ]
            for day in days
        }
    )


def _green_by_weekday(layout: PdfWordLayout) -> TownCalendar:
    """Kalocsa and Kiskunhalas: the green waste of every weekday."""
    # The selective waste is a sentence without dates, so a row that stands nearer
    # to its label is green waste too.
    dates = sorted({date for block in _table(layout) for date, _kind in block.rows})
    days = sorted({date.weekday() for date in dates})
    if len(days) < 2 or days[-1] >= len(_WEEKDAYS):
        raise ValueError("the green waste is not on several weekdays")
    counts = Counter(date.weekday() for date in dates).values()
    if max(counts) > 2 * min(counts):
        raise ValueError("a weekday's green waste is not read whole")
    return TownCalendar(
        {
            _WEEKDAYS[day].capitalize(): [
                (date, GREEN) for date in dates if date.weekday() == day
            ]
            for day in days
        }
    )


def _dunapataj(layout: PdfWordLayout) -> TownCalendar:
    # "Szeptemb / er", "Novembe / r": the heading's wrapped month names.
    height = next(w.y for w in layout.words if w.text == "Január")
    whole = {"Szeptemb": "Szeptember", "Novembe": "November"}
    words = [
        w._replace(text=whole[w.text], y=height) if w.text in whole else w
        for w in layout.words
    ]
    blocks = _table(layout._replace(words=words))
    part = next(w.y for w in words if w.text == "Szelid")
    calendar = TownCalendar()
    for block in blocks:
        days = {date.weekday() for date, _kind in block.rows}
        if len(days) != 1:
            raise ValueError("a block of the table is on several weekdays")
        day = days.pop()
        if _WEEKDAYS[day] not in block.side_text.casefold():
            raise ValueError("a block's dates are not on its weekday")
        name = _WEEKDAYS[day].capitalize()
        name = f"Szelid, {_WEEKDAYS[day]}" if block.top < part else name
        calendar.rounds[name] = list(block.rows)
    if len(calendar.rounds) != len(blocks):
        raise ValueError("two blocks of the table have one name")
    return calendar


def _slide_tables(content: bytes) -> tuple[str, list[list[list[str]]]]:
    """The text and the tables (rows of cells) of a presentation."""
    name = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    texts: list[str] = []
    tables = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        slides = [
            n for n in archive.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)
        ]
        for slide in sorted(slides):
            root = ElementTree.fromstring(archive.read(slide))  # nosec B314
            texts += ["".join(p.itertext()) for p in root.iter(f"{name}p")]
            for table in root.iter(f"{name}tbl"):
                tables.append(
                    [
                        [
                            "\n".join(
                                "".join(t.text or "" for t in p.iter(f"{name}t"))
                                for p in cell.iter(f"{name}p")
                            ).strip()
                            for cell in row.iter(f"{name}tc")
                        ]
                        for row in table.iter(f"{name}tr")
                    ]
                )
    return "\n".join(texts), tables


def _round_name(text: str) -> str | None:
    """ "Hétfő I. :" -> "Hétfő I."."""
    match = re.match(
        rf"({'|'.join(_WEEKDAYS)})\s+(I{{1,2}})\b", text.strip(), re.IGNORECASE
    )
    return f"{match[1].capitalize()} {match[2]}." if match else None


def _gyal(content: bytes) -> TownCalendar:
    text, tables = _slide_tables(content)
    title = _YEAR.search(text)
    if title is None:
        raise ValueError("no year in the presentation")
    year = int(title[1])
    calendar = TownCalendar()
    name: str | None = None
    for cells in (row for table in tables for row in table):
        named = _round_name(cells[0]) if cells else None
        if len(cells) < 14:
            if named:
                streets = cells[0].split(":", 1)[1]
                calendar.streets += [(s, named) for s in _entries(streets)]
            continue
        name = named or name
        kind = _label(cells[1])
        if name is None or kind is None:
            continue
        rows = calendar.rounds.setdefault(name, [])
        dates = [
            datetime.date(year, month, int(day))
            for month, cell in enumerate(cells[2:14], 1)
            for day in re.findall(r"\d+", cell)
        ]
        day = _WEEKDAYS.index(name.split()[0].lower())
        if kind != TREE:  # the trees go on a Saturday
            _on_weekdays(dates, {day})
        rows += [(date, kind) for date in dates]
    if not calendar.rounds or {r for _s, r in calendar.streets} != set(calendar.rounds):
        raise ValueError("the rounds and their streets do not add up")
    return calendar


_READERS = {
    "dunapataj": _dunapataj,
    "kalocsa": _green_by_weekday,
    "kiskunhalas": _green_by_weekday,
    "mindszent": _split_selective,
    "paks": _split_selective,
}


def town_rows(
    calendar: PdfWordLayout | bytes, params: Mapping[str, Any]
) -> Rows | None:
    """The household's rows, ``None`` for a settlement not read here."""
    if isinstance(calendar, bytes):
        read = _gyal(calendar)
    elif reader := _READERS.get(lookups.normalize_loose(params.get("city") or "")):
        read = reader(calendar)
    else:
        return None
    return sorted(read.rows(params.get("district"), params.get("street")))


class LayoutParser(Parser["list[Any]"]):
    """A calendar PDF's word layout, or a presentation's bytes as they are."""

    def __init__(self, *, min_words: int) -> None:
        self._pdf = parsers.PdfWordLayoutParser(min_words=min_words)

    def __call__(self, response: Any, source: BaseSource | None = None) -> list[Any]:
        if response.content.startswith(b"PK"):
            return [response.content]
        return list(self._pdf(response, source))
