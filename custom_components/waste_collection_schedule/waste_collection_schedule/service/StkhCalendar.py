"""Reader for the calendars of STKH Sopron és Térsége Nonprofit Kft. (Hungary).

A settlement's page links one or more PDFs per year, in three layouts:

* **Table** (about 210 settlements): a row of "MM.DD." dates per month for the
  selective and the green waste.
* **Grid** (Bük, Celldömölk, Kőszeg, Sárvár...): a line per day of the month
  with the codes of the rounds in it: "V2" (mixed), "SZ1" (selective), "Z1"
  (green), "K1" (Christmas trees, the round of "Z1"). The following pages list
  the streets of each code, those of the mixed rounds by weekday.
* **Street lists** (Sopron, Kapuvár): a list per waste type, naming each street's
  round and that round's dates.

The mixed waste has dates in the grids alone. Elsewhere only its weekday is
printed, in a note under a village's table or in a street list of the mixed waste,
and that day is taken as every week of the calendar, holidays included: the
provider says the days do not change on public holidays
(https://stkh.hu/szolgaltatasaink/kommunalis-hulladekgyujtes/), and its dated town
calendars collect on 1 January too. The other waste types have printed dates only.

Everything is brought to one shape, :class:`Calendar`: dated rows with the
round they belong to, and the rounds of each street. A street in two rounds (by
house number, usually) is asked for as ``district``; a waste type whose list
does not name the street gets no dates. Neither is guessed.
"""

from __future__ import annotations

import datetime
import itertools
import logging
import re
import unicodedata
import weakref
from calendar import monthrange
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from html import unescape
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser, PdfTextFragment, PdfWordLayout
from waste_collection_schedule.service.HuCalendarGrid import (
    GREEN,
    MIXED,
    SELECTIVE,
)
from waste_collection_schedule.transformers import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

Row = tuple[datetime.date, str, str]
Words = Sequence[PdfTextFragment]

_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
# ("csütörök" is a misprint of Fertőszentmiklós's calendar.)
_WEEKDAY = r"(?:hétfő|kedd|szerda|csütört?ök|péntek|szombat)"
_SHORT_DAYS = {"H": 0, "K": 1, "Sze": 2, "Cs": 3, "P": 4, "Szo": 5, "V": 6}
_KINDS = {"V": MIXED, "SZ": SELECTIVE, "Z": GREEN, "K": GREEN}
_LETTERS = {MIXED: "V", SELECTIVE: "SZ", GREEN: "Z"}

# "01.11.", "05.03.,"; "0601." is a misprint of Sopron's list.
_DATE = re.compile(r"(0\d|1[0-2])\.?([0-3]\d)\.?,?$")
_CODE = re.compile(r"(V|SZ|Z|K)(\d?)$", re.IGNORECASE)
_DAY = re.compile(r"(\d{1,2})\.(H|K|Sze|Cs|P|Szo|V)?$")
# "SZ 1.: ", "K1, Z1.: ", "V1-Hétfő: ", "Hétfő: "
_HEAD = re.compile(
    rf"(?:(?:(?:V|SZ|Z|K)\s?\d\s*,\s*)?(?P<kind>V|SZ|Z|K)\s?(?P<number>\d)\.?"
    rf"(?:\s*-\s*(?:{_WEEKDAY}))?|(?P<day>{_WEEKDAY}))\s*:\s*",
    re.IGNORECASE,
)
# What ends a list of streets.
_FOOT = re.compile(
    r"Kérjük|Részletesebb|Szolgáltató|A társasházak|A több ürítésre|Karácsonyfa|"
    r"Zsákos|STKH|Vegyes|Kommunáli|Zöldhulladék|Annak ellenére|A hagyományos"
)
_NOTE = re.compile(r"Vegyes hulladékgyűjtési nap(?:ok)?\s*:\s*(.*)")
# A day in a street list of the mixed waste ("Csütörötk" is a misprint of Kapuvár's).
_LIST_DAY = re.compile(
    r"(?:hétfő|kedd|szerda|csütörtök|csütörök|csütörötk|péntek|szombat),?",
    re.IGNORECASE,
)
_OTHER_STREETS = re.compile(
    rf"({_WEEKDAY})\s*,\s*(?:de\s+)?az alábbi utcákat\s+({_WEEKDAY})(?:en|i napon)?"
    r"\s*gyűjtjük\s*:\s*(.*)",
    re.IGNORECASE | re.DOTALL,
)


@dataclass
class Weekly:
    """What one period says of the mixed waste's weekday, without dates."""

    # The day of every street not named below.
    days: set[str] = field(default_factory=set)
    # {street as printed: its days}
    streets: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class Calendar:
    """What the PDFs of one year say."""

    # (date, waste type, round): the round is "" where it is everybody's.
    rows: list[Row] = field(default_factory=list)
    # {waste type: {street as printed: its rounds}}
    streets: dict[str, dict[str, set[str]]] = field(default_factory=dict)
    # {(first day, last day): the mixed waste's weekday in that time}
    weekly: dict[tuple[datetime.date, datetime.date], Weekly] = field(
        default_factory=dict
    )

    def add(self, other: Calendar) -> None:
        self.rows.extend(other.rows)
        for period, said in other.weekly.items():
            mine = self.weekly.setdefault(period, Weekly())
            mine.days |= said.days
            for name, days in said.streets.items():
                mine.streets.setdefault(name, set()).update(days)
        for kind, streets in other.streets.items():
            for name, rounds in streets.items():
                self.streets.setdefault(kind, {}).setdefault(name, set()).update(rounds)


def _lines(words: Words, tolerance: float = 3.0) -> list[list[PdfTextFragment]]:
    """The words of one page line by line, top to bottom."""
    lines: list[list[PdfTextFragment]] = []
    for word in sorted(words, key=lambda w: (w.page, -w.y, w.x)):
        if (
            lines
            and lines[-1][0].page == word.page
            and lines[-1][0].y - word.y <= tolerance
        ):
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda w: w.x) for line in lines]


def _text(words: Iterable[PdfTextFragment]) -> str:
    return " ".join(word.text for word in words)


def _month_columns(words: Words) -> dict[int, float]:
    """The x of each month's heading: {month: x}."""
    columns: dict[int, float] = {}
    for word in words:
        month = recurrence.month(word.text.strip(",.-").lower(), "hu")
        if month and len(word.text) > 3:
            columns.setdefault(month, word.x)
    return columns


def _nearest(columns: dict[int, float], x: float) -> int:
    return min(columns, key=lambda month: abs(columns[month] - x))


def _plain(text: str) -> str:
    """Without accents and case, the punctuation kept."""
    letters = unicodedata.normalize("NFKD", " ".join(text.split()).casefold())
    return "".join(c for c in letters if not unicodedata.combining(c))


def _weekday(name: str) -> int:
    return ("hét", "ked", "sze", "csü", "pén", "szo").index(name[:3].lower())


# --- streets -----------------------------------------------------------------

_TYPES = {
    "u": "utca",
    "utc": "utca",
    "krt": "korut",
    "ltp": "lakotelep",
    "d": "dulo",
}


_KINDS_OF_STREET = frozenset(
    "dulo korut koz lakopark lakotelep liget major park setany sor telep ter tere ut "
    "uta utca utja".split()
)


@dataclass(frozen=True)
class _Street:
    """A printed street: its name's words and what restricts it to a part."""

    words: tuple[str, ...]
    part: str


def _street(printed: str) -> _Street:
    text = _plain(printed)
    name = re.split(r"[(\d]", text, maxsplit=1)[0]
    if not re.search(r"[a-z]", name):  # "48-as u."
        name = text
    part = re.sub(r"[^0-9a-z]+", " ", text[len(name) :]).strip()
    words = [_TYPES.get(w, w) for w in re.findall(r"[a-z0-9]+", name)]
    return _Street(tuple(words), part)


def _alike(one: tuple[str, ...], other: tuple[str, ...]) -> bool:
    """Whether two spellings can be one street: "Ady E. u.", "Ady Endre utca"."""

    def abbreviated(a: str, b: str) -> bool:
        return (
            min(len(a), len(b)) <= 2
            and not {a, b} & _KINDS_OF_STREET  # "út" is not short for "utca"
            and (a.startswith(b) or b.startswith(a))
        )

    return len(one) == len(other) and all(
        a == b or abbreviated(a, b) for a, b in zip(one, other, strict=True)
    )


# A missing comma: "Erdély u. Hársfa u.", "13-ig Aranyeső utca"; but one entry is
# "Kossuth Lajos utca Tompa M. u-tól nyugatra".
_NO_COMMA = re.compile(
    r"((?:\bu\.|\b(?:utca|köz|tér|körút)|\bkrt\.|\d-ig))\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ])"
    r"(?![^,]*u-t[óő]l)"
)


def _entries(text: str) -> list[str]:
    """The streets of a printed list, a house number range kept with its street."""
    found: list[str] = []
    text = _NO_COMMA.sub(r"\1, ", text)
    for part in re.split(r",(?![^()]*\))", text):
        name = " ".join(part.split()).strip(" .") if part else ""
        if not name:
            continue
        # "Akácfa u. 40-ig, 13-ig"
        if found and re.fullmatch(r"\d+\.?\s*-?\s*(?:ig|t[óő]l)?", name):
            found[-1] += f", {name}"
        else:
            found.append(" ".join(part.split()))
    return found


def _loosely_alike(one: tuple[str, ...], other: tuple[str, ...]) -> bool:
    """Whether two lists may mean one street that each spells its own way.

    "Bem utca" and "Bem József utca", "Agyag u." and "Agyag út", "Brecht Rezső"
    and "Becht Rezső". Only for names that found no better match in the other
    lists; a square is never taken for a street.
    """

    def split(words: tuple[str, ...]) -> tuple[list[str], str]:
        names = [w for w in words if w != "dr"]
        kind = names.pop() if len(names) > 1 and names[-1] in _KINDS_OF_STREET else ""
        return names, "utca" if kind.startswith("ut") else kind

    (names, kind), (others, other_kind) = split(one), split(other)
    if kind != other_kind:
        # "Arany János" is "Arany János utca", but "Bécsi domb" not "Bécsi út".
        return not (kind and other_kind) and names == others
    if len(names) > len(others):
        names, others = others, names
    if len(names) < len(others):
        # "Házhegyi erdő u." is not "Házhegyi utca".
        more = set(others[len(names) :])
        return names == others[: len(names)] and not more & {"domb", "erdo", "hegy"}
    differing = [(a, b) for a, b in zip(names, others, strict=True) if a != b]
    if not differing:
        return True
    a, b = differing[0]
    return len(differing) == 1 and _one_letter_off(a, b)


def _one_letter_off(one: str, other: str) -> bool:
    if min(len(one), len(other)) < 6 or one[0] != other[0]:
        return False
    start = len(_common_prefix(one, other))
    end = len(_common_prefix(one[start:][::-1], other[start:][::-1]))
    return max(len(one), len(other)) - start - end <= 1


def _common_prefix(one: str, other: str) -> str:
    pairs = itertools.takewhile(lambda p: p[0] == p[1], zip(one, other, strict=False))
    return "".join(a for a, _b in pairs)


@dataclass
class _Listed:
    """One street of the lists: its spellings and its rounds per waste type."""

    street: _Street
    names: list[str]
    rounds: dict[str, set[str]]

    def take(self, other: _Listed) -> None:
        self.names += other.names
        for kind, rounds in other.rounds.items():
            self.rounds.setdefault(kind, set()).update(rounds)

    @property
    def name(self) -> str:
        """The fullest spelling."""
        return max(self.names, key=lambda name: (len(name), name))


def listed_streets(calendar: Calendar) -> list[_Listed]:
    """The streets of the lists, each once, however the lists spell it."""
    found: list[_Listed] = []
    every = [
        _Listed(_street(name), [name], {kind: set(rounds)})
        for kind, by_name in sorted(calendar.streets.items())
        for name, rounds in by_name.items()
    ]
    for item in sorted(every, key=lambda i: (-len(i.names[0]), i.names[0])):
        parts = [f for f in found if f.street.part == item.street.part]
        same = [f for f in parts if f.street.words == item.street.words] or [
            f for f in parts if _alike(f.street.words, item.street.words)
        ]
        if len(same) == 1:
            same[0].take(item)
        else:
            found.append(item)

    def partners(item: _Listed) -> list[_Listed]:
        return [
            other
            for other in found
            if other is not item
            and other.street.part == item.street.part
            and not other.rounds.keys() & item.rounds.keys()
            and _loosely_alike(item.street.words, other.street.words)
        ]

    pairs = {id(item): partners(item) for item in found}
    gone: set[int] = set()
    for item in found:
        match = pairs[id(item)]
        if id(item) in gone or len(match) != 1 or len(pairs[id(match[0])]) != 1:
            continue
        item.take(match[0])
        gone.add(id(match[0]))
    found = [item for item in found if id(item) not in gone]

    # A part of a street ("Arany J. u. (5-25)") also has what a list says of the
    # whole street, and the whole street all its parts' rounds.
    whole = {item.street.words: item for item in found if not item.street.part}
    for item in [i for i in found if i.street.part]:
        base = whole.get(item.street.words)
        if base is None:
            alike = [
                w for w in whole.values() if _alike(w.street.words, item.street.words)
            ]
            base = alike[0] if len(alike) == 1 else None
        if base is None:
            continue
        own = {kind: set(rounds) for kind, rounds in item.rounds.items()}
        for kind, rounds in base.rounds.items():
            item.rounds.setdefault(kind, set(rounds))
        for kind, rounds in own.items():
            base.rounds.setdefault(kind, set()).update(rounds)
    return sorted(found, key=lambda item: _plain(item.name))


def _find(streets: Sequence[_Listed], value: str) -> _Listed | None:
    wanted = _street(value)
    by_name = [s for s in streets if _plain(value) in map(_plain, s.names)]
    parts = [s for s in streets if s.street.part == wanted.part]
    for found in (
        by_name,
        [s for s in parts if wanted.words in [_street(n).words for n in s.names]],
        [
            s
            for s in parts
            if any(_alike(_street(n).words, wanted.words) for n in s.names)
        ],
    ):
        if len(found) == 1:
            return found[0]
    return None


# --- the layouts ---------------------------------------------------------------


def _read_table(words: Words, year: int) -> Calendar:
    """A row of dates per waste type."""
    calendar = Calendar()
    columns = _month_columns(words)
    labels = {
        SELECTIVE: [w for w in words if w.text.lower() == "szelektív"],
        GREEN: [w for w in words if w.text.lower() == "zöldhulladék"],
    }
    dates = [(w, found) for w in words if (found := _DATE.fullmatch(w.text))]
    if not dates or not columns:
        raise ValueError("no dates in the table of an STKH calendar")
    # The labels stand in the table, the same words also in the text above it.
    rows = {
        kind: min(found, key=lambda w: w.y).y for kind, found in labels.items() if found
    }
    for word, found in dates:
        kind = min(rows, key=lambda k: abs(rows[k] - word.y))
        date = datetime.date(year, int(found[1]), int(found[2]))
        if _nearest(columns, word.x) != date.month:
            continue  # a misprint: which month is meant is not known
        calendar.rows.append((date, kind, ""))

    return calendar


def _read_note(lines: Words) -> Weekly | None:
    """The mixed waste's weekday in the note under a village's table.

    ``lines`` are the page's text lines, which keep the note apart from the text
    beside it. A day of its own for some streets is read too. A note that leaves
    the day to a street list ("körzetbeosztás szerint szerda vagy ...") gives
    nothing.
    """
    head = next((w for w in lines if w.text.startswith("Vegyes hulladékgyűj")), None)
    if head is None:
        return None
    foot = max(
        (w.y for w in lines if w.text.startswith("Szolgáltató") and w.y < head.y),
        default=0,
    )
    beside = min((w.x for w in lines if w.text.startswith("Kérjük")), default=1e6)
    body = sorted(
        (w for w in lines if foot + 3 < w.y <= head.y and w.x < beside - 100),
        key=lambda w: -w.y,
    )
    note = _NOTE.search(" ".join(_text(body).split()))
    if note is None:
        return None
    if re.fullmatch(_WEEKDAY, note[1], re.IGNORECASE):
        return Weekly({_WEEKDAYS[_weekday(note[1])]})
    if other := _OTHER_STREETS.fullmatch(note[1]):
        day = _WEEKDAYS[_weekday(other[2])]
        return Weekly(
            {_WEEKDAYS[_weekday(other[1])]},
            {street: {day} for street in _entries(other[3])},
        )
    return None


def _names(words: Words) -> Iterator[tuple[float, str]]:
    """The names of a street list's rows: (the middle of the row, name)."""
    rows: list[list[list[PdfTextFragment]]] = []
    for line in _lines(words):
        # A wrapped name's lines stand closer (13.6) than two rows do (14.9).
        if rows and rows[-1][-1][0].y - line[0].y < 14.3:
            rows[-1].append(line)
        else:
            rows.append([line])
    for row in rows:
        name = " ".join(_text(line) for line in row)
        height = sum(line[0].y for line in row) / len(row)
        yield height, name.removesuffix("nincs szerződés").strip()


def _read_mixed_list(
    layout: PdfWordLayout, year: int, month: int, last: int
) -> Calendar:
    """The weekday of each street's mixed waste, from one month to another.

    The first column of days is the one for everybody; those to its right are
    the further days of customers emptied two or three times a week.
    """
    streets: dict[str, set[str]] = {}
    for page in sorted({w.page for w in layout.words}):
        words = [w for w in layout.words if w.page == page]
        head = min((w.y for w in words if w.text.upper() == "NAPJA"), default=None)
        if head is None:
            continue
        foot = max((w.y for w in words if w.text == "Szolgáltató"), default=0)
        body = [w for w in words if foot + 3 < w.y < head - 5]
        days = [w for w in body if _LIST_DAY.fullmatch(w.text)]
        if not days:
            continue
        left = min(w.x for w in days)
        first = [w for w in days if w.x < left + 60]
        for height, name in _names([w for w in body if w.x < left - 10]):
            found = {
                _WEEKDAYS[_weekday(w.text)] for w in first if abs(w.y - height) <= 8
            }
            if found:
                streets.setdefault(name, set()).update(found)
    end = datetime.date(year, last, monthrange(year, last)[1])
    period = (datetime.date(year, month, 1), end)
    return Calendar(weekly={period: Weekly(streets=streets)})


def _mixed_days(calendar: Calendar, said: Weekly, street: str) -> set[str] | None:
    """The days the mixed waste's list gives the street, ``None`` if not named.

    It is paired with the dated lists as they are with each other: a spelling of
    its own, or a part of a street the list names whole.
    """
    lists = Calendar(streets={**calendar.streets, MIXED: said.streets})
    found = _find(listed_streets(lists), street)
    return found.rounds.get(MIXED) if found else None


def _weekly_dates(calendar: Calendar, street: str | None) -> set[datetime.date]:
    """The mixed waste days of a year that prints its weekday only.

    Nothing where it depends on the street and none is given, or where the
    street has, or may have, more than one day.
    """
    # A grid dates the mixed waste itself (and Körmend has a list beside it).
    if MIXED in calendar.streets or any(kind == MIXED for _, kind, _ in calendar.rows):
        return set()
    dates: set[datetime.date] = set()
    for (first, last), said in calendar.weekly.items():
        days = said.days
        if said.streets:
            if not street:
                continue
            if named := _mixed_days(calendar, said, street):
                days = named
            elif any(
                _loosely_alike(_street(name).words, _street(street).words)
                for name in said.streets
            ):
                continue  # perhaps one of them: not known
        if len(days) != 1:
            continue
        weekday = _weekday(next(iter(days)))
        dates.update(
            recurrence.recurring_within(
                recurrence.next_weekday(weekday, on_or_after=first),
                recurrence.WEEKLY,
                not_before=first,
                until=last,
            )
        )
    return dates


def _read_grid(layout: PdfWordLayout, year: int) -> Calendar:
    """A line per day of the month, the rounds as codes beside the day."""
    calendar = Calendar()
    words = [w for w in layout.words if w.page == 0]
    columns = _month_columns(words)
    if len(columns) != 12:
        raise ValueError("an STKH calendar without twelve months")
    top = min(w.y for w in words if len(w.text) > 3 and w.x == columns[6])
    days: dict[int, datetime.date | None] = {}
    by_weekday: Counter[tuple[int, str]] = Counter()
    for line in _lines([w for w in words if w.y < top - 3]):
        days.clear()
        pending: tuple[int, int] | None = None
        for word in line:
            month = _nearest(columns, word.x)
            if (day := _DAY.fullmatch(word.text)) is not None:
                if day[2]:
                    days[month] = _checked(year, month, int(day[1]), day[2])
                else:
                    pending = (month, int(day[1]))
            elif pending and pending[0] == month and word.text in _SHORT_DAYS:
                days[month] = _checked(year, *pending, word.text)
                pending = None
            elif (code := _CODE.fullmatch(word.text)) and days.get(month):
                kind = _KINDS[code[1].upper()]
                name = _LETTERS[kind] + code[2] if code[2] else ""
                date = days[month]
                assert date is not None
                calendar.rows.append((date, kind, name))
                if kind == MIXED:
                    by_weekday[date.weekday(), name] += 1
    # Every named round has a name per type, or none has ("Z" beside "SZ1").
    usual = {
        day: max(
            (n for (d, n) in by_weekday if d == day), key=lambda n: by_weekday[day, n]
        )
        for day in {d for d, _name in by_weekday}
    }
    for kind, name, streets in _street_sections(layout):
        round_ = usual.get(_weekday(name)) if kind is None else name
        if round_:
            for street in streets:
                calendar.streets.setdefault(kind or MIXED, {}).setdefault(
                    street, set()
                ).add(round_)
    return calendar


def _read_undated_list(layout: PdfWordLayout) -> Calendar:
    """The streets of a grid's rounds in a file of their own."""
    calendar = Calendar()
    for kind, name, streets in _street_sections(layout, first_page=0):
        # The mixed rounds have a name in the grid, and here only a weekday.
        if kind is not None:
            for street in streets:
                calendar.streets.setdefault(kind, {}).setdefault(street, set()).add(
                    name
                )
    return calendar


def _checked(year: int, month: int, day: int, weekday: str) -> datetime.date:
    date = datetime.date(year, month, day)
    if date.weekday() != _SHORT_DAYS[weekday]:
        raise ValueError(f"{date} is printed as {weekday!r} in an STKH calendar")
    return date


def _street_sections(
    layout: PdfWordLayout, first_page: int = 1
) -> Iterator[tuple[str | None, str, list[str]]]:
    """The lists after the grid: (waste type, round, streets).

    Without a waste type the round is a weekday ("Hétfő: ..."), of the mixed
    waste.
    """
    head: re.Match | None = None
    body: list[str] = []

    def section() -> Iterator[tuple[str | None, str, list[str]]]:
        if head is None:
            return
        if head["day"]:
            yield None, head["day"], _entries(" ".join(body))
        else:
            kind = _KINDS[head["kind"].upper()]
            yield kind, _LETTERS[kind] + head["number"], _entries(" ".join(body))

    for line in _lines([w for w in layout.words if w.page >= first_page]):
        text = _text(line)
        if found := _HEAD.match(text):
            yield from section()
            head, body = found, [text[found.end() :]]
        elif _FOOT.match(text) or (text.isupper() and len(text) > 3):
            yield from section()
            head = None
        elif head is not None:
            body.append(text)
    yield from section()


def _read_round_list(layout: PdfWordLayout, year: int, kind: str) -> Calendar:
    """The round of each street, with the dates of that round in its row."""
    calendar = Calendar()
    streets: dict[str, set[str]] = {}
    seen: dict[str, Counter[datetime.date]] = {}
    rows_of: Counter[str] = Counter()
    letter = _LETTERS[kind]
    for page in sorted({w.page for w in layout.words}):
        words = [w for w in layout.words if w.page == page]
        head = next((w for w in words if w.text == "Körzet"), None)
        columns = _month_columns(words)
        if head is None or not columns:
            continue
        first = min(columns.values())
        below = [w for w in words if w.y < head.y - 8]
        middle = (head.x + first) / 2
        numbers = [
            w
            for w in below
            if abs(w.x - head.x) < 25 and re.fullmatch(r"\d\d?", w.text)
        ]
        if not numbers:
            continue

        def row(word: PdfTextFragment, numbers: Words = tuple(numbers)) -> int:
            return min(range(len(numbers)), key=lambda i: abs(numbers[i].y - word.y))

        names: dict[int, list[PdfTextFragment]] = {}
        for word in below:
            if word.x < head.x - 25 and word.y > _numbers_end(numbers):
                names.setdefault(row(word), []).append(word)
            elif word.x > middle - 25 and (found := _DATE.fullmatch(word.text)):
                name = letter + numbers[row(word)].text
                try:
                    date = datetime.date(year, int(found[1]), int(found[2]))
                except ValueError:
                    continue
                seen.setdefault(name, Counter())[date] += 1
        for index, number in enumerate(numbers):
            rows_of[letter + number.text] += 1
            if index in names:
                street = " ".join(_text(line) for line in _lines(names[index]))
                streets.setdefault(street, set()).add(letter + number.text)
    if not streets:
        return _read_common_round(layout, year, kind)
    calendar.streets[kind] = streets
    for name, dates in seen.items():
        # A date in fewer than half of the round's rows is a misprint of one.
        calendar.rows += [
            (date, kind, name)
            for date, count in dates.items()
            if count * 2 >= rows_of[name]
        ]
    return calendar


def _read_common_round(layout: PdfWordLayout, year: int, kind: str) -> Calendar:
    """A street list without a round column: every street has the same dates."""
    seen: Counter[datetime.date] = Counter()
    for word in layout.words:
        if found := _DATE.fullmatch(word.text):
            seen[datetime.date(year, int(found[1]), int(found[2]))] += 1
    if not seen:
        raise ValueError("no street in a street list of STKH")
    usual = max(seen.values())
    if any(usual * 0.1 < count < usual * 0.9 for count in seen.values()):
        raise ValueError("the streets of an STKH list differ, but name no round")
    return Calendar([(d, kind, "") for d, count in seen.items() if count * 2 > usual])


def _numbers_end(numbers: Words) -> float:
    """Where the last row of a page ends, above its footer."""
    return min(w.y for w in numbers) - 30


def read_calendar(
    layout: PdfWordLayout, year: int, month: int = 1, last: int = 12
) -> Calendar:
    """One PDF of a settlement, of the given year.

    ``month`` and ``last`` are the months a street list without dates is for.
    """
    words = [w for w in layout.words if w.page == 0]
    text = " ".join(_text(line) for line in _lines(words))
    if re.search(r"\(kommunális\) hulladékgyűjtési napok", text):
        return _read_mixed_list(layout, year, month, last)
    if re.search(r"\(szelektív\) hulladékgyűjtési napok", text):
        return _read_round_list(layout, year, SELECTIVE)
    if re.search(r"gyűjtési napok \d{4}", text) and "karácsonyfa" in text.lower():
        return _read_round_list(layout, year, GREEN)
    if re.search(r"Hulladéknaptár\s+\d{4}", text):
        return _read_grid(layout, year)
    if not any(_DATE.fullmatch(w.text) for w in words):
        return _read_undated_list(layout)
    calendar = _read_table(words, year)
    if said := _read_note([line for line in layout.lines if line.page == 0]):
        months = _month_columns(words)
        last = max(months)
        end = datetime.date(year + last // 12, last % 12 + 1, 1)
        period = (
            datetime.date(year, min(months), 1),
            end - datetime.timedelta(days=1),
        )
        calendar.weekly[period] = said
    return calendar


# --- the settlement's calendars ------------------------------------------------


def settlements(response: Any, *_keys: Any, **_params: Any) -> dict[str, str]:
    """A page of the settlement index: {name: address of its page}."""
    return {
        unescape(item["title"]["rendered"]).strip(): item["link"]
        for item in response.json()
    }


def settlement_page(*pages: Mapping[str, str] | None, **params: Any) -> str:
    """The page of the configured settlement."""
    return lookups.resolve(
        {name: link for page in pages for name, link in (page or {}).items()},
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def calendar_links(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The calendars and street lists on a settlement's page, from this half-year on.

    "Hulladéknaptár – Acsád, 2026. II. Félév", "Sopron szelektív utcalista 2027".
    The bulky waste's calls ("Lomtalanítási ...") are left out. When nothing is
    current, the latest year's are taken.
    """
    today = datetime.date.today()
    links: dict[str, tuple[int, int]] = {}
    for anchor in parsers.HtmlParser("a[data-caption][href]")(response):
        caption, url = str(anchor["data-caption"]), str(anchor["href"])
        if "omtalan" in caption + url or not url.lower().endswith(".pdf"):
            continue
        if period := _period(caption):
            links[url] = period
    if not links:
        raise ValueError(f"no calendar on {response.url}")
    current = [
        url
        for url, (year, last_month) in links.items()
        if (year, last_month) >= (today.year, today.month)
    ]
    newest = max(year for year, _month in links.values())
    return current or [url for url, (year, _month) in links.items() if year == newest]


def _period(text: str) -> tuple[int, int] | None:
    """The year and the last month a caption or file name says it covers."""
    year = re.search(r"(?<!\d)(20\d\d)(?!\d)", text)
    if year is None:
        return None
    first_half = re.search(r"(?<!I)I\. ?félév|felev-1", text, re.IGNORECASE)
    return int(year[1]), 6 if first_half else 12


class SettlementCalendarParser(Parser["list[IcsEvent]"]):
    """The collections of a settlement's calendars at the configured address.

    Reads the source's ``street`` and ``district`` params; see
    :func:`_chosen_rounds` for what they select.
    """

    _layout = parsers.PdfWordLayoutParser(reading_order=False, include_form_text=True)

    def __init__(self) -> None:
        # The form reads the same downloads once per question.
        self._read: weakref.WeakKeyDictionary[
            Any, tuple[int, Calendar | ValueError]
        ] = weakref.WeakKeyDictionary()

    def _calendar(self, response: Any) -> tuple[int, Calendar | ValueError]:
        """The year of a file and what it says, or why it cannot be read."""
        if response not in self._read:
            layout = self._layout(response)[0]
            top = " ".join(w.text for w in layout.words if w.page == 0)
            name = unquote(str(response.url).rsplit("/", 1)[-1])
            period = _period(name) or _period(top)
            if period is None:
                raise ValueError(f"no year in {response.url}")
            read: Calendar | ValueError
            try:
                months = (1, period[1])
                if re.search(r"felev-2|II\. ?félév", f"{name} {top}"):
                    months = (7, 12)
                read = read_calendar(layout, period[0], *months)
            except ValueError as error:
                read = error
            self._read[response] = (period[0], read)
        return self._read[response]

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        params = source.params if source is not None else {}
        responses = response if isinstance(response, (list, tuple)) else [response]
        files = [(item.url, *self._calendar(item)) for item in responses]
        latest = max(year for _url, year, _read in files)
        years: dict[int, Calendar] = {}
        for url, year, read in files:
            if isinstance(read, Calendar):
                years.setdefault(year, Calendar()).add(read)
            elif year == latest:
                raise read
            else:
                # The year that is ending; next year's calendar is there.
                _LOGGER.warning(
                    "Left out an STKH calendar of %s, %s: %s", year, url, read
                )
        events: set[tuple[datetime.date, str]] = set()
        street = params.get("street")
        for year, calendar in sorted(years.items()):
            # A street that only the mixed waste's list names is no mistake.
            mixed_only = (
                street
                and not _find(listed_streets(calendar), street)
                and any(
                    len(_mixed_days(calendar, said, street) or ()) == 1
                    for said in calendar.weekly.values()
                )
            )
            rounds = _chosen_rounds(
                calendar,
                street,
                params.get("district"),
                strict=year == latest and not mixed_only,
            )
            events.update((date, MIXED) for date in _weekly_dates(calendar, street))
            events.update(
                (date, kind)
                for date, kind, name in calendar.rows
                if not name or name == rounds.get(kind)
            )
        return [IcsEvent(date, kind) for date, kind in sorted(events)]


def _chosen_rounds(
    calendar: Calendar, street: str | None, district: str | None, *, strict: bool
) -> dict[str, str]:
    """The round of each waste type at this address.

    ``district`` names rounds outright ("SZ1; Z2", or the mixed waste's weekday),
    the street tells the others. ``strict`` asks for what is missing or wrong; an
    earlier year's calendar, whose rounds may be named otherwise, is read as far
    as the answers go.
    """
    rounds: dict[str, set[str]] = {}
    for _date, kind, name in calendar.rows:
        if name:
            rounds.setdefault(kind, set()).add(name)
    if not rounds:
        return {}
    by_key = {
        _plain(name): (kind, name) for kind, names in rounds.items() for name in names
    }
    chosen: dict[str, str] = {}
    for part in (district or "").split(";"):
        key = _plain(part).replace(" ", "")
        if key in by_key:
            kind, name = by_key[key]
            chosen[kind] = name
        elif key and strict:
            raise SourceArgumentNotFoundWithSuggestions(
                "district", district, _answers(rounds, {})
            )
    for kind, names in rounds.items():
        if len(names) == 1 and kind not in calendar.streets:
            chosen.setdefault(kind, next(iter(names)))
    streets = listed_streets(calendar)
    open_rounds = {kind: names for kind, names in rounds.items() if kind not in chosen}
    if street:
        listed = _find(streets, street)
        if listed is None and streets and strict:
            raise SourceArgumentNotFoundWithSuggestions(
                "street", street, [item.name for item in streets]
            )
        for kind in list(open_rounds):
            if kind not in calendar.streets:
                continue
            told = listed.rounds.get(kind) if listed else None
            if told and len(told) > 1:
                open_rounds[kind] = told
                continue
            if told:
                chosen[kind] = next(iter(told))
            del open_rounds[kind]
    elif streets and open_rounds and not district and strict:
        raise SourceArgumentRequiredWithSuggestions(
            "street",
            "the collection days differ by street",
            [item.name for item in streets],
        )
    if open_rounds and strict:
        raise SourceArgumentRequiredWithSuggestions(
            "district",
            "the collection days differ by district",
            _answers(open_rounds, chosen if district else {}),
        )
    return chosen


def _answers(rounds: Mapping[str, set[str]], given: Mapping[str, str]) -> list[str]:
    """Every complete ``district``: one round of each waste type, "SZ1; V2"."""
    choices = [
        sorted(names, key=_round_order) for _kind, names in sorted(rounds.items())
    ]
    return [
        "; ".join((*given.values(), *picked)) for picked in itertools.product(*choices)
    ]


def _round_order(name: str) -> tuple[int, str]:
    return (_WEEKDAYS.index(name) if name in _WEEKDAYS else -1, name)
