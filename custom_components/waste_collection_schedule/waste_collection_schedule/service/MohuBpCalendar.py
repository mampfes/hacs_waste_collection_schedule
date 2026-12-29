"""The district calendars of the towns MOHU BUDAPEST Zrt. serves around Budapest.

The smaller settlements have the MOHU template's plain table, which
:mod:`~waste_collection_schedule.service.HuCalendarGrid` reads. The larger ones are
split into districts, with the streets of each printed in the same PDF:

* the dates of every district on the first page and the streets on the next ones,
  one district for all waste types (Csömör, Kistarcsa, Mogyoród, Nagytarcsa) or one
  for the mixed waste and another for the rest (Fót, Pécel). Fót prints both days
  of its two selective districts in one cell ("7/8, 21/22");
* the dates beside the streets they belong to (Budakalász, Pomáz, Szentendre);
  For the mixed waste Budakalász prints the streets as a picture, so its weekday
  has to be given;
* two parts of the town told in words, without a street list (Leányfalu).

The result is a :class:`~waste_collection_schedule.service.StkhCalendar.Calendar`:
dated rows with their round, and the rounds of each street. How an address is
matched to them is described there. Every row of dates has to fall on one weekday,
and the number of districts, lists and weekdays has to agree; otherwise the
calendar is refused.
"""

from __future__ import annotations

import datetime
import itertools
import re
from collections import Counter
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import unquote, urljoin

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.parsers import PdfTextFragment, PdfWordLayout
from waste_collection_schedule.service.HuCalendarGrid import (
    GREEN,
    MIXED,
    SELECTIVE,
    GridCalendarParser,
)
from waste_collection_schedule.service.StkhCalendar import (
    _KINDS_OF_STREET,
    _WEEKDAYS,
    Calendar,
    SettlementCalendarParser,
    _lines,
    _month_columns,
    _nearest,
    _plain,
    _text,
    _weekday,
    _weekly,
)
from waste_collection_schedule.transformers import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_Line = list[PdfTextFragment]
_LABELS = {"szelektív": SELECTIVE, "zöldhulladék": GREEN}
_DAY_NAME = re.compile(r"\b(hétfő|kedd|szerda|csütörtök|péntek)", re.IGNORECASE)
# "KISTARCSA II. körzet - vegyes hulladék KEDD", "PÉCEL - szelektív hulladék PÉNTEK
# (Szelektív 2.)", "SZELEKTÍV HULLADÉK - PÉNTEK - Budakalász II. körzet",
# "VEGYES HULLADÉK - KEDD - Budakalász VEGYES KEDDI körzet".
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


class _Block(NamedTuple):
    """The streets of one round, and the height of the page they fill."""

    kinds: tuple[str, ...]
    name: str
    streets: list[str]
    page: int
    top: float
    bottom: float


def is_split(layout: PdfWordLayout) -> bool:
    """Whether the calendar has more than one row of selective waste."""
    return len([w for w in layout.words if w.text == "szelektív"]) > 1 and any(
        re.match(r"(I{2,3}|2)\.$|[A-Z]{1,2}\d;?$", w.text) for w in layout.words
    )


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
    names = [name.strip(" -–,") for name in found]
    # (A street's kind alone is the rest of a name the dash was part of.)
    return [n for n in names if n and _plain(n).strip(".") not in _KINDS_OF_STREET]


def _list_blocks(words: Sequence[PdfTextFragment]) -> list[_Block]:
    """The street lists of a page, each below its heading."""
    page = words[0].page if words else 0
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
        if following.text == "hulladéknaptárban" and w.x > 400
    ]
    # Beside a table the lists end before its "Hulladék típusa" column.
    typed = [w.x for w in words if w.text in _LABELS and w.x > 200]
    edge = min([*edges, *notes, *typed], default=float("inf")) - 8
    lines = _lines(words)
    heads: list[tuple[int, tuple[str, ...], str]] = []
    left = [[w for w in line if w.x < edge] for line in lines]
    end = len(lines)
    for index, line in enumerate(left):
        text = _text(line)
        if _FOOT.search(text):
            end = index
            break
        if text.isdigit() or not _LIST_HEAD.search(text) or "(utca)" in text:
            continue
        heads.append((index, *_head(text)))
    blocks = []
    for number, (index, kinds, name) in enumerate(heads):
        until = heads[number + 1][0] if number + 1 < len(heads) else end
        blocks.append(
            _Block(
                kinds,
                name,
                _streets_of(" ".join(_text(line) for line in left[index + 1 : until])),
                page,
                lines[index][0].y + 1,
                lines[until][0].y + 1 if until < len(lines) else 0,
            )
        )
    return blocks


def _head(text: str) -> tuple[tuple[str, ...], str]:
    """The waste types and the name of a list from its heading."""
    day = _DAY_NAME.search(text)
    number = re.search(r"\b(IV|I{1,3})\. ?körzet", text)
    selective = re.search(r"\(szelektív (\d)", text, re.IGNORECASE)
    if selective or re.search(r"szelektív", text, re.IGNORECASE):
        order = selective[1] if selective else str(_roman(number[1] if number else ""))
        return (SELECTIVE, GREEN), f"szelektív {order}."
    if day and re.search(r"kommunális|^vegyes", text, re.IGNORECASE):
        return (MIXED,), day[1].lower()
    if number is None:
        raise ValueError(f"unknown heading of a street list: {text}")
    return (MIXED, SELECTIVE, GREEN), f"{number[1]}. körzet"


def _roman(number: str) -> int:
    try:
        return ("I", "II", "III", "IV").index(number) + 1
    except ValueError:
        raise ValueError("a street list without its district") from None


def _day_table(words: Sequence[PdfTextFragment]) -> list[_Block]:
    """ "KOMMUNÁLIS GYŰJTÉS NAPJA | UTCA": the streets of each mixed weekday.

    The weekday stands in the middle of its cell. Every cell's streets are in
    alphabetical order, so a cell ends where the alphabet starts again.
    """
    head = max(w.y for w in words if w.text.upper() == "KOMMUNÁLIS") + 1
    days = [
        w
        for w in words
        if w.y < head and w.text in ("Hétfő", "Kedd", "Szerda", "Csütörtök", "Péntek")
    ]
    if not days:
        raise ValueError("no weekday in a table of mixed waste districts")
    column = max(w.x for w in days) + 35
    cells: list[list[str]] = []
    heights: list[list[float]] = []
    before = ""
    for line in _lines([w for w in words if w.y < head]):
        text = _text(line)
        if _FOOT.search(text):
            break
        streets = _text(w for w in line if w.x > column)
        if not streets or streets.upper() == "UTCA":
            continue
        first = _plain(streets.lstrip(" -–"))[:1]
        if not cells or (before >= "n" and first <= "c"):
            cells.append([])
            heights.append([])
        cells[-1].append(streets)
        heights[-1].append(line[-1].y)
        entries = _streets_of(streets)
        before = _plain(entries[-1])[:1] if entries else before
    days.sort(key=lambda w: -w.y)
    middles = [(max(ys) + min(ys)) / 2 for ys in heights]
    if len(cells) != len(days) or any(
        abs(middle - day.y) > 12 for middle, day in zip(middles, days, strict=True)
    ):
        raise ValueError("the mixed waste districts of the table do not add up")
    return [
        _Block((MIXED,), _plain_day(day.text), _streets_of(" ".join(cell)), 0, 0, 0)
        for day, cell in zip(days, cells, strict=True)
    ]


def _plain_day(text: str) -> str:
    return _WEEKDAYS[_weekday(text)]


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
        name = re.sub(r"\s+", "", match[2]).strip(";").replace(";", "+")
        blocks.append(
            _Block(
                (SELECTIVE, GREEN),
                name,
                _streets_of(text),
                words[0].page,
                lines[index][0].y + 4,
                lines[until][0].y + 4 if until < len(lines) else 0,
            )
        )
    return blocks


# --- dates ---------------------------------------------------------------------


class _DateRow(NamedTuple):
    kind: str
    page: int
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
        rows.append(_DateRow(_LABELS[label.text], label.page, label.y, dates))
    return sorted(rows, key=lambda row: -row.y)


def _on_one_weekday(dates: Sequence[datetime.date]) -> list[datetime.date]:
    """The dates, checked: a round is on one weekday.

    A misprinted month is put right where the round's fortnights show the day:
    Szentendre's Monday round of 2027 reads 18 January, 2 and 16 February, 1 March.
    """
    if not dates:
        return []
    usual, count = Counter(d.weekday() for d in dates).most_common(1)[0]
    if count < len(dates) - 2:
        raise ValueError("a row's dates fall on several weekdays")
    right = {d for d in dates if d.weekday() == usual}
    fortnight = 2 * recurrence.WEEKLY
    for date in sorted(set(dates) - right):
        near = date + datetime.timedelta(usual - date.weekday())
        if (
            abs(near - date).days > 1
            or not {near - fortnight, near + fortnight} & right
        ):
            raise ValueError(f"{date} is not on the weekday of its row")
        right.add(near)
    return sorted(right)


# --- the calendar --------------------------------------------------------------


def read_split_calendar(layout: PdfWordLayout, year: int) -> Calendar:
    """The rows and streets of a town that is split into districts."""
    calendar = Calendar()
    blocks: list[_Block] = []
    front: list[_DateRow] = []
    front_days: list[int] = []
    columns: dict[int, float] = {}
    beside: list[tuple[_Block, _DateRow]] = []
    for page in range(max(w.page for w in layout.words) + 1):
        words = [w for w in layout.words if w.page == page]
        if any(w.text == "KOMMUNÁLIS" for w in words) and any(
            w.text == "UTCA" for w in words
        ):
            blocks += _day_table(words)
            continue
        columns = _columns(words) or columns
        rows = _date_rows(words, columns, year) if columns else []
        edge = min((w.x for w in words if w.text in _LABELS), default=float("inf")) - 4
        cells = _cell_blocks(words, edge) if rows else []
        here = cells or ([] if rows and not page else _list_blocks(words))
        blocks += here
        if here and rows:
            for row in rows:
                owner = [b for b in here if b.top > row.y > b.bottom]
                if len(owner) != 1:
                    raise ValueError("a row of dates beside no street list")
                beside.append((owner[0], row))
        elif rows:
            front = rows
            front_days = _front_days(words, min(columns.values()))
    if beside:
        for block, row in beside:
            dates = _on_one_weekday([d for (d,) in row.dates if d])
            calendar.rows += [(d, row.kind, block.name) for d in dates]
        _add_mixed(calendar, blocks, year)
        if not any(MIXED in block.kinds for block in blocks):
            # Budakalász prints these streets as a picture, the weekdays as text.
            for day in _mixed_days(layout):
                calendar.rows += [
                    (d, MIXED, _WEEKDAYS[day]) for d in _weekly(year, day, 1)
                ]
    elif blocks:
        _add_front(calendar, front, front_days, blocks, year)
    else:
        _add_parts(calendar, layout, front, min(columns.values()), year)
    for block in blocks:
        for kind in block.kinds:
            by_name = calendar.streets.setdefault(kind, {})
            for street in block.streets:
                by_name.setdefault(street, set()).add(block.name)
    return calendar


def _columns(words: Sequence[PdfTextFragment]) -> dict[int, float]:
    columns = _month_columns(words)
    return columns if len(columns) == 12 else {}


def _front_days(words: Sequence[PdfTextFragment], first: float) -> list[int]:
    """The weekdays printed above the districts' names, from the top down."""
    end = max((w.y for w in words if w.text.startswith("nap:")), default=0) + 5
    return [
        _weekday(w.text)
        for w in sorted(words, key=lambda w: -w.y)
        if w.y > end
        and w.x < first
        and w.text.isupper()
        and _DAY_NAME.fullmatch(w.text)
    ]


def _mixed_days(layout: PdfWordLayout) -> list[int]:
    """The weekdays of "Vegyes hulladékgyűjtési nap: HÉTFŐ, KEDD, SZERDA"."""
    for line in _lines(layout.words):
        match = re.search(r"Vegyes hulladék\s?gyűjtési nap: ([^a-z]+)", _text(line))
        if match and (days := _DAY_NAME.findall(match[1])):
            return [_weekday(day) for day in days]
    raise ValueError("no weekday of the mixed waste")


def _add_mixed(calendar: Calendar, blocks: Sequence[_Block], year: int) -> None:
    for block in blocks:
        if block.kinds == (MIXED,):
            calendar.rows += [
                (d, MIXED, block.name) for d in _weekly(year, _weekday(block.name), 1)
            ]


def _add_front(
    calendar: Calendar,
    rows: Sequence[_DateRow],
    days: Sequence[int],
    blocks: Sequence[_Block],
    year: int,
) -> None:
    """The first page's rows, given to the districts in their order."""
    names = [
        list(dict.fromkeys(b.name for b in blocks if kind in b.kinds))
        for kind in (MIXED, SELECTIVE)
    ]
    by_kind = {
        kind: [row for row in rows if row.kind == kind] for kind in (SELECTIVE, GREEN)
    }
    if any(len(date) == 2 for row in rows for date in row.dates):
        # "7/8": both districts' days, the same in each mixed district's row.
        for kind, group in by_kind.items():
            if len(names[1]) != 2 or any(r.dates != group[0].dates for r in group):
                raise ValueError("unknown pairs of dates")
            for index, name in enumerate(names[1]):
                dates = [pair[index] for pair in group[0].dates]
                calendar.rows += [
                    (d, kind, name) for d in _on_one_weekday([d for d in dates if d])
                ]
    else:
        for kind, group in by_kind.items():
            if len(group) != len(names[1]):
                raise ValueError("the districts and their rows do not add up")
            for name, row in zip(names[1], group, strict=True):
                days_of = _on_one_weekday([d for (d,) in row.dates if d])
                calendar.rows += [(d, kind, name) for d in days_of]
    if names[0] == names[1]:
        if len(days) != len(names[0]):
            raise ValueError("the districts and their weekdays do not add up")
        for name, day in zip(names[0], days, strict=True):
            calendar.rows += [(d, MIXED, name) for d in _weekly(year, day, 1)]
    else:
        _add_mixed(calendar, blocks, year)


def _add_parts(
    calendar: Calendar,
    layout: PdfWordLayout,
    rows: Sequence[_DateRow],
    first: float,
    year: int,
) -> None:
    """Two parts of a town told in words beside their rows (Leányfalu)."""
    selective = [row for row in rows if row.kind == SELECTIVE]
    green = [row for row in rows if row.kind == GREEN]
    if len(selective) != len(green) or not selective:
        raise ValueError("the parts of the town and their rows do not add up")
    middles = [(s.y + g.y) / 2 for s, g in zip(selective, green, strict=True)]
    names: list[list[PdfTextFragment]] = [[] for _ in middles]
    days: set[int] = set()
    top = max(middles) + 25
    bottom = min(middles) - 22
    for word in layout.words:
        if word.page or word.x >= first or not bottom < word.y < top:
            continue
        if word.text in _LABELS and any(
            abs(row.y - word.y) < 0.5 for row in rows if _LABELS[word.text] == row.kind
        ):
            continue
        near = min(range(len(middles)), key=lambda i: abs(middles[i] - word.y))
        if _DAY_NAME.fullmatch(word.text) and word.text.isupper():
            days.add(_weekday(word.text))
        elif word.text != "Vegyes:":
            names[near].append(word)
    if len(days) != 1 or not all(names):
        raise ValueError("the parts of the town could not be read")
    calendar.rows += [(d, MIXED, "") for d in _weekly(year, days.pop(), 1)]
    for group in (selective, green):
        dated = [_on_one_weekday([d for (d,) in row.dates if d]) for row in group]
        common = all(dates == dated[0] for dates in dated)
        for words, dates in zip(names, dated, strict=True):
            text = " ".join(_text(line) for line in _lines(words))
            name = "" if common else re.sub(r"^.*?szelektív \d\. ", "", text)
            calendar.rows += [(d, group[0].kind, name) for d in dates]
    calendar.rows = list(dict.fromkeys(calendar.rows))


class CalendarParser(SettlementCalendarParser):
    """The dated entries of a settlement's calendars, split into districts or not."""

    _layout = parsers.PdfWordLayoutParser(min_words=50, include_form_text=True)

    def __init__(self) -> None:
        super().__init__()
        self._table = GridCalendarParser(district=None, form_text=True)

    def _calendar(self, response: Any) -> tuple[int, Calendar | ValueError]:
        """The year of a file and what it says; no rows for a plain table."""
        if response not in self._read:
            layout = self._layout(response)[0]
            year = year_of(str(response.url))
            read: Calendar | ValueError = Calendar()
            if is_split(layout):
                try:
                    read = read_split_calendar(layout, year)
                except ValueError as error:
                    read = error
            self._read[response] = (year, read)
        return self._read[response]

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        tables: list[Any] = []
        split: list[Any] = []
        for item in responses:
            read = self._calendar(item)[1]
            plain = isinstance(read, Calendar) and not read.rows
            (tables if plain else split).append(item)
        events: list[IcsEvent] = []
        if split:
            events += super().__call__(split, source)
        if tables:
            events += self._table(tables, source)
        return events


# --- the settlement's page -----------------------------------------------------


def year_of(url: str) -> int:
    """The only year in a calendar's file name."""
    years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", _file_name(url)[4:]))
    if len(years) != 1:
        raise ValueError(f"no single year in {url}")
    return int(years.pop())


def _file_name(url: str) -> str:
    return unquote(url).rsplit("/", 1)[-1]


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
    half-year ones of 2025 are left out.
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
        if year >= today.year:
            found.setdefault(year, url)
    if not found:
        raise ValueError(f"no current calendar on {response.url}")
    return [found[year] for year in sorted(found)]
