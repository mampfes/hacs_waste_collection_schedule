"""The bulky waste days of one street, where they differ within a settlement.

:class:`WithStreetBulkyDays` wraps the parser of a Hungarian source. Where the
calendars read give no bulky waste day and the household entered its street (or,
where the lists are headed by it, its district), a ``reader`` collects from the
provider's own documents which streets have which days:

* :func:`part_rows` - Viridis-Pannonia: "DÉLI városrész: <days>", chosen by the
  ``district`` the mixed waste is entered with;
* :func:`column_lists` - ÉAK: the "Lomtalanítás" column of the table of districts;
* :func:`lom_districts` - TAPPE: "Lom1 körzet, 2027. 09. 04.: <streets>";
* :func:`mixed_districts` - TAPPE: "K1, K2: <days>" and the "K1 - Hétfő: <streets>"
  lists;
* :func:`canal_sides` - TAPPE (Békés): a day on each side of a canal, and the
  street list of the two sides, a PDF of its own.

:func:`district_of` reads a list headed by numbered districts (Szelektív,
Hatvan), whose days are announced elsewhere.

A day is given only where the street, and the house number where the list splits
the street by it, is listed for certain under one set of days. Anything else
gives nothing, and what ``parser`` returns is never changed. A document that
cannot be read is logged and gives nothing.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, NamedTuple

from waste_collection_schedule import parsers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.HuCalendarGrid import (
    _bare_name,
    _Entry,
    _list_entries,
    _lookup_street,
    _words_of,
)
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

# TAPPE: the list of Békés's two sides, beside the calendar (the only document of
# the sides' streets; the canal between them does not move).
CANAL_LIST_URL = (
    "https://www.dareh.hu/_bazis/wp-content/uploads/_naptar20/korzetek/lom/"
    "Bekes_lomtalanitasi_korzetek.pdf"
)
CANAL_LIST = r"Bekes_lomtalanitasi_korzetek"

BOOK_ONE = "Több nap közül választható, előzetes bejelentkezés szükséges"
BOOK = "Előzetes bejelentkezés szükséges"

Days = frozenset[datetime.date]


class Listed(NamedTuple):
    """What one calendar says: the streets of each set of days."""

    blocks: list[tuple[Days, list[_Entry]]]
    # {district's name: its days}, where the lists are headed by districts.
    districts: Mapping[str, Days] = MappingProxyType({})
    note: str | None = None


# (response, its text, the list responses) -> what it says, None where nothing.
Reader = Callable[[Any, str, Sequence[str]], "Listed | None"]


def _date(year: object, month: object, day: object) -> datetime.date:
    return datetime.date(int(str(year)), int(str(month)), int(str(day)))


def street_entries(text: str) -> list[_Entry] | None:
    """The entries of a comma separated street list, None if any is unreadable."""
    # "(teljes hossza)": the whole street; it also stands where a comma is due.
    text = re.sub(r"\(teljes\s+hossza\)\s*,?", ",", text)
    text = re.sub(r"\(teljes\s+(?=páros|páratlan)", "(", text)
    text = re.sub(r"(\d)/\d+(?=\.?[,)])", r"\1", text)  # "2-60/1.": number 60
    text = re.sub(r"\s+a\s+városhatárig(?=\))", "", text)
    # A word run into "utca" by the PDF's text: "Bélautca".
    text = re.sub(r"(?<=[a-záéíóöőúüű])utca\b", " utca", text)
    return _list_entries(text.split("\n"), frozenset())


def days_of(listed: Listed, street: str, number: int | None) -> Days | None:
    """The days of a street, None where the lists do not tell them for certain."""
    sets = list(dict.fromkeys(days for days, _entries in listed.blocks))
    entries = [
        entry._replace(days=frozenset({sets.index(days)}))
        for days, found in listed.blocks
        for entry in found
    ]
    _listed, _name, entry, _needs = _lookup_street(entries, street, number)
    if entry is None or len(entry.days) != 1:
        return None
    return sets[next(iter(entry.days))]


# "Petőfi S.", "Kiss J u.", "Bajcsy-Zs.": a given name cut to its initial.
_INITIAL = re.compile(r"(?<=[^\W\d]{2}[ -])(Gy|Zs|Sz|Cs|[A-ZÁÉÍÓÖŐÚÜŰ])(?:\.|(?= |$))")


def spelled_out(name: str, street: str) -> str:
    """The listed name with the given name that the entered street spells out."""
    short = _INITIAL.search(name)
    if short is None:
        return name
    head = name[: short.start()]
    entered = re.match(
        rf"{re.escape(head)}({short[1]}(?:\.|\w*))(?!\w)", street.strip(), re.IGNORECASE
    )
    return name if entered is None else f"{head}{entered[1]}{name[short.end() :]}"


def listed_days(blocks: list[tuple[Days, list[_Entry]]], street: str) -> Days | None:
    """The days of a street of lists that abbreviate and drop words."""
    blocks = [
        (days, [e._replace(name=spelled_out(e.name, street)) for e in found])
        for days, found in blocks
    ]
    entries = [entry for _days, found in blocks for entry in found]
    found_days = days_of(Listed(blocks), _bare_name(entries, street), None)

    def surname(name: str) -> list[str]:
        return _words_of(_INITIAL.sub("", name))

    # "Petőfi u." beside "Petőfi S. u." may be one street.
    wanted = surname(street)
    if any(
        days != found_days
        for days, found in blocks
        for e in found
        if surname(e.plain or e.name) == wanted
    ):
        return None
    return found_days


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------

_TITLE_YEAR = re.compile(r"(20\d\d)\.\s*évi\s+hulladéknaptár", re.IGNORECASE)
_DOTTED = r"(20\d\d)\.\s*(\d\d)\.\s*(\d\d)\."


def _year(text: str) -> int | None:
    title = _TITLE_YEAR.search(text)
    return int(title[1]) if title else None


def _blocks(text: str, head: re.Pattern[str]) -> list[tuple[re.Match[str], str]]:
    """Each head and its street list, up to the full stop that ends it."""
    heads = list(head.finditer(text))
    found = []
    for index, match in enumerate(heads):
        until = heads[index + 1].start() if index + 1 < len(heads) else len(text)
        body = text[match.end() : until]
        end = re.search(
            r"\.[ \t]*\n\s*(?=Szolgáltató|A kommunális|A körzetbeosztás|Áthelyezett)",
            body,
        )
        if end:
            body = body[: end.start()]
        elif index + 1 == len(heads):
            return []  # where the last list ends cannot be told
        found.append((match, body.strip().rstrip(".")))
    return found


_LOM_HEAD = re.compile(rf"(Lom\d)\s+körzet,\s*{_DOTTED}:")
_LOM_LINE = re.compile(rf"{_DOTTED}\s*(Lom\d)")


def lom_districts(_item: Any, text: str, _lists: Sequence[str]) -> Listed | None:
    """TAPPE: a day and a street list per "Lom" district."""
    year = _year(text)
    # The front of the calendar names the same days.
    front = {m[4]: _date(m[1], m[2], m[3]) for m in _LOM_LINE.finditer(text)}
    blocks = []
    for head, body in _blocks(text, _LOM_HEAD):
        day = _date(head[2], head[3], head[4])
        entries = street_entries(body)
        if day.year != year or front.get(head[1]) != day or not entries:
            return None
        blocks.append((frozenset({day}), entries))
    return Listed(blocks) if len(blocks) == len(front) and blocks else None


_MIXED_GROUP = re.compile(rf"((?:K\d\s*,\s*)*K\d):\s*((?:{_DOTTED}\s*(?:és\s*)?)+)")
_MIXED_HEAD = re.compile(
    r"^(K\d)\s*[–-]\s*(?:Hétfő|Kedd|Szerda|Csütörtök|Péntek):", re.M
)


def mixed_districts(_item: Any, text: str, _lists: Sequence[str]) -> Listed | None:
    """TAPPE: the days of the mixed waste districts, and their street lists."""
    year = _year(text)
    flat = re.sub(r"\s+", " ", text)
    section = re.search(r"Lomtalanítás:(.*?)Hulladékudvar", flat)
    if not section:
        return None
    districts: dict[str, Days] = {}
    for group in _MIXED_GROUP.finditer(section[1]):
        days = frozenset(_date(*p) for p in re.findall(_DOTTED, group[2]))
        if any(day.year != year for day in days):
            return None
        for name in re.findall(r"K\d", group[1]):
            if name in districts:
                return None
            districts[name] = days
    if not districts:
        return None
    blocks: list[tuple[Days, list[_Entry]]] = []
    found = _blocks(text, _MIXED_HEAD)
    if sorted(head[1] for head, _body in found) == sorted(districts):
        for head, body in found:
            entries = street_entries(body)
            if not entries:
                blocks = []
                break
            blocks.append((districts[head[1]], entries))
    # (Without readable lists the district can still be entered.)
    return Listed(blocks, districts)


_SIDE_DAY = re.compile(
    rf"(20\d\d)\.\s*({'|'.join(MONTHS)})\s+(\d\d?)\.?-[áé]n\s+az\s+"
    r"Élővíz-csatornától\s+(nyugatra|keletre)",
    re.IGNORECASE,
)
_SIDE_HEAD = re.compile(
    r"^\s*I+\.\s*körzet\s*[-–]\s*Élővíz\s+csatornától\s+(nyugatra|keletre).*$", re.M
)
# Lines of the list that are no street: the page's head and foot, and the second
# line of "... - Élővíz / csatornától nyugatra" (the first alone tells a part).
_NO_STREET = re.compile(
    r"^(?:\d*|csatornától .*|DAREH .*|Székhely.*|Központi .*|BÉKÉS|LOMTALANÍTÁSI .*)$"
)


def canal_sides(_item: Any, text: str, lists: Sequence[str]) -> Listed | None:
    """TAPPE: Békés, a day west and a day east of the canal."""
    year = _year(text)
    flat = re.sub(r"\s+", " ", text)
    days = {
        m[4].lower(): _date(m[1], MONTHS[m[2].lower()], m[3])
        for m in _SIDE_DAY.finditer(flat)
    }
    if set(days) != {"nyugatra", "keletre"} or any(
        d.year != year for d in days.values()
    ):
        return None
    for listing in lists:
        heads = list(_SIDE_HEAD.finditer(listing))
        if [h[1] for h in heads] != ["nyugatra", "keletre"]:
            continue
        blocks = []
        for index, head in enumerate(heads):
            until = heads[index + 1].start() if index == 0 else len(listing)
            lines = [x.strip() for x in listing[head.end() : until].split("\n")]
            entries = street_entries(
                ", ".join(x for x in lines if not _NO_STREET.match(x))
            )
            if not entries:
                return None
            blocks.append((frozenset({days[head[1]]}), entries))
        return Listed(blocks, note=BOOK)
    return None


_PART_ROW = re.compile(r"((?:DÉLI|ÉSZAKI) városrész|HÓKAMALOM puszta):(.*)")
_MONTH_DAY = rf"({'|'.join(MONTHS)})\s+(\d\d?)\."
_PART_DAYS = re.compile(
    rf"(20\d\d)\.\s*{_MONTH_DAY}\s+és\s+{_MONTH_DAY}", re.IGNORECASE
)


def part_rows(item: Any, text: str, _lists: Sequence[str]) -> Listed | None:
    """Viridis-Pannonia: two days beside the name of each part of the town."""
    year = _year(text)
    districts: dict[str, Days] = {}
    for layout in parsers.PdfWordLayoutParser()(item):
        for line in layout.lines:
            row = _PART_ROW.fullmatch(line.text.strip())
            if not row:
                continue
            # The days stand on the name's line, or beside it on the same height.
            beside = sorted(
                (
                    w
                    for w in layout.lines
                    if w.page == line.page and abs(w.y - line.y) < 3 and w.x > line.x
                ),
                key=lambda w: w.x,
            )
            said = " ".join([row[2], *(w.text for w in beside)]).strip()
            found = _PART_DAYS.match(said)
            if not found or int(found[1]) != year:
                return None
            name = row[1].upper()
            days = frozenset(
                _date(year, MONTHS[found[i].lower()], found[i + 1]) for i in (2, 4)
            )
            districts[name] = days
            if name == "HÓKAMALOM PUSZTA":  # "Hókamalom" in the mixed rows
                districts["HÓKAMALOM"] = days
    return Listed([], districts) if districts else None


_COLUMN_DATE = re.compile(r"(?<!\d)(\d\d)\.\s?(\d\d)\.")


def column_lists(item: Any, text: str, _lists: Sequence[str]) -> Listed | None:
    """ÉAK: the "Lomtalanítás" cell beside each district's streets.

    Every street line of the table must be inside a district's cell that stands
    beside one cell of days, or nothing is read: a district left out could list
    the street again.
    """
    year = _year(text)
    if year is None or "Körzet / utca" not in text:
        return None
    blocks: list[tuple[Days, list[_Entry]]] = []
    for layout in parsers.PdfWordLayoutParser(include_strokes=True)(item):
        for page in sorted({line.page for line in layout.lines}):
            lines = [w for w in layout.lines if w.page == page and w.text.strip()]
            head = [w for w in lines if w.text.strip() == "Körzet / utca"]
            if not head:
                continue
            bulky = [w for w in lines if w.text.strip() == "Lomtalanítás"]
            bulky = [w for w in bulky if abs(w.y - head[0].y) < 5]
            mixed = [
                w
                for w in lines
                if w.text.strip() in ("Vegyes", "Vegyes hulladék")
                and abs(w.y - head[0].y) < 12
            ]
            if not bulky or not mixed:
                return None
            boxes = [
                v
                for v in layout.vectors
                if v.page == page and v.y1 - v.y0 > 15 and v.y1 <= head[0].y + 8
            ]

            def over(x: float, most: float, boxes: list[Any] = boxes) -> list[Any]:
                return sorted(
                    {
                        (v.x0, v.y0, v.x1, v.y1): v
                        for v in boxes
                        if v.x0 < x < v.x1 and v.x1 - v.x0 < most
                    }.values(),
                    key=lambda v: -v.y1,
                )

            streets = over(head[0].x, 2 * (mixed[0].x - head[0].x))
            cells = over(bulky[0].x, 150)
            # (The smallest boxes: a frame around several rows is not a row.)
            streets = [
                s
                for s in streets
                if not any(
                    o is not s and o.y0 >= s.y0 - 1 and o.y1 <= s.y1 + 1
                    for o in streets
                )
            ]
            used: set[int] = set()
            for box in streets:
                inside = sorted(
                    (
                        (i, w)
                        for i, w in enumerate(lines)
                        if w.x < box.x1 and box.y0 < w.y < box.y1
                    ),
                    key=lambda found: -found[1].y,
                )
                if not inside:
                    continue
                used.update(i for i, _w in inside)
                beside = [c for c in cells if c.y0 - 2 <= box.y0 and box.y1 <= c.y1 + 2]
                if len(beside) != 1:
                    return None
                cell = beside[0]
                said = " ".join(
                    w.text
                    for w in sorted(lines, key=lambda w: -w.y)
                    if cell.x0 < w.x < cell.x1 and cell.y0 < w.y < cell.y1
                )
                days = frozenset(
                    _date(year, month, day) for month, day in _COLUMN_DATE.findall(said)
                )
                # The first line is the district's name.
                names = [w.text for _i, w in inside[1:]]
                separator = r"\s*–\s*|\s+-\s+"
                entries = _column_entries(names, separator)
                if not entries:
                    return None
                # A cell with other words than dates is not a plain list of days.
                if not days or _COLUMN_DATE.sub("", said).strip():
                    days = frozenset()
                blocks.append((days, entries))
            if any(
                i not in used and w.x < mixed[0].x - 40 and 60 < w.y < head[0].y - 8
                for i, w in enumerate(lines)
            ):
                return None
    if not any(days for days, _entries in blocks):
        return None
    return Listed(blocks, note=BOOK_ONE)


def _column_entries(lines: Sequence[str], separator: str) -> list[_Entry] | None:
    if not lines:
        return None
    # "Kölcsey F. u. 1. - 28": a dash between numbers is a range's.
    text = " ".join(line.strip() for line in lines)
    text = re.sub(r"(?<=\d) \.(?=\s*-)", ".", text)
    text = re.sub(r"(\d)\s*\.\s*-\s*(?=\d)", r"\1.-", text)
    text = re.sub(r"(\d\.?)\s*-\s+(?=\d)|(\d\.?)\s+-\s*(?=\d)", r"\1\2-", text)
    text = re.sub(r"\bBajcsy\s+-\s+(?=Zs)", "Bajcsy-", text)
    # An en dash between numbers is a range's too.
    text = re.sub(r"(?<=\d)(\.?)\s*–\s*(?=\d)", r"\1-", text)
    return _list_entries([", ".join(re.split(separator, text))], frozenset())


_COLUMN_HEAD = re.compile(r"(\d)\.\s*körzet")


def district_of(item: Any, street: str, number: int | None = None) -> int | None:
    """The district a street is listed under, in a PDF of a column per district.

    Each column is headed "1. körzet", "2. körzet", ... and holds a street a
    line. None where the list does not tell the district for certain.
    """
    blocks: dict[int, list[str]] = {}
    for layout in parsers.PdfWordLayoutParser()(item):
        heads = {
            int(head[1]): line
            for line in layout.lines
            if (head := _COLUMN_HEAD.fullmatch(line.text.strip()))
        }
        if sorted(heads) != list(range(1, len(heads) + 1)) or len(heads) < 2:
            return None
        for line in sorted(layout.lines, key=lambda w: -w.y):
            if line.page == heads[1].page and line.y < heads[1].y - 4:
                # (Lines are placed by their middle.)
                district = min(heads, key=lambda d: abs(heads[d].x - line.x))
                blocks.setdefault(district, []).append(line.text.strip())
    entries: list[_Entry] = []
    for district, lines in blocks.items():
        found = street_entries(", ".join(lines))
        if not found:
            return None
        entries.extend(e._replace(days=frozenset({district})) for e in found)
    _listed, _name, entry, _needs = _lookup_street(entries, street, number)
    if entry is None or len(entry.days) != 1:
        return None
    return next(iter(entry.days))


# ---------------------------------------------------------------------------
# The wrapper
# ---------------------------------------------------------------------------


class WithStreetBulkyDays(Parser["list[IcsEvent]"]):
    """``parser``'s events, and the bulky waste days of the household's street.

    ``readers`` are tried in turn on each calendar PDF. ``lists`` matches the
    URL of a street list fetched beside them: ``parser`` does not see it.
    ``district`` is the parameter the readers' districts can be entered in.
    """

    def __init__(
        self,
        parser: Parser[list[IcsEvent]],
        readers: Iterable[Reader],
        *,
        street: str = "street",
        house_number: str = "house_number",
        district: str | None = None,
        lists: str | None = None,
    ) -> None:
        self.parser = parser
        self.readers = tuple(readers)
        self.street = street
        self.house_number = house_number
        self.district = district
        self.lists = re.compile(lists, re.IGNORECASE) if lists else None
        self.text = parsers.PdfTextParser()

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        lists = [
            item
            for item in responses
            if self.lists and self.lists.search(str(getattr(item, "url", "")))
        ]
        others = [item for item in responses if item not in lists]
        events = list(
            self.parser(
                others if isinstance(response, (list, tuple)) else response, source
            )
        )
        params = source.params if source is not None else {}
        street = str(params.get(self.street) or "").strip()
        district = str(params.get(self.district) or "") if self.district else ""
        if not events or not (street or district):
            return events
        digits = re.match(r"\s*(\d+)", str(params.get(self.house_number) or ""))
        number = int(digits[1]) if digits else None
        # Years whose day is the whole settlement's.
        done = {e.date.year for e in events if e.title == BULKY}
        found: set[tuple[datetime.date, str | None]] = set()
        texts: list[str] | None = None
        for item in others:
            if not parsers.is_pdf(item):
                continue
            try:
                text = self.text(item, source)
                if "omtalan" not in text:
                    continue
                if texts is None:
                    texts = [self.text(x, source) for x in lists if parsers.is_pdf(x)]
                listed = None
                for reader in self.readers:
                    listed = reader(item, text, texts)
                    if listed:
                        break
                if not listed:
                    continue
                days = self._days(listed, street, number, district)
            except Exception as error:  # a broken PDF raises any of many
                _LOGGER.warning(
                    "No bulky waste day of the street read in %s: %s", item.url, error
                )
                continue
            found.update((day, listed.note) for day in days if day.year not in done)
        return events + [
            IcsEvent(day, BULKY, None, note) for day, note in sorted(found)
        ]

    @staticmethod
    def _days(listed: Listed, street: str, number: int | None, district: str) -> Days:
        of_street = days_of(listed, street, number) if street else None
        named = [
            listed.districts[part.strip().upper()]
            for part in district.split(";")
            if part.strip().upper() in listed.districts
        ]
        if len(set(named)) > 1:
            return frozenset()
        if named:
            # A street of other days than the district's: neither is certain.
            if of_street is not None and of_street != named[0]:
                return frozenset()
            return named[0]
        return of_street or frozenset()
