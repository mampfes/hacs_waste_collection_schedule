"""The waste calendars of the settlements MOHU BUDAPEST Zrt. serves around Budapest.

A settlement's page links a PDF per year. Its table prints the dates of the
selective and the green waste month by month. The larger towns are split into
rounds, with the streets of each printed in the same PDF:

* the dates of every district on the first page and the streets on the next ones
  (Csömör, Fót, Kistarcsa, Mogyoród, Nagytarcsa, Pécel). Fót prints the days of both
  its rounds in one cell ("7/8, 21/22");
* the dates beside the streets they belong to (Budakalász, Pomáz, Szentendre);
* two parts of the town told in words, without a street list (Leányfalu).

The dates of these two are read as printed. The mixed waste is taken every week
("minden hét KEDD"), so its weekday is expanded over the calendar's year. The weekday
is that of the whole settlement ("Vegyes hulladékgyűjtési nap: SZERDA"), of the
district the street is in, or of the street in a list of its own (Fót, Pécel, Pomáz,
Szentendre, and Budakalász in its calendar of 2025). MOHU BUDAPEST collects on public
holidays as on any other day. Some streets are missing from these lists or stand under
two weekdays: there the weekday can be chosen as the waste sector.

A calendar whose rounds and lists do not add up is refused.
"""

from __future__ import annotations

import datetime
import itertools
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar
from urllib.parse import unquote, urljoin

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import (
    Parser,
    PdfTextFragment,
    PdfVector,
    PdfWordLayout,
)
from waste_collection_schedule.response_shape import ResponseShapeError
from waste_collection_schedule.transformers import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

MIXED = "Vegyes"
SELECTIVE = "Szelektív"
GREEN = "Zöldhulladék"

Words = Sequence[PdfTextFragment]
_T = TypeVar("_T")

_LABELS = {"szelektív": SELECTIVE, "zöldhulladék": GREEN}
# "CSÖMÖR I. körzet - vegyes hulladék KEDD", "PÉCEL - szelektív hulladék PÉNTEK
# (Szelektív 2.)", "SZELEKTÍV HULLADÉK - PÉNTEK - Budakalász II. körzet".
_LIST_HEAD = re.compile(
    r"\bkörzet\b|\bszelektív hulladék\b.*\(szelektív \d", re.IGNORECASE
)
# "Szentendre (Hétfő) H1; H3 Acél utca, ..."
_CELL_HEAD = re.compile(
    r"\S+ \((Hétfő|Kedd|Szerda|Csütörtök|Péntek)\)\s*((?:[A-Z]{1,2}\d;?\s*)+)"
)
_FOOT = re.compile(
    r"(?:Vegyes|Szelektív) hulladék\s?gyűjtési (?:nap|körzet)|A vegyes hulladék gyűjtési"
    r"|Kérjük, a hulladékokat",
    re.IGNORECASE,
)
WEEKDAYS = ("Hétfő", "Kedd", "Szerda", "Csütörtök", "Péntek")
# "- vegyes hulladék KEDD", "- kommunális hulladék Szerda"
_MIXED_DAY = re.compile(
    rf"(?:vegyes|kommunális) hulladék ({'|'.join(WEEKDAYS)})\b", re.IGNORECASE
)
_KINDS_OF_STREET = frozenset(
    "dulo korut koz lakopark lakotelep liget major park setany sor telep ter tere ut "
    "uta utca utja".split()
)
_SHORT = {
    "u": "utca",
    "uca": "utca",
    "krt": "korut",
    "ltp": "lakotelep",
    "stny": "setany",
}


@dataclass
class Calendar:
    """What a calendar says: the dated rows and the streets of each round.

    A settlement without districts has the one round "".
    """

    rounds: dict[str, set[tuple[datetime.date, str]]] = field(
        default_factory=lambda: defaultdict(set)
    )
    streets: list[tuple[str, str]] = field(default_factory=list)
    # The weekday of the mixed waste: of the whole settlement, of each round, and of
    # each street in a list of the mixed waste.
    mixed: int | None = None
    mixed_rounds: dict[str, int] = field(default_factory=dict)
    mixed_streets: list[tuple[str, int]] = field(default_factory=list)

    # Every weekday it names for the mixed waste.
    mixed_days: set[int] = field(default_factory=set)

    def mixed_weekday(
        self,
        street: str | None,
        district: str | None,
        sector: str | None = None,
        *,
        strict: bool = True,
    ) -> int | None:
        """The mixed waste's weekday at one address, ``None`` where it is not clear.

        A weekday chosen as the ``sector`` goes before the lists. Without ``strict``
        one the calendar does not name is passed over, as in :meth:`rows`.
        """
        if sector:
            try:
                return lookups.resolve(
                    {WEEKDAYS[day]: day for day in sorted(self.mixed_days)},
                    sector,
                    argument="waste_sector",
                    normalize=lookups.normalize_loose,
                )
            except SourceArgumentNotFoundWithSuggestions:
                if strict:
                    raise
        if self.mixed is not None:
            return self.mixed
        if self.mixed_rounds:
            try:
                return self.mixed_rounds.get(self._round(street, district))
            except (
                SourceArgumentNotFoundWithSuggestions,
                SourceArgumentRequiredWithSuggestions,
            ):
                return None
        days = self._mixed_days_of(street) if street else set()
        if len(days) == 1:
            return days.pop()
        if self.mixed_days:
            _LOGGER.warning(
                "Left out the mixed waste: the calendar lists %s under %s. Choose its "
                "weekday as the waste sector",
                street,
                ", ".join(WEEKDAYS[day] for day in sorted(days)) or "no weekday",
            )
        return None

    def _mixed_days_of(self, street: str) -> set[int]:
        """The weekdays the lists of the mixed waste have a street under."""
        if days := _listed(self.mixed_streets, street):
            return days
        # The two lists do not always split a street at the same place.
        wanted = _whole_street(street)
        parts = [e for e in self.mixed_streets if _whole_street(e[0]) == wanted]
        if any("(" not in name for name, _day in parts):
            return {day for _name, day in parts}
        if parts:
            return set()
        # Nor do they always spell it the same. A name is taken for another only
        # where each is in one of the lists alone and fits nothing else there.
        selective = {_whole_street(name) for name, _round in self.streets}
        mixed = {_whole_street(name) for name, _day in self.mixed_streets}
        alike = [name for name in mixed - selective if _spelled_alike(wanted, name)]
        if len(alike) != 1:
            return set()
        others = (selective | {wanted}) - mixed
        if sum(_spelled_alike(name, alike[0]) for name in others) != 1:
            return set()
        return {day for n, day in self.mixed_streets if _whole_street(n) == alike[0]}

    def rows(
        self, street: str | None, district: str | None, *, strict: bool
    ) -> set[tuple[datetime.date, str]]:
        """The rows of one address.

        Without ``strict`` an answer that does not fit gives no rows: an earlier
        year's calendar may name its rounds otherwise.
        """
        if len(self.rounds) == 1:
            return next(iter(self.rounds.values()))
        try:
            return self.rounds[self._round(street, district)]
        except (
            SourceArgumentNotFoundWithSuggestions,
            SourceArgumentRequiredWithSuggestions,
        ):
            if strict:
                raise
            return set()

    def _round(self, street: str | None, district: str | None) -> str:
        if district:
            names = {_plain(name).replace(" ", ""): name for name in self.rounds}
            if found := names.get(_plain(district).replace(" ", "")):
                return found
            raise SourceArgumentNotFoundWithSuggestions(
                "district", district, sorted(self.rounds)
            )
        if not self.streets:
            raise SourceArgumentRequiredWithSuggestions(
                "district",
                "the collection days differ by the part of the settlement",
                sorted(self.rounds),
            )
        names_ = sorted({name for name, _round in self.streets}, key=_plain)
        if not street:
            raise SourceArgumentRequiredWithSuggestions(
                "street", "the collection days differ by street", names_
            )
        rounds = _listed(self.streets, street)
        if not rounds:
            raise SourceArgumentNotFoundWithSuggestions("street", street, names_)
        if len(rounds) > 1:
            raise SourceArgumentRequiredWithSuggestions(
                "district", "the street is in several districts", sorted(rounds)
            )
        return rounds.pop()


def _listed(entries: Iterable[tuple[str, _T]], street: str) -> set[_T]:
    """What the lists give for a street as listed, or else for all its listed parts."""
    entries = list(entries)
    wanted = _street_key(street)
    return {found for name, found in entries if _street_key(name) == wanted} or {
        found for name, found in entries if _whole_street(name) == wanted
    }


class _Block(NamedTuple):
    """The streets of one round, and the height of the page they fill."""

    # "" for a list of the mixed waste.
    name: str
    streets: list[str]
    top: float
    bottom: float
    # The weekday its heading names, where the dates stand beside it.
    weekday: int | None = None
    # The mixed waste's weekday its heading names.
    mixed: int | None = None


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


def _street_key(name: str) -> tuple[str, ...]:
    """A street for comparing: "Ág u." is "Ág utca"."""
    return tuple(_SHORT.get(w, w) for w in re.findall(r"[a-z0-9]+", _plain(name)))


def _whole_street(name: str) -> tuple[str, ...]:
    """The street of a part: "Fő út (1-20. között)" and "Fő út eleje" are of "Fő út"."""
    words = _street_key(name.split("(")[0])
    ends = [i for i, w in enumerate(words) if i and w in _KINDS_OF_STREET]
    return words[: ends[0] + 1] if ends else words


def _spelled_alike(one: Sequence[str], other: Sequence[str]) -> bool:
    """Whether two lists can mean one street by these names.

    "Klisovácz utca" and "Klisovác u.", "Toboz út" and "Toboz u.", "Csokonai Mihály
    utca" and "Csokonai M. u.", "Alsó vár utca" and "Alsóvár u.".
    """
    (first, kind), (second, other_kind) = _name_and_kind(one), _name_and_kind(other)
    whole, base = "".join(one), "".join(first)
    if whole in ("".join(other), "".join(second)) or base == "".join(other):
        return True  # ("Püspök sor" and "Püspöksor u.")
    if kind != other_kind and not {kind, other_kind} <= {"", "utca", "ut", "utja"}:
        return False
    if not first or not second:
        return False
    if base == "".join(second):
        return True
    # (The given name left out, or its first letter only.)
    return all(
        a == b or (i and 1 in (len(a), len(b)) and a[0] == b[0]) or _misspelled(a, b)
        for i, (a, b) in enumerate(zip(first, second, strict=False))
    )


def _name_and_kind(words: Sequence[str]) -> tuple[list[str], str]:
    kind = words[-1] if words and words[-1] in _KINDS_OF_STREET else ""
    return [w for w in words[: -1 if kind else None] if w != "dr"], kind


def _misspelled(one: str, other: str) -> bool:
    """One letter off in a word of five or more, two in one of eight or more."""
    longer = max(len(one), len(other))
    allowed = 2 if longer > 7 else 1 if longer > 4 else 0
    if allowed and one != other and one[0] == other[0] and sorted(one) == sorted(other):
        return True  # two letters changed places
    row = list(range(len(other) + 1))
    for i, a in enumerate(one, 1):
        before, row[0] = row[0], i
        for j, b in enumerate(other, 1):
            before, row[j] = (
                row[j],
                min(row[j] + 1, row[j - 1] + 1, before + (a != b)),
            )
    return 0 < row[-1] <= allowed


# --- streets -------------------------------------------------------------------


def _streets_of(text: str) -> list[str]:
    """The entries of a list separated by dashes or commas, brackets kept whole."""
    text = re.sub(r"(Bajcsy)\s*-\s*", r"\1-", " ".join(text.split()))
    dashes = len(re.findall(r"\s[-–]|[-–]\s", text))
    pattern = r"\s[-–]+\s*|[-–]+\s+" if dashes > text.count(",") else r","
    found: list[str] = []
    start = depth = 0
    for match in re.finditer(rf"[()]|{pattern}", text):
        if match[0] in "()":
            depth = max(0, depth + (1 if match[0] == "(" else -1))
        elif not depth:
            found.append(text[start : match.start()])
            start = match.end()
    found.append(text[start:])
    names: list[str] = []
    for name in (part.strip(" -–,") for part in found):
        if names and _plain(name).strip(".") in _KINDS_OF_STREET:
            names[-1] += f" {name}"  # "Acél, utca, Ág utca"
        elif name:
            names.append(name)
    return names


def _list_blocks(words: Sequence[PdfTextFragment]) -> list[_Block]:
    """The street lists of a page, each below its heading."""
    edges = [
        w.x
        for w in words
        if _plain(w.text) in ("vegyes", "hulladek")
        and any(
            _plain(o.text) == "(utca)" and abs(o.y - w.y) < 5 and o.x < w.x
            for o in words
        )
    ]
    # "a hulladéknaptárban szereplő PÉNTEKI napok" to the right of the lists.
    notes = [
        w.x + 6
        for line in _lines(words)
        for w, following in itertools.pairwise(line)
        if w.text == "a" and following.text == "hulladéknaptárban" and w.x > 400
    ]
    # Beside a table the lists end before its "Hulladék típusa" column.
    typed = [w.x for w in words if w.text in _LABELS and w.x > 200]
    edge = min([*edges, *notes, *typed], default=float("inf")) - 8
    lines = _lines(words)
    heads: list[tuple[int, str]] = []
    left = [[w for w in line if w.x < edge] for line in lines]
    end = len(lines)
    for index, line in enumerate(left):
        text = _text(line)
        if _FOOT.search(text):
            end = index
            break
        if text.isdigit() or not _LIST_HEAD.search(text) or "(utca)" in text:
            continue
        heads.append((index, _round_of(text) or ""))
    blocks = []
    for number, (index, name) in enumerate(heads):
        until = heads[number + 1][0] if number + 1 < len(heads) else end
        # (Nagytarcsa's heading of its III. körzet runs over two lines.)
        listed = " ".join(_text(line) for line in left[index + 1 : until])
        mixed = _mixed_of(_text(left[index]), lines[index:until])
        if not name and mixed is None:
            continue
        blocks.append(
            _Block(
                name,
                _streets_of(re.sub(r"^vegyes [A-ZÁÉÍÓÖŐÚÜŰ]+ ", "", listed)),
                lines[index][0].y + 1,
                lines[until][0].y + 1 if until < len(lines) else 0,
                mixed=mixed,
            )
        )
    return blocks


def _round_of(text: str) -> str | None:
    """The round a list's heading names, ``None`` for a list of the mixed waste."""
    number = re.search(r"\b(IV|I{1,3})\. ?körzet", text)
    selective = re.search(r"\(szelektív (\d)", text, re.IGNORECASE)
    if selective:
        return f"szelektív {selective[1]}."
    if re.search(r"szelektív", text, re.IGNORECASE):
        if number is None:
            raise ValueError(f"unknown heading of a street list: {text}")
        return f"szelektív {number[1]}."
    if re.search(r"kommunális|^vegyes", text, re.IGNORECASE):
        return None
    if number is None:
        raise ValueError(f"unknown heading of a street list: {text}")
    return f"{number[1]}. körzet"


def _mixed_of(head: str, lines: Sequence[Sequence[PdfTextFragment]]) -> int | None:
    """The mixed waste's weekday in a list's heading, or else beside the list.

    Nagytarcsa has it only there: "minden hét", and "KEDD" below it.
    """
    if match := _MIXED_DAY.search(head):
        return WEEKDAYS.index(match[1].capitalize())
    every = [w.x for line in lines for w in line if w.text == "minden"]
    days = {
        index
        for line in lines
        for word in line
        for index, day in enumerate(WEEKDAYS)
        if word.text == day.upper() and any(abs(word.x - x) < 60 for x in every)
    }
    return days.pop() if len(days) == 1 else None


def _cell_blocks(words: Sequence[PdfTextFragment], edge: float) -> list[_Block]:
    """The cells "Szentendre (Hétfő) H1; H3 Acél utca, ...", from the top down."""
    lines = _lines([w for w in words if w.x < edge])
    heads = [
        (i, match)
        for i, line in enumerate(lines)
        if (match := _CELL_HEAD.match(_text(line)))
    ]
    end = next((i for i, li in enumerate(lines) if _FOOT.search(_text(li))), len(lines))
    blocks = []
    for number, (index, match) in enumerate(heads):
        until = heads[number + 1][0] if number + 1 < len(heads) else end
        text = " ".join(_text(line) for line in lines[index:until])[match.end() :]
        weekday = WEEKDAYS.index(match[1])
        name = re.sub(r"\s+", "", match[2]).strip(";").replace(";", "+")
        blocks.append(
            _Block(
                name,
                _streets_of(text),
                lines[index][0].y + 4,
                lines[until][0].y + 4 if until < len(lines) else 0,
                weekday,
            )
        )
    return blocks


def _mixed_cells(
    words: Sequence[PdfTextFragment], vectors: Iterable[PdfVector]
) -> list[tuple[str, int]]:
    """The streets of a "KOMMUNÁLIS GYŰJTÉS NAPJA | UTCA" table with their weekday.

    The weekday stands in the middle of its cell; the rules between the cells tell
    which lines of streets are its own.
    """
    rules = sorted(
        {round(v.y0) for v in vectors if v.y1 - v.y0 < 3 < v.x1 - v.x0 - 400}
    )
    found: list[tuple[str, int]] = []
    for bottom, top in itertools.pairwise(rules):
        cell = [w for w in words if bottom < w.y < top]
        first = min((w.x for w in cell), default=0)
        labels = [w for w in cell if w.text in WEEKDAYS and w.x < first + 60]
        if len(labels) != 1:
            continue
        listed = [w for w in cell if w is not labels[0]]
        day = WEEKDAYS.index(labels[0].text)
        text = " ".join(_text(line) for line in _lines(listed))
        found += [(name, day) for name in _streets_of(text)]
    return found


def _mixed_days(words: Sequence[PdfTextFragment]) -> set[int]:
    """The weekdays below the table: "Vegyes hulladékgyűjtési nap: HÉTFŐ, KEDD"."""
    lines = _lines(words)
    for index, line in enumerate(lines):
        if re.search(r"Vegyes hulladék ?gyűjtési nap", _text(line)):
            near = [w for li in lines[index:] for w in li if line[0].y - w.y < 20]
            names = {w.text.strip(",") for w in near}
            return {i for i, day in enumerate(WEEKDAYS) if day.upper() in names}
    return set()


# --- dates ---------------------------------------------------------------------


class _DateRow(NamedTuple):
    kind: str
    y: float
    # Both numbers of "7/8", or one.
    dates: list[tuple[datetime.date | None, ...]]


def _date_rows(
    words: Sequence[PdfTextFragment], columns: dict[int, float], year: int
) -> list[_DateRow]:
    first = min(columns.values())
    width = (max(columns.values()) - first) / (len(columns) - 1)
    top = min((w.y for w in words if w.text == "Január"), default=float("inf"))
    labels = [
        w
        for w in words
        if w.text in _LABELS and first - 2.2 * width < w.x < first and w.y < top
    ]
    rows = []
    cells: dict[int, list[PdfTextFragment]] = {}
    for word in words:
        if word.x > first - 0.45 * width and labels:
            near = min(range(len(labels)), key=lambda i: abs(labels[i].y - word.y))
            if abs(labels[near].y - word.y) <= 9 and re.match(r"[-\d]", word.text):
                cells.setdefault(near, []).append(word)
    for index, label in enumerate(labels):
        dates = []
        for word in sorted(cells.get(index, []), key=lambda w: w.x):
            for token in filter(None, word.text.rstrip(".").split(",")):
                if token == "-":
                    continue
                if not re.fullmatch(r"(?:\d{1,2}|-)(?:/(?:\d{1,2}|-))?", token):
                    raise ValueError(f"unknown date in a table: {word.text}")
                month = _nearest(columns, word.x)
                dates.append(
                    tuple(
                        None if day == "-" else datetime.date(year, month, int(day))
                        for day in token.split("/")
                    )
                )
        rows.append(_DateRow(_LABELS[label.text], label.y, dates))
    return sorted(rows, key=lambda row: -row.y)


def _checked(
    dates: Iterable[datetime.date | None], weekday: int | None
) -> list[datetime.date]:
    """The dates of a row, which are on one weekday but for a moved day or two.

    Where the calendar names the ``weekday`` of the round, a date on another one is a
    misprint and left out: Szentendre's round "(Hétfő) H1; H3" of 2027 has 2 and 16
    February, both a Tuesday.
    """
    found = sorted({date for date in dates if date})
    if not found:
        return []
    usual, count = Counter(d.weekday() for d in found).most_common(1)[0]
    if count < len(found) - 2 or weekday not in (None, usual):
        raise ValueError("a row's dates fall on several weekdays")
    wrong = [date for date in found if date.weekday() != weekday]
    if weekday is None or not wrong:
        return found
    _LOGGER.warning(
        "Left out %s: not on the weekday the calendar names for the round",
        ", ".join(str(date) for date in wrong),
    )
    return [date for date in found if date not in wrong]


# --- the calendar --------------------------------------------------------------


def read_old_lists(layout: PdfWordLayout) -> Calendar:
    """Only the streets of the mixed waste in an earlier year's calendar."""
    calendar = Calendar()
    for page in range(max(w.page for w in layout.words) + 1):
        words = [w for w in layout.words if w.page == page]
        if not page:
            calendar.mixed_days = _mixed_days(words)
            continue
        calendar.mixed_streets += [
            (street, block.mixed)
            for block in _list_blocks(words)
            if not block.name and block.mixed is not None
            for street in block.streets
        ]
    _check_mixed(calendar, calendar.mixed_days)
    return calendar


def read_calendar(layout: PdfWordLayout, year: int) -> Calendar:
    """The dates and streets of a settlement's calendar."""
    calendar = Calendar()
    blocks: list[_Block] = []
    front: list[_DateRow] = []
    columns: dict[int, float] = {}
    beside: list[tuple[_Block, _DateRow]] = []
    for page in range(max(w.page for w in layout.words) + 1):
        words = [w for w in layout.words if w.page == page]
        if {"KOMMUNÁLIS", "UTCA"} <= {w.text for w in words}:
            rules = [v for v in layout.vectors if v.page == page]
            calendar.mixed_streets += _mixed_cells(words, rules)
            continue
        found = _month_columns(words)
        columns = found if len(found) == 12 else columns
        rows = _date_rows(words, columns, year) if columns else []
        edge = min((w.x for w in words if w.text in _LABELS), default=float("inf")) - 4
        cells = _cell_blocks(words, edge) if rows else []
        here = cells or ([] if rows and not page else _list_blocks(words))
        calendar.mixed_streets += [
            (street, block.mixed)
            for block in here
            if not block.name and block.mixed is not None
            for street in block.streets
        ]
        here = [block for block in here if block.name]
        blocks += here
        if here and rows:
            for row in rows:
                owner = [b for b in here if b.top > row.y > b.bottom]
                if len(owner) != 1:
                    raise ValueError("a row of dates beside no street list")
                beside.append((owner[0], row))
        elif rows:
            front = rows
    if beside:
        for block, row in beside:
            dates = (d for (d,) in row.dates)
            _add(calendar, block.name, row.kind, dates, block.weekday)
    elif blocks:
        _add_front(calendar, front, list(dict.fromkeys(b.name for b in blocks)))
    elif columns and front:
        _add_parts(calendar, layout, front, min(columns.values()))
    if not any(calendar.rounds.values()):
        raise ValueError("no dates in the calendar")
    calendar.streets = [(street, b.name) for b in blocks for street in b.streets]
    calendar.mixed_rounds = {b.name: b.mixed for b in blocks if b.mixed is not None}
    calendar.mixed_days = _mixed_days([w for w in layout.words if not w.page])
    _check_mixed(calendar, calendar.mixed_days)
    return calendar


def _check_mixed(calendar: Calendar, days: set[int]) -> None:
    """Take the settlement's only weekday; leave out lists that name other ones."""
    listed = {day for _street, day in calendar.mixed_streets}
    listed |= set(calendar.mixed_rounds.values())
    if not listed and len(days) == 1:
        calendar.mixed = min(days)
    elif listed and (
        listed != days
        or (
            calendar.mixed_rounds
            and calendar.mixed_rounds.keys() != calendar.rounds.keys()
        )
    ):
        _LOGGER.warning("Left out the mixed waste: its days and lists do not add up")
        calendar.mixed_rounds = {}
        calendar.mixed_streets = []


def _add(
    calendar: Calendar,
    name: str,
    kind: str,
    dates: Iterable[datetime.date | None],
    weekday: int | None = None,
) -> None:
    calendar.rounds[name].update((date, kind) for date in _checked(dates, weekday))


def _add_front(
    calendar: Calendar, rows: Sequence[_DateRow], names: Sequence[str]
) -> None:
    """The first page's rows, given to the rounds in their order."""
    for kind in (SELECTIVE, GREEN):
        group = [row.dates for row in rows if row.kind == kind]
        if any(len(date) == 2 for dates in group for date in dates):
            # "7/8": both rounds' days, repeated in each mixed waste district's row.
            if len(names) != 2 or any(dates != group[0] for dates in group):
                raise ValueError("unknown pairs of dates")
            for index, name in enumerate(names):
                _add(calendar, name, kind, (pair[index] for pair in group[0]))
        elif len(group) != len(names):
            raise ValueError("the districts and their rows do not add up")
        else:
            for name, dates in zip(names, group, strict=True):
                _add(calendar, name, kind, (d for (d,) in dates))


def _add_parts(
    calendar: Calendar, layout: PdfWordLayout, rows: Sequence[_DateRow], first: float
) -> None:
    """One table, or the parts of a town told in words beside their rows."""
    selective = [row for row in rows if row.kind == SELECTIVE]
    green = [row for row in rows if row.kind == GREEN]
    if len(selective) != len(green):
        raise ValueError("the parts of the settlement and their rows do not add up")
    names = [""]
    if len(selective) > 1:
        # "szelektív 1. Gyulai Pál utca és attól Szentendre felé eső rész"
        middles = [(s.y + g.y) / 2 for s, g in zip(selective, green, strict=True)]
        beside: list[list[PdfTextFragment]] = [[] for _ in middles]
        for word in layout.words:
            if (
                word.page == 0
                and word.x < first
                and min(middles) - 22 < word.y < max(middles) + 25
                and not any(
                    abs(row.y - word.y) < 0.5 for row in rows if word.text in _LABELS
                )
            ):
                near = min(range(len(middles)), key=lambda i: abs(middles[i] - word.y))
                beside[near].append(word)
        texts = [" ".join(_text(line) for line in _lines(part)) for part in beside]
        found = [re.search(r"szelektív \d\. (.+)", text) for text in texts]
        names = [
            re.sub(r"\s*\b(?:Vegyes:|[A-ZÁÉÍÓÖŐÚÜŰ]{4,})\s*", " ", match[1]).strip()
            for match in found
            if match
        ]
        if len(set(names)) != len(selective):
            raise ValueError("the parts of the settlement could not be read")
    for name, one, other in zip(names, selective, green, strict=True):
        for row in (one, other):
            _add(calendar, name, row.kind, (d for (d,) in row.dates))


def _every(weekday: int, year: int) -> Iterable[datetime.date]:
    """Every such weekday of a year."""
    first = datetime.date(year, 1, 1)
    return recurrence.recurring_within(
        recurrence.next_weekday(weekday, on_or_after=first),
        datetime.timedelta(weeks=1),
        not_before=first,
        until=datetime.date(year, 12, 31),
    )


class CalendarParser(Parser["list[IcsEvent]"]):
    """The dated entries of a settlement's calendars at the configured address.

    An earlier year's calendar that cannot be read is left out with a warning.
    """

    _layout = parsers.PdfWordLayoutParser(min_words=50, include_form_text=True)

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        params = source.params if source is not None else {}
        responses = response if isinstance(response, (list, tuple)) else [response]
        by_year = {year_of(str(item.url)): item for item in responses}
        old = self._old_lists(by_year.pop(_OLD_LISTS, None))
        events: set[tuple[datetime.date, str]] = set()
        for year, item in by_year.items():
            latest = year == max(by_year)
            try:
                calendar = read_calendar(self._layout(item)[0], year)
            except ValueError as error:
                if latest:
                    raise
                _LOGGER.warning("Left out the calendar of %s: %s", year, error)
                continue
            address = (params.get("street"), params.get("district"))
            events |= calendar.rows(*address, strict=latest)
            if (
                old
                and not calendar.mixed_streets
                and calendar.mixed_days == old.mixed_days
            ):
                calendar.mixed_streets = old.mixed_streets
            weekday = calendar.mixed_weekday(
                *address, params.get("waste_sector"), strict=latest
            )
            if weekday is not None:
                events |= {(date, MIXED) for date in _every(weekday, year)}
        return [IcsEvent(date, kind) for date, kind in sorted(events)]

    def _old_lists(self, response: Any) -> Calendar | None:
        if response is None:
            return None
        from pdfminer.pdfparser import PDFSyntaxError

        try:
            return read_old_lists(self._layout(response)[0])
        except (ValueError, PDFSyntaxError, ResponseShapeError) as error:
            _LOGGER.warning("Left out the street lists of %s: %s", _OLD_LISTS, error)
            return None


# --- the settlement's page -----------------------------------------------------


def year_of(url: str) -> int:
    """The only year in a calendar's file name."""
    years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", _file_name(url)[4:]))
    if len(years) != 1:
        raise ValueError(f"no single year in {url}")
    return int(years.pop())


def has_only_old_lists(url: str) -> bool:
    """Whether a calendar is read for its lists only; the dates do without it."""
    return year_of(url) == _OLD_LISTS


def _file_name(url: str) -> str:
    return unquote(url).rsplit("/", 1)[-1]


# Budakalász' calendars name the mixed waste's streets for the last time in the second
# half of 2025. The weekdays and the other lists are the same since.
_OLD_LISTS = 2025
_WITH_OLD_LISTS = frozenset({"budakalasz"})

# Settlement -> its page on https://mohubudapest.hu. The settlements the site
# lists besides these have sources of their own.
SETTLEMENTS = {
    name: lookups.normalize_loose(name)
    for name in (
        "Budakalász",
        "Csömör",
        "Dömös",
        "Dunabogdány",
        "Fót",
        "Isaszeg",
        "Kerepes",
        "Kisoroszi",
        "Kistarcsa",
        "Leányfalu",
        "Mogyoród",
        "Nagytarcsa",
        "Pécel",
        "Pilisszentlászló",
        "Pócsmegyer",
        "Pomáz",
        "Pusztazámor",
        "Szentendre",
        "Szigetmonostor",
        "Tahitótfalu",
        "Visegrád",
    )
}


def settlement_page(*_keys: Any, municipality: str, **_params: Any) -> str:
    """The page of the configured settlement."""
    slug = lookups.resolve(
        SETTLEMENTS,
        municipality,
        argument="municipality",
        normalize=lookups.normalize_loose,
    )
    return f"https://mohubudapest.hu/{slug}"


def calendar_links(
    response: Any, *_keys: Any, municipality: str, **_params: Any
) -> list[str]:
    """The calendars of this year and the next on a settlement's page.

    "2027_Dömös_Hulladéknaptár2027.pdf": the file names start with the postal
    code. A link to another settlement's calendar (Pécel's page has one) and the
    half-year ones of 2025 are left out, but for the one with Budakalász' lists.
    """
    today = datetime.date.today()
    town = lookups.normalize_loose(municipality)
    found: dict[int, str] = {}
    for anchor in parsers.HtmlParser('a[href$=".pdf"]')(response):
        url = urljoin("https://mohubudapest.hu/", str(anchor["href"]))
        name = lookups.normalize_loose(_file_name(url))
        if town not in name or "hulladeknaptar" not in name:
            continue
        try:
            year = year_of(url)
        except ValueError:
            continue
        if year >= today.year or (
            town in _WITH_OLD_LISTS
            and year == _OLD_LISTS
            and _file_name(url).endswith("_II.pdf")
        ):
            found.setdefault(year, url)
    if not found.keys() - {_OLD_LISTS}:
        raise ValueError(f"no current calendar on {response.url}")
    return [found[year] for year in sorted(found)]
