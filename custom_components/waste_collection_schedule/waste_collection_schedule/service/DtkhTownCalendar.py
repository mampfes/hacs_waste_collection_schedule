"""Reader for the DTKH towns whose calendar leaves a day to the household.

Most DTKH settlements have a table per collection weekday, read by the source
itself. In these towns the waste types have days of their own, and only the
household knows which are its own:

* Kalocsa: the garden waste by weekday, the mixed waste by weekday, the selective
  waste as a sentence ("Páros heteken csütörtöki és pénteki napokon, továbbá
  páratlan heteken hétfői, ... napokon").
* Kiskunhalas: the same, but with the streets of each selective round on the back
  ("Páros hétfő: Alkony utca, Állomás utca, ...").
* Mindszent, Paks: one table, the selective waste on two weekdays of it.
* Dunapataj: a table per weekday, one more for Szelid, below a wrapped heading.
* Gyál: a presentation (PPTX) with a table of ten rounds ("Hétfő I.") and the
  streets of each.

The dates of a table row are told apart by their weekday, which has to be one the
calendar names. What a calendar leaves open is asked for as ``district``
("Vegyes: szerda; szelektív: csütörtök") or as ``street``.

The mixed waste is a weekday everywhere, without a word on 1 January, which is
therefore left out of it.

This module issues no requests.
"""

from __future__ import annotations

import datetime
import io
import itertools
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree  # nosec B405

from waste_collection_schedule import lookups, parsers, preprocessors, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser, PdfWordLayout
from waste_collection_schedule.service.KecskemetCalendar import (
    GREEN,
    MIXED,
    SELECTIVE,
    TREE,
)

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek")
_PRINTED = {MIXED: "vegyes", SELECTIVE: "szelektív", GREEN: "zöld"}
_ROWS = {"szelektiv": SELECTIVE, "zold": GREEN, "fenyo": TREE}
_YEAR = re.compile(r"(20\d\d)\. évi hulladéknaptár")

Rows = list[tuple[datetime.date, str]]
Rounds = dict[str, list[datetime.date]]


@dataclass
class TownCalendar:
    """What a town's calendar says.

    ``rounds`` holds the dates of each round by waste type; a type with one round
    is the same for everybody. ``wholes`` are rounds of all waste types together.
    ``streets`` are the entries of a street list with the round they name, of the
    selective waste or, with ``wholes``, of everything.
    """

    rounds: dict[str, Rounds] = field(default_factory=dict)
    wholes: dict[str, Rows] = field(default_factory=dict)
    streets: list[tuple[str, str]] = field(default_factory=list)

    def rows(self, district: str | None, street: str | None) -> Rows:
        """The dated rows of one household."""
        if self.wholes and not self.streets:
            return _pick(self.wholes, "district", district)
        if self.wholes:
            return self.wholes[_street_round(self.streets, street)]
        chosen = {kind: next(iter(by)) for kind, by in self.rounds.items()}
        asked = {
            kind: by
            for kind, by in self.rounds.items()
            if len(by) > 1 and not (kind == SELECTIVE and self.streets)
        }
        if asked:
            answers = {
                "; ".join(
                    f"{_PRINTED[kind]}: {name}"
                    for kind, name in zip(asked, names, strict=True)
                ).capitalize(): dict(zip(asked, names, strict=True))
                for names in itertools.product(*asked.values())
            }
            chosen |= _pick(answers, "district", district)
        if self.streets:
            chosen[SELECTIVE] = _street_round(self.streets, street)
        return [
            (date, kind)
            for kind, name in chosen.items()
            for date in self.rounds[kind][name]
        ]


def _pick(answers: Mapping[str, Any], argument: str, value: str | None) -> Any:
    wanted = lookups.normalize_loose(value or "")
    for answer, meaning in answers.items():
        if lookups.normalize_loose(answer) == wanted:
            return meaning
    raise SourceArgumentNotFoundWithSuggestions(argument, value, list(answers))


def _street_round(streets: Sequence[tuple[str, str]], street: str | None) -> str:
    """The round of a street; one listed in several is told apart by the round."""
    rounds: dict[str, set[str]] = defaultdict(set)
    for name, collection in streets:
        rounds[lookups.normalize_loose(name)].add(collection)
    answers = {
        f"{name} ({collection})"
        if len(rounds[lookups.normalize_loose(name)]) > 1
        else name: collection
        for name, collection in sorted(
            streets, key=lambda entry: lookups.normalize_loose(entry[0])
        )
    }
    return _pick(answers, "street", street)


# --- shared pieces -------------------------------------------------------------


def _weekly(year: int, weekday: int) -> list[datetime.date]:
    first = datetime.date(year, 1, 2)
    first += datetime.timedelta((weekday - first.weekday()) % 7)
    days = (first + n * recurrence.WEEKLY for n in range(53))
    return [day for day in days if day.year == year]


def _in_weeks(year: int, weekday: int, *, odd: bool) -> list[datetime.date]:
    return [day for day in _weekly(year, weekday) if day.isocalendar().week % 2 == odd]


def _entries(text: str) -> list[str]:
    """The streets of a running text, house numbers in brackets kept with them."""
    text = re.sub(r"(\d-) (?=as\b)", r"\1", " ".join(text.split()))
    text = re.sub(r",\s*\(", " (", text)
    # A missing comma: "Ilona u. Irányi D. u."
    text = re.sub(r"(\bu\.)\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ])", r"\1, ", text)
    parts = re.split(r",(?![^()]*\))", text)
    return [name for part in parts if (name := part.strip(" ,;"))]


def _by_weekday(dates: Iterable[datetime.date], days: Iterable[int]) -> Rounds:
    """The dates of a table row by weekday, each a round of its own.

    Refused unless they fall on just the weekdays the calendar names, a week or
    a multiple of it apart.
    """
    found: Rounds = defaultdict(list)
    for date in sorted(set(dates)):
        found[_WEEKDAYS[date.weekday()] if date.weekday() < 5 else ""].append(date)
    if set(found) != {_WEEKDAYS[day] for day in days}:
        raise ValueError(f"dates on {sorted(found)} instead of the weekdays named")
    return {day: found[day] for day in _WEEKDAYS if day in found}


def _label(text: str) -> str | None:
    folded = lookups.normalize_loose(text)
    return next(
        (kind for start, kind in _ROWS.items() if folded.startswith(start)), None
    )


def _table(layout: PdfWordLayout) -> tuple[int, Rows, list[preprocessors.GridBlock]]:
    grid = preprocessors.PdfRoundMonthGrid(
        labels=_label,
        block_start=SELECTIVE,
        year_pattern=_YEAR.pattern,
        stop_pattern=r"^(?:vegyes|kerjuk)",
        row_tolerance=None,
        side_margin=40,
        loose_days=True,
    )
    blocks = grid([layout])
    return blocks[0].year, [row for block in blocks for row in block.rows], blocks


def _lines(layout: PdfWordLayout, page: int) -> list[str]:
    lines: list[list[Any]] = []
    for word in sorted(
        (w for w in layout.words if w.page == page), key=lambda w: (-w.y, w.x)
    ):
        if lines and lines[-1][0].y - word.y < 3:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [" ".join(w.text for w in sorted(line, key=lambda w: w.x)) for line in lines]


def _mixed(layout: PdfWordLayout, year: int) -> Rounds:
    """The weekdays of "Vegyes hulladékgyűjtési nap: SZERDA, CSÜTÖRTÖK, PÉNTEK"."""
    lines = _lines(layout, 0)
    for index, line in enumerate(lines):
        if "Vegyes hulladékgyűjtési nap:" not in line:
            continue
        # The days may follow on the next lines.
        text = line.split("nap:", 1)[1] + " " + " ".join(lines[index + 1 : index + 4])
        days = [d for d in _WEEKDAYS if re.search(rf"\b{d.upper()}\b", text)]
        if days:
            return {day: _weekly(year, _WEEKDAYS.index(day)) for day in days}
    raise ValueError("no weekday of the mixed waste")


# --- the towns -----------------------------------------------------------------


def _split_weekdays(layout: PdfWordLayout) -> TownCalendar:
    """Mindszent and Paks: the selective waste on two weekdays of one row."""
    year, rows, _blocks = _table(layout)
    mixed = _mixed(layout, year)
    green = [date for date, kind in rows if kind in (GREEN, TREE)]
    selective = [date for date, kind in rows if kind == SELECTIVE]
    # A tall cell's first line is nearer to the row above; its weekday is not.
    green_day = max(
        {d.weekday() for d in green}, key=[d.weekday() for d in green].count
    )
    named = sorted({d.weekday() for d in selective} - {green_day})
    if len(named) < 2:  # Paks collects both on a Monday
        named = sorted({green_day, *named})
    else:
        green += [d for d in selective if d.weekday() == green_day]
        selective = [d for d in selective if d.weekday() != green_day]
    if len(named) != 2:
        raise ValueError("the selective waste is not on two weekdays")
    return TownCalendar(
        rounds={
            MIXED: mixed,
            SELECTIVE: _by_weekday(selective, named),
            GREEN: _by_weekday(green, [green_day]),
        }
    )


def _green_by_weekday(layout: PdfWordLayout) -> tuple[int, TownCalendar, str]:
    """The table of Kalocsa and Kiskunhalas, and the sentence below it."""
    year, rows, _blocks = _table(layout)
    dates = [date for date, _kind in rows]
    calendar = TownCalendar(
        rounds={
            MIXED: _mixed(layout, year),
            GREEN: _by_weekday(dates, {date.weekday() for date in dates}),
        }
    )
    text = " ".join(_lines(layout, 0))
    return year, calendar, text


def _kalocsa(layout: PdfWordLayout) -> TownCalendar:
    year, calendar, text = _green_by_weekday(layout)
    selective: Rounds = {}
    for parity, days in re.findall(
        r"\b(páros|páratlan) heteken ((?:(?:hétfői|keddi|szerdai|csütörtöki|pénteki)"
        r"(?:, | és | )?)+)napokon",
        text,
        re.IGNORECASE,
    ):
        for name in _WEEKDAYS:
            if name in days:
                odd = parity.lower() == "páratlan"
                selective[f"{parity.lower()} {name}"] = _in_weeks(
                    year, _WEEKDAYS.index(name), odd=odd
                )
    if len(selective) < 2:
        raise ValueError("the days of the selective waste could not be read")
    calendar.rounds[SELECTIVE] = selective
    return calendar


def _kiskunhalas(layout: PdfWordLayout) -> TownCalendar:
    year, calendar, _text = _green_by_weekday(layout)
    text = " ".join(
        line
        for page in range(1, max(w.page for w in layout.words) + 1)
        for line in _lines(layout, page)
    )
    names = "|".join(_WEEKDAYS)
    sections = re.split(rf"\b(Páros|Páratlan) ({names}):", text)
    selective: Rounds = {}
    for parity, day, streets in zip(
        sections[1::3], sections[2::3], sections[3::3], strict=True
    ):
        name = f"{parity.lower()} {day}"
        selective[name] = _in_weeks(
            year, _WEEKDAYS.index(day), odd=parity == "Páratlan"
        )
        calendar.streets += [(street, name) for street in _entries(streets)]
    if len(selective) != 10 or not calendar.streets:
        raise ValueError("the street list of the selective waste could not be read")
    calendar.rounds[SELECTIVE] = selective
    return calendar


def _dunapataj(layout: PdfWordLayout) -> TownCalendar:
    # "Szeptemb / er", "Novembe / r": the heading's wrapped month names.
    height = next(w.y for w in layout.words if w.text == "Január")
    whole = {"Szeptemb": "Szeptember", "Novembe": "November"}
    words = [
        w._replace(text=whole[w.text], y=height) if w.text in whole else w
        for w in layout.words
    ]
    year, _rows, blocks = _table(layout._replace(words=words))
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
        calendar.wholes[name] = [
            *((date, MIXED) for date in _weekly(year, day)),
            *block.rows,
        ]
    if len(calendar.wholes) != len(blocks):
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
        rows = calendar.wholes.setdefault(name, [])
        dates = [
            datetime.date(year, month, int(day))
            for month, cell in enumerate(cells[2:14], 1)
            for day in re.findall(r"\d+", cell)
        ]
        day = _WEEKDAYS.index(name.split()[0].lower())
        if kind != TREE:  # the trees go on a Saturday
            _by_weekday(dates, [day])
        if kind == SELECTIVE:
            rows += [(date, MIXED) for date in _weekly(year, day)]
        rows += [(date, kind) for date in dates]
    if not calendar.wholes or {r for _s, r in calendar.streets} != set(calendar.wholes):
        raise ValueError("the rounds and their streets do not add up")
    return calendar


_READERS = {
    "dunapataj": _dunapataj,
    "kalocsa": _kalocsa,
    "kiskunhalas": _kiskunhalas,
    "mindszent": _split_weekdays,
    "paks": _split_weekdays,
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
