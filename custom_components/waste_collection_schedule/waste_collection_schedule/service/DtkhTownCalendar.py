"""Reader for the DTKH towns whose calendar mixes several weekdays.

Most DTKH settlements have a table per collection weekday, read by the source
itself. In these towns one table row holds the dates of several weekdays, or the
calendar is not on the usual template:

* Kalocsa, Kiskunhalas: the green waste of every weekday in one block.
* Mindszent, Paks: the selective waste of two weekdays in one row, the green waste
  the same for the whole town.
* Dunapataj: a table per weekday, one more for Szelid, below a wrapped heading.
* Gyál: a presentation (PPTX) with a table of ten rounds ("Hétfő I.") and the
  streets of each. The list is headed "Gyál hulladékgyűjtés napja", and the weekday
  of a round is its mixed waste day too: "Vegyes hulladékgyűjtési nap" names the same
  five days, the collector's guide says mixed waste is collected every week, and its
  own street list (FCC, 2021) has every street on the weekday it has here.
* Mórahalom: the selective and the mixed waste differ between the north and the
  south side, the green waste does not.
* Vecsés: the selective waste by four colour districts; the mixed waste on a
  weekday the calendar does not tie to them.

A round is its weekday (``district``), in Gyál the one its street list names
(``street``). Only the printed dates are read, except for the weekly mixed waste
of Gyál, Mórahalom and Vecsés. The other calendars name only the town's weekdays for
it, so the source asks the household for its own; the rule of Kalocsa and Kiskunhalas
for the selective waste ("Páros heteken ...") is not given. Vecsés' green waste goes by the side of the railway, which no
input says, so it is left out.

``tree_dates`` reads the printed Christmas-tree days for the source as well.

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

from waste_collection_schedule import lookups, parsers, preprocessors, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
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
_ROWS = {"szelektiv": SELECTIVE, "zold": GREEN, "fenyo": TREE}
_MIXED_DAYS = re.compile(r"Vegyes hulladékgyűjtési nap:([^\n]*)", re.IGNORECASE)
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
    note = _MIXED_DAYS.search(text)
    mixed_days = set(re.findall(r"\w+", note[1].lower())) if note else set()
    for round_, rows in calendar.rounds.items():
        weekday = round_.split()[0].lower()
        if weekday not in mixed_days:
            continue
        printed = {date for date, _kind in rows}
        rows += [
            (date, MIXED)
            for date in _every_week(year, _WEEKDAYS.index(weekday))
            # Nothing says what happens on a 1 January without another round.
            if date != datetime.date(year, 1, 1) or date in printed
        ]
    return calendar


def tree_dates(layout: PdfWordLayout, weekday: int | None) -> list[datetime.date]:
    """The days of "Fenyőfa gyűjtés: 2027. január 14. és 2027. január 28.".

    One day per part is the whole town's. Where a part lists several ("január 11
    és 12") they differ by weekday, and only those on the household's ``weekday``
    are taken. A range of days ("január 4 - 8.") is not read here.
    """
    for line in layout.lines:
        if not lookups.normalize_loose(line.text).startswith("fenyofa gyujtes"):
            continue
        if re.search(r"\d\s*-\s*\d", line.text):
            return []
        parts = []
        for year, month, days in re.findall(
            r"(20\d\d)\.\s*([^\W\d]+)((?:(?!20\d\d)[^(])*)", line.text
        ):
            number = recurrence.month(month)
            if number is None:
                return []
            parts.append(
                [
                    datetime.date(int(year), number, int(day))
                    for day in re.findall(r"\d+", days)
                ]
            )
        dates = [date for part in parts for date in part]
        if any(len(part) > 1 for part in parts):
            return [date for date in dates if date.weekday() == weekday]
        return dates
    return []


def _year(layout: PdfWordLayout) -> int:
    for line in layout.lines:
        if match := _YEAR.search(line.text):
            return int(match[1])
    raise ValueError("no year in the calendar")


def _every_week(year: int, weekday: int) -> list[datetime.date]:
    first = datetime.date(year, 1, 1)
    first += datetime.timedelta(days=(weekday - first.weekday()) % 7)
    return recurrence.recurring_within(
        first,
        recurrence.WEEKLY,
        not_before=first,
        until=datetime.date(year, 12, 31),
    )


def _side_label(text: str) -> str | None:
    folded = lookups.normalize_loose(text)
    if side := re.search(r"szelektiv\W+(eszak|del)\b", folded):
        return side[1]
    return GREEN if "zoldhulladek" in folded.split()[:2] else None


def _morahalom(layout: PdfWordLayout, district: str | None) -> Rows:
    """``district``: the side ("Észak", "Déli oldal") or its mixed-waste day.

    Without one, only what both sides share is given.
    """
    grid = preprocessors.PdfRoundMonthGrid(
        labels=_side_label,
        block_start="",
        year_pattern=_YEAR.pattern,
        stop_pattern=r"^(?:vegyes|kerjuk)",
        side_margin=None,
        loose_days=True,
    )
    rows = [row for block in grid([layout]) for row in block.rows]
    mixed_days = {}
    for line in layout.lines:
        note = re.match(r"(Észak|Dél)i oldal:\s*(\w+)", line.text.strip(" •"))
        if note and (day := recurrence.weekday(note[2])) is not None:
            mixed_days[lookups.normalize_loose(note[1])] = day
    if set(mixed_days) != {"eszak", "del"} or {kind for _date, kind in rows} != {
        "eszak",
        "del",
        GREEN,
    }:
        raise ValueError("the two sides are not read whole")
    greens = [(date, GREEN) for date, kind in rows if kind == GREEN]

    wanted = lookups.normalize_loose(district or "")
    day = recurrence.weekday(district or "")
    sides = [
        side
        for side, mixed in mixed_days.items()
        if wanted in (side, f"{side}i", f"{side}i oldal") or day == mixed
    ]
    if not sides:
        if wanted in ("", "morahalom"):
            return greens
        raise SourceArgumentNotFoundWithSuggestions(
            "district", district, ["Észak", "Dél"]
        )
    side = sides[0]
    return [
        *greens,
        *((date, SELECTIVE) for date, kind in rows if kind == side),
        *((date, MIXED) for date in _every_week(_year(layout), mixed_days[side])),
    ]


_COLOURS = {"sarga": "Sárga", "szurke": "Szürke", "zold": "Zöld", "kek": "Kék"}


def _colour_label(text: str) -> str | None:
    words = lookups.normalize_loose(text).split()
    if not words or words[0] not in _COLOURS:
        return None
    if len(words) > 1 and words[1] != "korzet":
        return None
    return f"{_COLOURS[words[0]]} körzet"


def _suspended(layout: PdfWordLayout) -> set[datetime.date]:
    """ "2027. január 1. (...) és március 29. (...) napon a szolgáltatás szünetel"."""
    for line in layout.lines:
        if "szunetel" not in lookups.normalize_loose(line.text):
            continue
        return {
            datetime.date(_year(layout), number, int(day))
            for month, day in re.findall(r"([^\W\d]+) (\d{1,2})\.", line.text)
            if (number := recurrence.month(month)) is not None
        }
    return set()


def _next_working_days(
    dates: Iterable[datetime.date], suspended: set[datetime.date]
) -> list[datetime.date]:
    """The dates, a suspended one moved to the next working day of its year."""
    found = []
    for date in dates:
        year = date.year
        while date in suspended or date.weekday() > 4:
            date += datetime.timedelta(days=1)
        if date.year == year:
            found.append(date)
    return found


def _vecses(layout: PdfWordLayout, district: str | None) -> Rows:
    """``district``: "Sárga körzet", a mixed-waste weekday or "Sárga körzet (kedd)"."""
    grid = preprocessors.PdfRoundMonthGrid(
        labels=_colour_label,
        block_start="",
        year_pattern=_YEAR.pattern,
        stop_pattern=r"^(?:zoldhulladek|fenyogyujtes)",
        side_margin=None,
        loose_days=True,
    )
    rows = [row for block in grid([layout]) for row in block.rows]
    rounds: dict[str, list[datetime.date]] = {}
    for date, name in rows:
        rounds.setdefault(name, []).append(date)
    for dates in rounds.values():
        # Every other week on one weekday, but for a holiday.
        usual = Counter(date.weekday() for date in dates).most_common(1)[0][1]
        if not 24 <= len(dates) <= 28 or usual < len(dates) - 2:
            raise ValueError("a colour district's row is not read whole")
    if len(rounds) != len(_COLOURS):
        raise ValueError("not all colour districts are read")
    names = [f"{colour} körzet" for colour in _COLOURS.values()]
    if not district:
        raise SourceArgumentRequiredWithSuggestions(
            "district", "the selective waste differs by district", names
        )

    text = district.strip()
    bracket = re.fullmatch(r"(.*?)\s*\(([^()]*)\)", text)
    name, day_name = (bracket[1], bracket[2]) if bracket else (text, "")
    if recurrence.weekday(name) is not None and not bracket:
        name, day_name = "", name
    wanted = lookups.normalize_loose(name).removesuffix(" korzet")
    day = recurrence.weekday(day_name)
    if (wanted and wanted not in (*_COLOURS, "vecses")) or (
        day_name and (day is None or day > 4)
    ):
        raise SourceArgumentNotFoundWithSuggestions("district", district, names)

    found: Rows = []
    if wanted in _COLOURS:
        round_ = f"{_COLOURS[wanted]} körzet"
        found += [(date, SELECTIVE) for date in rounds[round_]]
    if day is not None:
        dates = _next_working_days(_every_week(_year(layout), day), _suspended(layout))
        found += [(date, MIXED) for date in dates]
    if not found:
        raise SourceArgumentRequiredWithSuggestions(
            "district", "the selective waste differs by district", names
        )
    return found


_HOUSEHOLD_READERS = {"morahalom": _morahalom, "vecses": _vecses}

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
    city = lookups.normalize_loose(params.get("city") or "")
    district, street = params.get("district"), params.get("street")
    if isinstance(calendar, bytes):
        return sorted(_gyal(calendar).rows(district, street))
    if household := _HOUSEHOLD_READERS.get(city):
        rows = household(calendar, district)
    elif reader := _READERS.get(city):
        rows = reader(calendar).rows(district, street)
    else:
        return None
    if city != "vecses":  # its two tree days go by the side of the railway
        greens = [date for date, kind in rows if kind == GREEN]
        day = Counter(date.weekday() for date in greens).most_common(1)
        listed = {date for date, _kind in rows}
        rows = rows + [
            (date, TREE)
            for date in tree_dates(calendar, day[0][0] if day else None)
            if date not in listed
        ]
    return sorted(rows)


class LayoutParser(Parser["list[Any]"]):
    """A calendar PDF's word layout, or a presentation's bytes as they are."""

    def __init__(self, *, min_words: int) -> None:
        self._pdf = parsers.PdfWordLayoutParser(min_words=min_words)

    def __call__(self, response: Any, source: BaseSource | None = None) -> list[Any]:
        if response.content.startswith(b"PK"):
            return [response.content]
        return list(self._pdf(response, source))
