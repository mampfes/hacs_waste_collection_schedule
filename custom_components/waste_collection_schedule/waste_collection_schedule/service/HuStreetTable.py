"""Street lists published apart from the calendar, one column per weekday.

NHSZ Tisza links a ruled table beside a town's calendar ("Utcajegyzék a
kommunális hulladék begyűjtéséhez"): the settlement's name, a header row of
weekdays (a day may span several columns) and the street names under them.
Some tables add a house-number column ("Szakasz") beside the names.

:func:`read_day_table` reads such a PDF by its ruled cells. It is all or
nothing: a word it cannot place in a cell, a page without a header or two
headers that disagree give ``None``.

:func:`read_html_table` reads Kisalföldi's web pages, a two column "street |
weekday" table per town, all or nothing as well. :func:`read_row_table` reads
NHSZ Tatabánya's ruled "street | weekday" PDFs, whose rows often name a part of
a street, block of flats or a house range: all of those are marked as parts.
:func:`read_search_table` reads NHSZ Szolnok's street finder, one initial
letter at a time. :func:`read_column_table` reads Ajka's table of columns and
:func:`read_mark_table` Dorog's table of day marks. :func:`read_script_table`
reads the list in A.K.S.D.'s calendar page. :func:`read_sheet_table`
reads REGIO-KOM's spreadsheet of mixed waste routes, one sheet per settlement
(an .xlsx is a zip of XML files, read with the standard library).
:func:`read_weekday_list` reads SZOVA's unruled list of Szombathely.
"""

from __future__ import annotations

import io
import json
import re
import unicodedata
import zipfile
from collections.abc import Sequence
from datetime import date, timedelta
from itertools import pairwise
from typing import Any, NamedTuple
from xml.etree import ElementTree

from waste_collection_schedule import lookups, parsers
from waste_collection_schedule.parsers import PdfTextFragment, PdfWordLayout

# Both the link a source follows and the response the parser takes for a list.
LIST_URL = r"(?:utcajegyz|utcalist)[^/]*\.pdf"

_DAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
_TITLE_WORD = re.compile(r"\butcajegyzék\b|\butcalista\b", re.IGNORECASE)
# Cells that head a column or a block of names and are not streets.
_NAME_HEAD = "utca név"
_NUMBER_HEAD = "szakasz"
_AREA_LABELS = frozenset({"üdülő terület:"})
_SIDE = re.compile(r"\s+(páros|páratlan)\s+old(?:al|\.)?$", re.IGNORECASE)
# "Kossuth Lajos út 1-41/2-61-ig", "Kossuth Lajos u. 43-63 fölött".
_NUMBERS = re.compile(
    r"^(?P<name>.+?(?:\b(?:u\.|krt\.)|\b(?:utca|út|útja|tér|köz|sor)\b))"
    r"\s+(?P<numbers>\d.*)$"
)
# Words that mean a stretch or a surrounding of a street, not the street.
_PART = re.compile(
    r"[():]|\b(?:fölött|felett|alatt|között|mellett|része|vége|eleje|tól|től|ig|"
    r"utáni|felé|irány\w*|tanyák|ingatlanok|old|oldal|páros|páratlan)\b",
    re.IGNORECASE,
)
# "Határ út/ Ságvári E.": two names (a former one) in one cell.
_SLASH = re.compile(r"(?<=[^\W\d]|\.)\s*/\s*(?=[^\W\d])")


class Listing(NamedTuple):
    """A listed street: its weekday (0 = Monday) and what narrows it.

    ``weekday`` is ``None`` where the column has no heading, ``numbers`` is the
    house numbers as printed and ``partial`` marks any other restriction.
    ``days`` holds the weekdays of a street collected more than once a week
    (``weekday`` is then the first).
    """

    name: str
    weekday: int | None
    numbers: str | None = None
    partial: bool = False
    days: frozenset[int] = frozenset()


def _clusters(values: Sequence[float]) -> list[list[float]]:
    found: list[list[float]] = []
    for value in sorted(values):
        if found and value - found[-1][-1] <= 3:
            found[-1].append(value)
        else:
            found.append([value])
    return found


def _text(words: Sequence[PdfTextFragment]) -> str:
    ordered = sorted(words, key=lambda w: (-round(w.y), w.x))
    return " ".join(" ".join(w.text for w in ordered).split())


def _listings(text: str, weekday: int | None, numbers: str) -> list[Listing] | None:
    """The street(s) of one name cell, ``None`` if it does not read as one."""
    side = _SIDE.search(text)
    if side:
        text, numbers = text[: side.start()], numbers or f"{side[1]} oldal"
    split = _NUMBERS.match(text)
    if split:
        # (Numbers in the name and in their own column: not told apart.)
        text, numbers = (
            split["name"],
            (f"{split['numbers']}, ?" if numbers else split["numbers"]),
        )
    found = []
    for name in _SLASH.split(text):
        name = name.strip(" ,;")
        if not name or not (name[0].isupper() or name[0].isdigit()) or len(name) > 60:
            return None
        found.append(Listing(name, weekday, numbers or None, bool(_PART.search(name))))
    return found


def _page(layout: PdfWordLayout, page: int) -> tuple[str, list[Listing]] | None:
    """(text above the table, listings) of one page."""
    words = [w for w in layout.words if w.page == page]
    rules = [v for v in layout.vectors if v.page == page]
    upright = [v for v in rules if v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5]
    level = [v for v in rules if v.y1 - v.y0 < 2 and v.x1 - v.x0 > 5]
    if not words or not upright or not level:
        return None
    # A column border is as long as a few rows together.
    borders = []
    for group in _clusters([v.x0 for v in upright]):
        pieces = [v for v in upright if group[0] <= v.x0 <= group[-1]]
        if sum(v.y1 - v.y0 for v in pieces) > 60:
            borders.append((group[0] + group[-1]) / 2)
    rows = [sum(g) / len(g) for g in _clusters([v.y0 for v in level])]
    if len(borders) < 2 or len(rows) < 3:
        return None
    # A table continued on a new page has no rule above its first row.
    top = max(v.y1 for v in upright)
    if top - rows[-1] > 5:
        rows.append(top)

    def crossed(x: float, low: float, high: float) -> bool:
        middle = (low + high) / 2
        return any(abs(v.x0 - x) <= 3 and v.y0 <= middle <= v.y1 for v in upright)

    # The last column's right border may lie beyond the page.
    edges = [*borders, float("inf")]
    cells: dict[tuple[int, int], list[PdfTextFragment]] = {}
    above: list[PdfTextFragment] = []
    for word in words:
        # (A word's y is its baseline, just above the rule under its row.)
        row = next(
            (i for i, (a, b) in enumerate(pairwise(rows)) if a <= word.y + 2 < b),
            None,
        )
        column = next(
            (i for i, (a, b) in enumerate(pairwise(edges)) if a - 3 <= word.x < b - 3),
            None,
        )
        if row is None and word.y >= rows[-1] - 2:
            above.append(word)
        elif row is None or column is None:
            return None
        else:
            cells.setdefault((row, column), []).append(word)

    columns = range(len(edges) - 1)
    days: dict[int, int | None] = {}
    numbered: set[int] = set()
    title: list[PdfTextFragment] = list(above)
    listings: list[Listing] = []
    headed = False
    for row in reversed(range(len(rows) - 1)):
        texts = {c: _text(cells[row, c]) for c in columns if (row, c) in cells}
        low, high = rows[row], rows[row + 1]
        if any(t.casefold() in _DAYS for t in texts.values()):
            # A header cell spans the columns no border divides at its height.
            spans: list[list[int]] = []
            for column in columns:
                if spans and not crossed(edges[column], low, high):
                    spans[-1].append(column)
                else:
                    spans.append([column])
            for span in spans:
                said = [texts[c] for c in span if c in texts]
                if not said:
                    for column in span:
                        days.setdefault(column, None)
                    continue
                if len(said) != 1 or said[0].casefold() not in _DAYS:
                    return None
                day = _DAYS.index(said[0].casefold())
                for column in span:
                    if headed and days.get(column) != day:
                        return None
                    days[column] = day
            headed = True
            continue
        if not headed:
            for column in texts:
                title += cells[row, column]
            continue
        if any(t.casefold() in (_NAME_HEAD, _NUMBER_HEAD) for t in texts.values()):
            numbered = {c for c, t in texts.items() if t.casefold() == _NUMBER_HEAD}
            continue
        for column, text in texts.items():
            if column in numbered:
                if column - 1 not in texts:
                    return None
                continue
            if text.casefold() in _AREA_LABELS:
                continue
            numbers = texts.get(column + 1, "") if column + 1 in numbered else ""
            found = _listings(text, days.get(column), numbers)
            if found is None:
                return None
            listings += found
    if not headed or not listings:
        return None
    return _text(title), listings


# Kisalföldi's pages: "Csorna kommunális hulladékszállítási napok utca bontásban".
_HTML_TITLE = re.compile(
    r"^(?P<town>.+?)\s+kommunális hulladékszállítási napok utca bontásban$",
    re.IGNORECASE,
)
_HTML_HEAD = re.compile(r"(?:közterület neve|utca név) ürítési nap", re.IGNORECASE)
# Latin-1 look-alikes typed for the Hungarian double accents ("hétfõ").
_DOUBLE_ACCENTS = str.maketrans("õÕûÛ", "őŐűŰ")


def _cell(element: Any) -> str:
    return " ".join(element.get_text(" ", strip=True).split()).translate(
        _DOUBLE_ACCENTS
    )


def read_html_table(response: Any) -> tuple[str, list[Listing]] | None:
    """(settlement in the heading, listings) of a "street | weekday" page.

    ``None`` unless the page has the heading, exactly one such table and every
    row of it is a name and one weekday.
    """
    titles = [
        match["town"]
        for heading in parsers.HtmlParser("h1")(response)
        if (match := _HTML_TITLE.match(_cell(heading)))
    ]
    tables = []
    for table in parsers.HtmlParser("table")(response):
        rows = [[_cell(c) for c in tr.select("td, th")] for tr in table.select("tr")]
        if rows and _HTML_HEAD.fullmatch(" ".join(rows[0])):
            tables.append(rows[1:])
    if len(titles) != 1 or len(tables) != 1 or not tables[0]:
        return None
    listings = []
    for row in tables[0]:
        if len(row) != 2 or not row[0] or row[1].casefold() not in _DAYS:
            return None
        day = _DAYS.index(row[1].casefold())
        listings.append(Listing(row[0], day, None, bool(_PART.search(row[0]))))
    return titles[0], listings


# Balatonfüred: one table per settlement, folded under its name, with one
# mixed waste day column or one per half of the year, the halves in the heading
# ("10.01. és 03.31. közötti hulladékszállítási nap").
_FOLDED_HEAD = re.compile(r"utcanév", re.IGNORECASE)
_AFTER_DAYS = re.compile(r"szelektív", re.IGNORECASE)
_FOLDED_YEAR = re.compile(r"(20\d\d)\.\s*évi\s+hulladéknaptár", re.IGNORECASE)
_MONTH_DAY = re.compile(r"(?<!\d)(\d\d)\.(\d\d)(?!\d)")
_DAY_LIST = re.compile(
    rf"(?:{'|'.join(_DAYS)})(?:\s*(?:,|és)\s*(?:{'|'.join(_DAYS)}))*"
)

# ((month, day), (month, day)): the first and last day of a half of the year.
Period = tuple[tuple[int, int], tuple[int, int]]


class SeasonStreet(NamedTuple):
    """A street's weekdays in winter and summer.

    ``None`` where the cell is empty or says more than a list of weekdays.
    """

    name: str
    winter: frozenset[int] | None
    summer: frozenset[int] | None
    # Whether the name means only a stretch or a side of a street.
    partial: bool = False


class SeasonTables(NamedTuple):
    """One settlement's table of a page of folded "street | days" tables."""

    # The years the page's calendar lists are headed with.
    years: frozenset[int]
    # The summer half: of this table's heading, else the one every heading of
    # the page that names one agrees on.
    summer: Period | None
    # ``None`` where the settlement has no table that reads.
    streets: list[SeasonStreet] | None


def _summer_half(headings: Sequence[str]) -> Period | None:
    """The summer period of a winter and a summer column heading.

    ``None`` unless each names two days and the two periods make up the year.
    """
    periods = []
    for heading in headings:
        found = [(int(m), int(d)) for m, d in _MONTH_DAY.findall(heading)]
        if len(found) != 2:
            return None
        periods.append((found[0], found[1]))
    if len(periods) != 2:
        return None
    summer, winter = sorted(periods, key=lambda p: p[0] > p[1])
    try:
        # (Any common year: the halves must follow each other day by day.)
        first, last, start, end = (date(2001, *d) for d in (*summer, *winter))
    except ValueError:
        return None
    one = timedelta(days=1)
    if not (first <= last and start == last + one and end == first - one):
        return None
    return summer


def _day_list(cell: str) -> frozenset[int] | None:
    text = cell.casefold()
    if not _DAY_LIST.fullmatch(text):
        return None
    return frozenset(
        _DAYS.index(word) for word in re.findall(r"\w+", text) if word in _DAYS
    )


def _folded(table: Any) -> tuple[Period | None, list[SeasonStreet]] | None:
    """(the heading's summer period, streets) of one table, ``None`` if unread."""
    rows = [[_cell(c) for c in tr.select("td, th")] for tr in table.select("tr")]
    head = next(
        (i for i, r in enumerate(rows) if r and _FOLDED_HEAD.fullmatch(r[0])), None
    )
    if head is None:
        return None
    width = len(rows[head])
    end = next((i for i, c in enumerate(rows[head]) if _AFTER_DAYS.search(c)), 0)
    if end < 2:
        return None
    headings, body = rows[head][1:end], rows[head + 1 :]
    # (A second heading row names the halves of the year.)
    if body and not body[0][0] and len(body[0]) == width:
        headings = [f"{a} {b}" for a, b in zip(headings, body[0][1:end], strict=True)]
        body = body[1:]
    summer = _summer_half(headings)
    # Where the summer column stands among the two.
    second = 0
    if summer:
        starts = [_MONTH_DAY.search(h) for h in headings]
        second = next(
            i for i, m in enumerate(starts) if m and (int(m[1]), int(m[2])) == summer[0]
        )
    streets = []
    for row in body:
        if not any(row):
            continue
        if len(row) != width or not row[0]:
            return None
        cells = [_day_list(c) for c in row[1:end]]
        if summer:
            days = cells[1 - second], cells[second]
        else:
            # Halves that are not told apart: only one day for both is sure.
            same = cells[0] if len(set(cells)) == 1 else None
            days = same, same
        streets.append(SeasonStreet(row[0], *days, bool(_PART.search(row[0]))))
    return (summer, streets) if streets else None


def read_folded_tables(response: Any, settlement: str) -> SeasonTables | None:
    """One settlement's table of a page of folded tables, ``None`` if it has none.

    The years and (for a table with a single day column) the summer period are
    the page's. ``None`` for a response without any such table.
    """
    wanted = lookups.normalize_loose(settlement)
    years: set[int] = set()
    periods: set[Period] = set()
    found = []
    for fold in parsers.HtmlParser("details")(response):
        title = fold.find("summary")
        if title is None:
            continue
        if year := _FOLDED_YEAR.search(_cell(title)):
            years.add(int(year[1]))
        tables = fold.select("table")
        read = [_folded(table) for table in tables]
        periods |= {one[0] for one in read if one and one[0]}
        if tables and lookups.normalize_loose(_cell(title)) == wanted:
            found.append(read)
    if not years:
        return None
    summer = next(iter(periods)) if len(periods) == 1 else None
    one = found[0][0] if len(found) == 1 and len(found[0]) == 1 else None
    if one is None:
        return SeasonTables(frozenset(years), summer, None)
    return SeasonTables(frozenset(years), one[0] or summer, one[1])


# NHSZ Tatabánya: "Komárom- vegyes hulladékszállítási napok összesítése".
_ROW_TITLE = re.compile(
    r"^(?P<town>[^\W\d][^\d]*?)\s*-?\s*vegyes hulladék(?:szállítási|gyűjtési) napok"
    r"\s+összesítése$",
    re.IGNORECASE,
)
_ROW_HEAD = re.compile(r"gyűj?tési nap:?", re.IGNORECASE)
# The words a street name ends in; what follows one narrows the listing.
_KIND = re.compile(
    r"\b(?:utca|útca|u\b\.?|út|útja|tér|tere|köz|sor|krt\b\.?|körút|sétány|dűlő|"
    r"fasor|liget|ltp\b\.?|lakótelep|lakópark|rakpart|lépcső)(?!\w)",
    re.IGNORECASE,
)
_ROW_PART = re.compile(
    r"[():+,/]|\b(?:fele|rész|része|alsó|felső|alja|vége|eleje|egy|többi|megmaradt|"
    r"páros|páratlan|oldal\w*|szakasz|tömbök|th)\b",
    re.IGNORECASE,
)


_KINDS = {
    **dict.fromkeys(("utca", "u", "ut", "utja"), "utca"),
    **dict.fromkeys(("ltp", "lakotelep", "lakopark"), "ltp"),
    **{w: w for w in ("ter", "koz", "sor", "dulo", "setany", "krt", "korut")},
}


def _row_listing(text: str, weekday: int) -> Listing | None:
    """One row's street; whatever says more than the street makes it a part."""
    name = " ".join(text.split()).strip(" .,;")
    if not name or len(name) > 90:
        return None
    # "Csillag 2-4-6-12": house numbers after a name that has no type word.
    numbered = re.search(r"(?<=[^\W\d]{3})[ .]+\d+(?=[-.,/]|\s*\d|$)", name)
    kind = _KIND.search(name, 1)
    if numbered and not kind:
        return Listing(name[: numbered.start()], weekday, None, True)
    if kind:
        stem, rest = name[: kind.end()], name[kind.end() :]
        # (A further type word: "Barátkúti utca- vaskapu", "u. fele".)
        if rest.strip(" ."):
            return Listing(stem.strip(), weekday, None, True)
    return Listing(name, weekday, None, bool(_ROW_PART.search(name)))


def _rows(layout: PdfWordLayout, page: int) -> tuple[str, list[list[str]]] | None:
    """(text above the table, [name, day] cells) of one two column page."""
    words = [w for w in layout.words if w.page == page]
    rules = [v for v in layout.vectors if v.page == page]
    upright = [v for v in rules if v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5]
    level = [v for v in rules if v.y1 - v.y0 < 2 and v.x1 - v.x0 > 5]
    if not words or not upright or not level:
        return None
    borders = []
    for group in _clusters([v.x0 for v in upright]):
        pieces = [v for v in upright if group[0] <= v.x0 <= group[-1]]
        if sum(v.y1 - v.y0 for v in pieces) > 20:
            borders.append((group[0] + group[-1]) / 2)
    rows = [sum(g) / len(g) for g in _clusters([v.y0 for v in level])]
    if len(borders) != 3 or len(rows) < 2:
        return None
    top = max(v.y1 for v in upright)
    if top - rows[-1] > 5:
        rows.append(top)
    bottom = min(v.y0 for v in upright)
    if rows[0] - bottom > 5:
        rows.insert(0, bottom)
    cells: dict[int, list[list[PdfTextFragment]]] = {}
    above = []
    for word in words:
        if word.y >= rows[-1] - 2:
            above.append(word)
            continue
        row = next(
            (i for i, (a, b) in enumerate(pairwise(rows)) if a <= word.y + 2 < b),
            None,
        )
        if row is None or not borders[0] - 3 <= word.x < borders[2]:
            return None
        cells.setdefault(row, [[], []])[word.x >= borders[1] - 3].append(word)
    found = []
    for row in sorted(cells, reverse=True):
        names, days = cells[row]
        baselines = sorted({round(w.y) for w in days}, reverse=True)
        if len(baselines) < 2:
            found.append([_text(names), _text(days)])
            continue
        # Rows with no rule between them: a name and its day share a baseline.
        if {round(w.y) for w in names} != set(baselines):
            return None
        found += [
            [
                _text([w for w in names if round(w.y) == y]),
                _text([w for w in days if round(w.y) == y]),
            ]
            for y in baselines
        ]
    return _text(above), found


def read_row_table(layout: PdfWordLayout) -> tuple[str, list[Listing]] | None:
    """(settlement in the title, listings) of a "street | weekday" PDF."""
    title = ""
    listings: list[Listing] = []
    for page in sorted({w.page for w in layout.words}):
        read = _rows(layout, page)
        if read is None:
            return None
        above, rows = read
        if above:
            match = _ROW_TITLE.match(above)
            if title or not match:
                return None
            title = match["town"]
        elif not title:
            return None
        for name, day in rows:
            if _ROW_HEAD.fullmatch(day):
                continue
            if day.casefold() not in _DAYS:
                return None
            listing = _row_listing(name, _DAYS.index(day.casefold()))
            if listing is None:
                return None
            listings.append(listing)
    return (title, _unsure_spellings(listings)) if listings else None


# SZOVA's unruled list of Szombathely: a line per street, "Acél utca Csütörtök".
_WEEKDAY_LIST_HEAD = "utcanév fő nap (kommunális)"
# What may follow the day without changing it.
_WEEKDAY_LIST_REMARK = re.compile(
    r"|\(gyűjtőpont [^()]*\)|útviszonyok figyelembe vételével", re.IGNORECASE
)
# "Kőszegi út (11-es huszár út folytatása.)": where the street runs.
_CONTINUES = re.compile(r"\s*\([^()]*folytatása\.?\)", re.IGNORECASE)
# "66- tól és 87- től": from there to the end of the street ("66-tól végig").
_ONWARDS = re.compile(r"(?<=\d)\s*-\s*(t[óő]l)\b(?!\s+végig)", re.IGNORECASE)


def read_weekday_list(layout: PdfWordLayout) -> tuple[str, list[Listing]] | None:
    """("Szombathely", listings) of SZOVA's "street  weekday" list.

    The list does not name its town: its heading is SZOVA's own. The list ends
    where the notes on more than one collection a week ("Heti 2 ...") begin.
    """
    lines: dict[tuple[int, int], list[PdfTextFragment]] = {}
    for word in layout.words:
        lines.setdefault((word.page, -round(word.y)), []).append(word)
    texts = [_text(lines[key]) for key in sorted(lines)]
    if not texts or texts[0].casefold() != _WEEKDAY_LIST_HEAD:
        return None
    listings: list[Listing] = []
    for text in texts[1:]:
        if text.startswith("Heti "):
            break
        words = text.split()
        at = next((i for i, w in enumerate(words) if i and w.casefold() in _DAYS), 0)
        if not at:
            return None
        remark = " ".join(words[at + 1 :])
        day = _DAYS.index(words[at].casefold())
        name = _CONTINUES.sub("", " ".join(words[:at]))
        found = _listings(
            _ONWARDS.sub(r"-\1 végig", name),
            day if _WEEKDAY_LIST_REMARK.fullmatch(remark) else None,
            "",
        )
        if found is None:
            return None
        listings += found
    return ("Szombathely", listings) if listings else None


def _spelled(name: str) -> tuple[str, str]:
    """(name words, kind of way): utca and út are too often mixed up to tell."""
    text = unicodedata.normalize("NFKD", name.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]+", text)
    kind = ""
    if len(words) > 1 and words[-1] in _KINDS:
        kind = _KINDS[words.pop()]
    return "".join(words), kind


def _one_off(one: str, other: str) -> bool:
    """Whether two spellings look like one word typed twice.

    The same, one letter more ("Baros" / "Baross") or i for y ("Ghiczy" /
    "Ghyczy"). Another letter is another name ("Bercsényi" / "Berzsenyi").
    """
    short, long = sorted((one, other), key=len)
    if len(long) - len(short) > 1:
        return False
    if short == long:
        return True
    if len(long) < 5 or any(c.isdigit() for c in long):
        return False
    if len(short) == len(long):
        return short.replace("y", "i") == long.replace("y", "i")
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def _unsure_spellings(listings: list[Listing]) -> list[Listing]:
    """Mark as parts the listings another, nearly equal one gives another day.

    "Baros G. utca" (Thursday) beside "Baross G. utca" (Tuesday), "Bánomi ltp."
    beside "Bánomi lakópark": one street typed twice cannot be told apart from
    two, so neither gets a day.
    """
    spelled = [_spelled(x.name) for x in listings]
    unsure = set()
    for i, (name, kind) in enumerate(spelled):
        for j in range(i):
            other, other_kind = spelled[j]
            if (
                (listings[i].weekday, listings[i].days)
                != (listings[j].weekday, listings[j].days)
                and (kind == other_kind or "" in (kind, other_kind))
                and _one_off(name, other)
            ):
                unsure |= {i, j}
    return [
        x._replace(partial=True) if i in unsure else x for i, x in enumerate(listings)
    ]


# NHSZ Szolnok's street finder: "Találatok a kiválasztott településen: Szolnok".
_SEARCH_TITLE = re.compile(r"Találatok a kiválasztott településen: (?P<town>.+)")


def read_search_table(response: Any) -> tuple[str, list[Listing]] | None:
    """(settlement, listings) of one page of a street search, one letter's streets.

    ``None`` unless the page names the settlement and every row is a street and
    its weekdays ("kedd csütörtök").
    """
    rows = [
        [_cell(c) for c in row.select("div.t1_table")]
        for row in parsers.HtmlParser("div.row_wrapper")(response)
    ]
    titles = [
        match["town"]
        for row in parsers.HtmlParser("div.row_wrapper")(response)
        if (match := _SEARCH_TITLE.fullmatch(_cell(row)))
    ]
    listings = []
    for row in rows:
        if not row:
            continue
        if len(row) != 2 or not row[0]:
            return None
        words = row[1].casefold().split()
        if not words or any(word not in _DAYS for word in words):
            return None
        days = frozenset(_DAYS.index(word) for word in words)
        listings.append(
            Listing(row[0], min(days), None, bool(_PART.search(row[0])), days)
        )
    if len(titles) != 1 or not listings:
        return None
    return titles[0], listings


_SCRIPT_STREETS = re.compile(r"const wasteCalendarStreets = (\[.*?\]);\s*\n")


def read_script_table(response: Any) -> tuple[str, list[Listing]] | None:
    """(settlement, listings) of A.K.S.D.'s calendar page, from its script.

    The page is the one of the postal code chosen before. A street with two
    weekdays ("Csütörtök", "Szerda") is split between them in a way the page does
    not say, so it is marked as a part.
    """
    streets = _SCRIPT_STREETS.search(response.text)
    towns = {_cell(city) for city in parsers.HtmlParser("div.city")(response)}
    if not streets or len(towns) != 1:
        return None
    listings = []
    for street in json.loads(streets[1]):
        days = [day.strip().casefold() for day in street["options"]["black"]]
        if not days or any(day not in _DAYS for day in days):
            return None
        found = frozenset(_DAYS.index(day) for day in days)
        listings.append(
            Listing(street["label"], min(found), None, len(found) > 1, found)
        )
    return (towns.pop(), listings) if listings else None


# Ajka: "Ajka város ... Hulladéknaptár 2027", then pairs of columns headed
# "Ajka utcaszintű járatrend" | "Vegyes hulladék".
_AJKA_TITLE = re.compile(r"\b(?P<town>[^\W\d]+) város\b")
_AJKA_FOOTER = "Együtt többet tehetünk"


def read_column_table(layout: PdfWordLayout) -> tuple[str, list[Listing]] | None:
    """(settlement, listings) of Ajka's one page of "street | day(s)" columns.

    The table has no ruled cells: columns start where their headings do and a
    row is the words on one baseline. ``None`` unless every row below the
    headings is names beside weekdays ("hétfő és péntek"). A name keeps what is
    printed with it ("(egyéni)", "152/181-ig"): each is its own listing.
    """
    if any(w.page for w in layout.words):
        return None
    lines: list[list[PdfTextFragment]] = []
    for word in sorted(layout.words, key=lambda w: (-w.y, w.x)):
        if lines and lines[-1][0].y - word.y <= 3:
            lines[-1].append(word)
        else:
            lines.append([word])
    head = next(
        (i for i, row in enumerate(lines) if "utcaszintű járatrend" in _text(row)),
        None,
    )
    if head is None:
        return None
    heading = sorted(lines[head], key=lambda w: w.x)
    starts = []
    for word, after in zip(heading, [*heading[1:], None], strict=True):
        if word.text == "Ajka" or (
            word.text == "Vegyes" and after and after.text == "hulladék"
        ):
            starts.append(word.x)
    if len(starts) < 2 or len(starts) % 2:
        return None
    title = _AJKA_TITLE.search(" ".join(_text(row) for row in lines[:head]))
    listings = []
    for row in lines[head + 1 :]:
        if _AJKA_FOOTER in _text(row):
            continue
        cells: list[list[PdfTextFragment]] = [[] for _ in starts]
        for word in row:
            # (Cells start a little left of their headings.)
            column = sum(word.x >= x - 8 for x in starts) - 1
            if column < 0:
                return None
            cells[column].append(word)
        for names, days in zip(cells[::2], cells[1::2], strict=True):
            if not names and not days:
                continue
            said = _text(days).casefold().split(" és ")
            if not names or any(day not in _DAYS for day in said):
                return None
            found = frozenset(_DAYS.index(day) for day in said)
            listings.append(Listing(_text(names), min(found), None, False, found))
    if not title or not listings:
        return None
    return title["town"], listings


# Dorog: "Dorog utcalista | HÉTFŐ | KEDD | CSÜTÖRTÖK | Megjegyzés", an "X"
# under each day of the street.
_MARK_TITLE = re.compile(r"(?P<town>[^\W\d]+) utcalista")


def _mark_page(
    layout: PdfWordLayout, page: int
) -> list[list[list[PdfTextFragment]]] | None:
    """The ruled rows of one page, each as its cells' words (top row first)."""
    words = [w for w in layout.words if w.page == page]
    rules = [v for v in layout.vectors if v.page == page]
    upright = [v for v in rules if v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5]
    level = [v for v in rules if v.y1 - v.y0 < 2 and v.x1 - v.x0 > 5]
    borders = []
    for group in _clusters([v.x0 for v in upright]):
        pieces = [v for v in upright if group[0] <= v.x0 <= group[-1]]
        if sum(v.y1 - v.y0 for v in pieces) > 60:
            borders.append((group[0] + group[-1]) / 2)
    rows = [sum(g) / len(g) for g in _clusters([v.y0 for v in level])]
    if len(borders) != 6 or len(rows) < 2:
        return None
    top = max(v.y1 for v in upright)
    if top - rows[-1] > 5:
        rows.append(top)
    cells: dict[int, list[list[PdfTextFragment]]] = {}
    for word in words:
        row = next(
            (i for i, (a, b) in enumerate(pairwise(rows)) if a <= word.y + 2 < b),
            None,
        )
        column = next(
            (
                i
                for i, (a, b) in enumerate(pairwise(borders))
                if a - 3 <= word.x < b - 3
            ),
            None,
        )
        if row is None or column is None:
            return None
        cells.setdefault(row, [[] for _ in range(5)])[column].append(word)
    return [cells[row] for row in sorted(cells, reverse=True)]


def read_mark_table(layout: PdfWordLayout) -> tuple[str, list[Listing]] | None:
    """(settlement, listings) of Dorog's "street | day marks" table.

    ``None`` unless every ruled row is a heading or a name with an "X" under at
    least one day. A day cell saying anything else makes the listing a part.
    """
    title = ""
    listings: list[Listing] = []
    for page in sorted({w.page for w in layout.words}):
        rows = _mark_page(layout, page)
        if rows is None:
            return None
        for cells in rows:
            name, *marked = (_text(cell) for cell in cells[:4])
            match = _MARK_TITLE.fullmatch(name)
            if match:
                if [m.casefold() for m in marked] != ["hétfő", "kedd", "csütörtök"]:
                    return None
                title = match["town"]
                continue
            # One row of names beside one row of marks.
            if len({round(w.y) for cell in cells[1:4] for w in cell}) > 1:
                return None
            days = frozenset(
                day for day, mark in zip((0, 1, 3), marked, strict=True) if mark == "X"
            )
            if not title or not days:
                return None
            listing = _row_listing(name, min(days))
            if listing is None:
                return None
            other = any(mark not in ("", "X") for mark in marked)
            listings.append(
                listing._replace(days=days, partial=listing.partial or other)
            )
    if not listings:
        return None
    return title, _unsure_spellings(listings)


# Nagymaros: one list per collection day (and one of the same day's small truck
# area), "Közterület neve | Gyűjtés napja", the day as its letter.
PART_URL = (
    r"/(?P<town>[^/-]+)-(?P<day>hetfo|kedd|szerda)(?:-[a-z-]+)?"
    r"-(?:utcalista|terulet)\.pdf"
)
_LETTERS = {"h": 0, "k": 1, "sz": 2}
_PART_DAYS = {"hetfo": 0, "kedd": 1, "szerda": 2}
_LETTER_HEAD = re.compile(
    r"(?:közterület|utca) (?:neve|név) gyűjtés napja", re.IGNORECASE
)


def _letter_rows(layout: PdfWordLayout) -> list[list[str]] | None:
    """The cells of every ruled row of a two or three column list."""
    found = []
    for page in sorted({w.page for w in layout.words}):
        rules = [v for v in layout.vectors if v.page == page]
        upright = [v for v in rules if v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5]
        level = [v for v in rules if v.y1 - v.y0 < 2 and v.x1 - v.x0 > 5]
        borders = []
        for group in _clusters([v.x0 for v in upright]):
            pieces = [v for v in upright if group[0] <= v.x0 <= group[-1]]
            if sum(v.y1 - v.y0 for v in pieces) > 20:
                borders.append((group[0] + group[-1]) / 2)
        if len(borders) not in (3, 4):
            return None
        # (The underline of a linked name is a rule too, but starts inside.)
        rows = [
            sum(g) / len(g)
            for g in _clusters([v.y0 for v in level if v.x1 >= borders[-1] - 3])
        ]
        if len(rows) < 2:
            return None
        top = max(v.y1 for v in upright)
        if top - rows[-1] > 5:
            rows.append(top)
        cells: dict[int, list[list[PdfTextFragment]]] = {}
        for word in (w for w in layout.words if w.page == page):
            row = next(
                (i for i, (a, b) in enumerate(pairwise(rows)) if a <= word.y + 2 < b),
                None,
            )
            column = next(
                (
                    i
                    for i, (a, b) in enumerate(pairwise(borders))
                    if a - 3 <= word.x < b - 3
                ),
                None,
            )
            if row is None or column is None:
                return None
            cells.setdefault(row, [[], [], []])[column].append(word)
        found += [
            [_text(cell) for cell in cells[row]] for row in sorted(cells, reverse=True)
        ]
    return found


def read_part_tables(
    parts: Sequence[tuple[str, PdfWordLayout]],
) -> tuple[str, list[Listing]] | None:
    """(settlement, listings) of a list given in several files by day.

    ``parts`` are (URL, layout) pairs, the settlement and the day taken from
    the file names. All or nothing: every file must read whole with its own
    day's letter only, and no street may stand twice.
    """
    towns = set()
    listings: list[Listing] = []
    for url, layout in parts:
        name = re.search(PART_URL, url, re.IGNORECASE)
        rows = _letter_rows(layout)
        if name is None or not rows:
            return None
        towns.add(name["town"])
        day = _PART_DAYS[name["day"].casefold()]
        read = 0
        for street, letter, note in rows:
            if _LETTER_HEAD.fullmatch(f"{street} {letter}"):
                continue
            if (
                not street
                or _LETTERS.get(letter.casefold()) != day
                or note.casefold() not in ("", "kisautó")
            ):
                return None
            listings.append(Listing(street, day, None, bool(_PART.search(street))))
            read += 1
        if not read:
            return None
    names = [x.name.casefold() for x in listings]
    if len(towns) != 1 or len(set(names)) != len(names):
        return None
    return towns.pop(), listings


def read_day_table(layout: PdfWordLayout) -> tuple[str, list[Listing]] | None:
    """(settlement in the title, listings) of a whole list, else ``None``."""
    pages = []
    for page in sorted({w.page for w in layout.words}):
        read = _page(layout, page)
        if read is None:
            return None
        pages.append(read)
    if not pages:
        return None
    title = " ".join(_TITLE_WORD.sub(" ", pages[0][0]).split())
    if any(t and _TITLE_WORD.sub(" ", t).strip() != title for t, _ in pages[1:]):
        return None
    return title, [listing for _title, found in pages for listing in found]


# TAPPE's district lists ("Körzetek"): streets under zone codes or numbered
# districts, one layout per town.
class ZoneStreet(NamedTuple):
    """A street of one district list: its zone code and/or weekday.

    ``kind`` is "K" (mixed), "SZ" (selective) or "Z" (green).
    """

    kind: str
    name: str
    code: str | None
    weekday: int | None
    partial: bool = False


_ZONE_CODE = re.compile(r"(K|Sz|SZ|Z)-?(\d)")
_SECTION_HEAD = re.compile(
    r"(?P<number>[IVX]+)\.\s*körzet\s*\((?P<day>\w+)\)", re.IGNORECASE
)


def _rows_by_baseline(words: Sequence[PdfTextFragment]) -> list[list[PdfTextFragment]]:
    """The words of each line, top first, left to right."""
    rows: list[list[PdfTextFragment]] = []
    for word in sorted(words, key=lambda w: (w.page, -w.y, w.x)):
        last = rows[-1][0] if rows else None
        if last and last.page == word.page and last.y - word.y <= 3:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: w.x) for row in rows]


def _zone(name: str, kind: str, code: str | None, day: int | None) -> ZoneStreet | None:
    """One listed name; a bracketed stretch or a house range makes it a part."""
    name = " ".join(name.split()).strip(" ,;.") if name else ""
    if name.endswith((" u", " U")):
        name += "."
    base = name.split("(")[0].strip()
    if not base or not base[0].isupper() or len(base) > 60:
        return None
    part = bool(_PART.search(name)) or bool(re.search(r"\d+\s*-\s*\d", name))
    if part:
        base = re.split(r"\s+\d|-tól|-ig", base)[0].strip()
    return ZoneStreet(kind, base, code, day, part)


def _cell_lists(layout: PdfWordLayout) -> list[ZoneStreet] | None:
    """A ruled table of street names under zone code headings.

    A heading cell may span several columns; its own borders tell which.
    """
    upright = [v for v in layout.vectors if v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5]

    def cell(page: int, x: float, y: float) -> tuple[float, float] | None:
        rules = [
            v.x0 for v in upright if v.page == page and v.y0 - 1 <= y + 3 <= v.y1 + 1
        ]
        left = [r for r in rules if r <= x + 2]
        right = [r for r in rules if r > x + 2]
        return (max(left), min(right)) if left and right else None

    found: list[ZoneStreet] = []
    for page in sorted({w.page for w in layout.words}):
        words = [w for w in layout.words if w.page == page]
        heads = [w for w in words if _ZONE_CODE.fullmatch(w.text)]
        if not heads or max(h.y for h in heads) - min(h.y for h in heads) > 3:
            return None
        spans = []
        for head in heads:
            span = cell(page, head.x, head.y)
            match = _ZONE_CODE.fullmatch(head.text)
            if span is None or match is None:
                return None
            weekday = next(
                (
                    _DAYS.index(w.text.casefold())
                    for w in words
                    if w.text.casefold() in _DAYS
                    and 0 < w.y - head.y < 20
                    and abs(w.x - head.x) < 20
                ),
                None,
            )
            spans.append((span, match[1].upper(), match[2], weekday, head.x))
        cells: dict[tuple[float, float, float], list[PdfTextFragment]] = {}
        for word in words:
            if word.y >= heads[0].y - 3:
                continue
            span = cell(page, word.x, word.y)
            if span is None:
                return None
            cells.setdefault((round(word.y), *span), []).append(word)
        for (_y, left, right), said in cells.items():
            middle = (left + right) / 2
            over = [s for s in spans if s[0][0] <= middle <= s[0][1]]
            if not over:
                return None
            # Headings under one undivided cell (Elek "Sz-1", "Sz-2"): the
            # nearer one (a heading starts some 25 points left of its middle).
            _span, kind, number, weekday, _x = min(
                over, key=lambda s: abs(middle - s[4] - 25)
            )
            entry = _zone(_text(said), kind, number, weekday)
            if entry is None:
                return None
            found.append(entry)
    return found or None


def _code_rows(layout: PdfWordLayout) -> list[ZoneStreet] | None:
    """Vésztő: "street | old name | K-1 | SZ-1 | Z-1 | L-1" rows."""
    upright = [v for v in layout.vectors if v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5]
    borders = [sum(g) / len(g) for g in _clusters([v.x0 for v in upright])]
    if len(borders) < 6:
        return None
    found: list[ZoneStreet] = []
    for row in _rows_by_baseline(layout.words):
        codes = [m for w in row if (m := _ZONE_CODE.fullmatch(w.text))]
        if not codes:
            # Titles and headings stand above the first street of a page.
            if found and any(w.x < borders[1] for w in row):
                if not any("KÖRZETEK" in w.text for w in row):
                    return None
            continue
        kinds = [m[1].upper() for m in codes]
        name = _text([w for w in row if w.x < borders[1] - 2])
        if sorted(kinds) != ["K", "SZ", "Z"]:
            return None
        for match in codes:
            entry = _zone(name, match[1].upper(), match[2], None)
            if entry is None:
                return None
            found.append(entry)
    return found or None


def _section_lists(layout: PdfWordLayout) -> list[ZoneStreet] | None:
    """ "I. körzet (hétfő)" headings over comma lists or two columns of names."""
    sections: list[tuple[int, list[list[PdfTextFragment]]]] = []
    for row in _rows_by_baseline(layout.words):
        head = _SECTION_HEAD.fullmatch(" ".join(w.text for w in row))
        if head:
            if head["day"].casefold() not in _DAYS:
                return None
            sections.append((_DAYS.index(head["day"].casefold()), []))
        elif sections:
            sections[-1][1].append(row)
    if len(sections) < 2:
        return None
    paragraphs = any(
        w.text.endswith(",") for _day, rows in sections for r in rows for w in r
    )
    found = []
    for day, rows in sections:
        if paragraphs:
            names = " ".join(w.text for row in rows for w in row).split(",")
        else:
            # Two columns, the second right of the middle of an A4 page.
            names = [
                " ".join(w.text for w in side)
                for row in rows
                for side in (
                    [w for w in row if w.x < 290],
                    [w for w in row if w.x >= 290],
                )
                if side
            ]
        if not names:
            return None
        for name in names:
            entry = _zone(name, "K", None, day)
            if entry is None:
                return None
            found.append(entry)
    return found


# Orosháza, Szeghalom, Békéscsaba and Gyula. Their names carry stretches in
# words, typing slips and initials, so they are read more strictly.
# What a name may be followed by and still be that street, only a part of it.
_STRETCH = re.compile(
    r"^(?:\d|\(|[–-]|páros\b|páratlan\b|oldal\b|jobb\b|bal\b|a\s|az\s)"
    r"|(?:utcáig|utcától|útig|úttól|vasútig|körútig|oldala?|közti szakasz)$",
    re.IGNORECASE,
)
# What makes another entry of it: blocks of flats and the like, kept as printed.
_HOUSING = re.compile(r"\b(?:tömb\w*|ltp|lakótelep|kertes|üdülők)\b", re.IGNORECASE)
_WAYS = frozenset({"utca", "u", "ut", "útja", "utja"})


def _strict_entries(
    text: str, kind: str, code: str | None, day: int | None
) -> list[ZoneStreet] | None:
    """The street(s) one listed piece names, ``None`` if it is not understood."""
    name = " ".join(text.split()).strip(" ,;")
    if name.endswith((" u", " U")):
        name += "."
    if not name or len(name) > 90:
        return None
    if not (name[0].isupper() or re.match(r"\d+(?:-\w+)? ", name)):
        return None
    if _HOUSING.search(name):
        return [ZoneStreet(kind, name.rstrip("."), code, day, False)]
    way = _KIND.search(name, 1)
    if not way:
        part = bool(_PART.search(name)) or bool(re.search(r"\d+\s*-", name))
        if part:
            name = re.split(r"\s+\d|\s*\(|\s+[–-]", name)[0]
        return [ZoneStreet(kind, name, code, day, part)]
    stem, rest = name[: way.end()], name[way.end() :].strip(" .,")
    if not rest:
        return [ZoneStreet(kind, stem, code, day, False)]
    if rest == "u":  # "T utca u."
        return [ZoneStreet(kind, name, code, day, False)]
    if _STRETCH.search(rest):
        return [ZoneStreet(kind, stem, code, day, True)]
    # "Bodza u.Görbe u.": the comma between two streets is missing.
    if rest[0].isupper() and _KIND.search(rest, 1):
        others = _strict_entries(rest, kind, code, day)
        if others is None:
            return None
        return [ZoneStreet(kind, stem, code, day, False), *others]
    if _PART.search(rest) or any(c.isdigit() for c in rest):
        return [ZoneStreet(kind, stem, code, day, True)]
    return None


def _name_words(name: str) -> tuple[list[str], str]:
    """(words of the name, its kind of way) without case and accents."""
    text = unicodedata.normalize("NFKD", name.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]+", text)
    way = ""
    if len(words) > 1 and (words[-1] in _WAYS or words[-1] in _KINDS):
        way = "utca" if words[-1] in _WAYS else words[-1]
        words.pop()
    return words, way


def _may_be_one(one: str, other: str) -> bool:
    """Whether two names may be one street written two ways.

    "Dózsa Gy." and "Dózsa György", "Dankó" and "Dankó I.", "Ady E." and "Ady
    Endre", "Baros" and "Baross"; an "út" may be written "utca".
    """
    (a, a_way), (b, b_way) = _name_words(one), _name_words(other)
    if a_way != b_way and "" not in (a_way, b_way):
        return False
    if _one_off("".join(a), "".join(b)):
        return True
    if len(a) > len(b):
        a, b = b, a
    if not a or a[0] != b[0]:
        return False
    if len(a) == 1:
        return len(b) == 1 or len(b[1]) <= 2
    roman = re.compile(r"[ivx]+$")
    return len(a) == len(b) and all(
        x == y
        or (
            not (roman.match(x) and roman.match(y))
            and min(len(x), len(y)) <= 2
            and max(x, y, key=len).startswith(min(x, y, key=len))
        )
        for x, y in zip(a, b, strict=True)
    )


def _unsure_names(found: list[ZoneStreet]) -> list[ZoneStreet]:
    """Mark as parts the streets another spelling of the name puts elsewhere."""
    zones: dict[tuple[str, str], set[tuple[str | None, int | None]]] = {}
    for x in found:
        zones.setdefault((x.kind, x.name), set()).add((x.code, x.weekday))
    by_start: dict[tuple[str, str], list[str]] = {}
    for kind, name in zones:
        by_start.setdefault((kind, "".join(_name_words(name)[0])[:3]), []).append(name)
    unsure = set()
    for (kind, _start), names in by_start.items():
        for i, name in enumerate(names):
            for other in names[:i]:
                if zones[kind, name] != zones[kind, other] and _may_be_one(name, other):
                    unsure |= {(kind, name), (kind, other)}
    return [
        x._replace(partial=True) if (x.kind, x.name) in unsure else x for x in found
    ]


_NUMBERED_HEAD = re.compile(
    r"(?P<number>[IVX]+)\.\s*körzet(?:\s*\((?P<day>\w+)\))?", re.IGNORECASE
)
_ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5"}


def _paragraphs(rows: list[list[PdfTextFragment]]) -> list[str]:
    """The paragraphs of a section; a page break does not end one."""
    found: list[list[str]] = [[]]
    previous = None
    for row in rows:
        here = row[0]
        if previous and previous.page == here.page and previous.y - here.y > 20:
            found.append([])
        found[-1].append(" ".join(w.text for w in row))
        previous = here
    return [" ".join(lines) for lines in found if lines]


def _two_columns(rows: list[list[PdfTextFragment]]) -> list[str]:
    """The entries of two columns, a wrapped one joined again."""
    found = []
    for left in (True, False):
        entries: list[str] = []
        for row in rows:
            text = " ".join(w.text for w in row if (w.x < 290) is left)
            if not text:
                continue
            open_bracket = entries and entries[-1].count("(") > entries[-1].count(")")
            if entries and (text[0].islower() or (open_bracket and text[-1] == ")")):
                entries[-1] += f" {text}"
            else:
                entries.append(text)
        found += entries
    return found


def _numbered_lists(layout: PdfWordLayout) -> list[ZoneStreet] | None:
    """Orosháza's comma paragraphs and Szeghalom's columns of "N. körzet"."""
    sections: list[tuple[str, int | None, list[list[PdfTextFragment]]]] = []
    for row in _rows_by_baseline(layout.words):
        text = " ".join(w.text for w in row)
        head = _NUMBERED_HEAD.fullmatch(text)
        if head:
            day = None
            if head["day"]:
                if head["day"].casefold() not in _DAYS:
                    return None
                day = _DAYS.index(head["day"].casefold())
            number = _ROMAN.get(head["number"].upper())
            if number != str(len(sections) + 1):
                return None
            sections.append((number, day, []))
        elif sections and not text.isdigit():  # (not a page number)
            sections[-1][2].append(row)
    if len(sections) < 2:
        return None
    commas = sum(
        w.text.endswith(",") for _n, _d, rows in sections for r in rows for w in r
    )
    found: list[ZoneStreet] = []
    for number, day, rows in sections:
        if commas > 20:
            pieces = [p for text in _paragraphs(rows) for p in re.split("[,;]", text)]
        else:
            pieces = _two_columns(rows)
        for piece in pieces:
            if not piece.strip():
                continue
            entries = _strict_entries(piece, "K", number, day)
            if entries is None:
                return None
            found += entries
    return found or None


_HEADED_SECTION = re.compile(
    r"BÉKÉSCSABA Kommunális K(?P<number>\d) körzet ?- ?(?P<day>\w+)"
)

# A range's end run into the next name.
_MERGED_CELLS = re.compile(r"(?<=\d-\.\.) (?=[A-ZÁÉÍÓÖŐÚÜŰ])")


def _headed_rows(layout: PdfWordLayout) -> list[ZoneStreet] | None:
    """Békéscsaba: ruled rows of names under "K1 körzet- Hétfő" headings.

    A section runs on over the pages until the next heading, and all its
    columns (one per area, named in the row under the heading) are of its
    district, so only the rows are needed: some pages draw no column rules. A
    cell's text line is one entry; a lower line of the same ruled row that
    cannot start a name continues the entry above it.
    """
    level = [v for v in layout.vectors if v.y1 - v.y0 < 2 and v.x1 - v.x0 > 5]
    found: list[ZoneStreet] = []
    section: tuple[str, int] | None = None
    seen: list[str] = []
    for page in sorted({x.page for x in layout.lines}):
        rules = [
            sum(g) / len(g) for g in _clusters([v.y0 for v in level if v.page == page])
        ]
        bands: dict[int, list[PdfTextFragment]] = {}
        areas_below = None
        for line in sorted(
            (x for x in layout.lines if x.page == page), key=lambda w: (-w.y, w.x)
        ):
            head = _HEADED_SECTION.fullmatch(" ".join(line.text.split()))
            if head:
                if head["day"].casefold() not in _DAYS or bands:
                    return None
                section = head["number"], _DAYS.index(head["day"].casefold())
                seen.append(head["number"])
                areas_below = sum(y <= line.y + 2 for y in rules)
                continue
            if section is None:
                return None
            bands.setdefault(sum(y <= line.y + 2 for y in rules), []).append(line)
        if areas_below is not None:
            # The first ruled row below the heading names the areas.
            top = max(bands)
            if top >= areas_below:
                return None
            del bands[top]
        for lines in bands.values():
            entries: list[PdfTextFragment] = []
            for line in lines:
                text = line.text.strip()
                starts = text[:1].isupper() or re.match(r"\d+-[a-záéíóöőúüű]+ ", text)
                if starts:
                    entries.append(line)
                    continue
                above = [
                    (abs(e.x - line.x), k)
                    for k, e in enumerate(entries)
                    if e.y - line.y > 5 and abs(e.x - line.x) < 70
                ]
                if not above:
                    return None
                index = min(above)[1]
                first = entries[index]
                entries[index] = first._replace(text=f"{first.text.strip()} {text}")
            for entry in entries:
                if section is None:
                    return None
                # "Tompa u 19-.., 36-.. Vozárik u.": two cells read as one line.
                for piece in _MERGED_CELLS.split(entry.text):
                    read = _strict_entries(piece, "K", section[0], section[1])
                    if read is None:
                        return None
                    found += read
    if seen != ["1", "2", "3", "4", "5"]:
        return None
    return found


def _stacked_tables(layout: PdfWordLayout) -> list[ZoneStreet] | None:
    """Gyula: ruled tables of names under "K-1", "Sz-1", "Z-1" headings.

    A page may hold a second table below the first (K-5). The blocks' table of
    kitchen waste beside it is another round and is left aside.
    """
    upright = [v for v in layout.vectors if v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5]

    def cell(page: int, x: float, y: float) -> tuple[float, float] | None:
        rules = [
            v.x0 for v in upright if v.page == page and v.y0 - 1 <= y + 3 <= v.y1 + 1
        ]
        left = [r for r in rules if r <= x + 2]
        right = [r for r in rules if r > x + 2]
        return (max(left), min(right)) if left and right else None

    found: list[ZoneStreet] = []
    for page in sorted({w.page for w in layout.words}):
        words = [w for w in layout.words if w.page == page]
        heads = [w for w in words if _ZONE_CODE.fullmatch(w.text)]
        if not heads:
            return None
        other = [w for w in words if w.text == "konyhai"]
        for word in other:
            span = cell(page, word.x, word.y)
            if span is None:
                return None
            words = [w for w in words if not (w.y <= word.y + 3 and w.x >= span[0] - 2)]
        rows = sorted({round(h.y) for h in heads}, reverse=True)
        floors = [*[y + 20 for y in rows[1:]], float("-inf")]
        for top, floor in zip(rows, floors, strict=True):
            spans = []
            for head in (h for h in heads if round(h.y) == top):
                span = cell(page, head.x, head.y)
                match = _ZONE_CODE.fullmatch(head.text)
                weekday = next(
                    (
                        _DAYS.index(w.text.casefold())
                        for w in words
                        if w.text.casefold() in _DAYS
                        and 0 < w.y - head.y < 20
                        and abs(w.x - head.x) < 20
                    ),
                    None,
                )
                if span is None or match is None or weekday is None:
                    return None
                spans.append((span, match[1].upper(), match[2], weekday))
            cells: dict[tuple[float, float, float], list[PdfTextFragment]] = {}
            for word in words:
                if not floor < word.y < top - 3:
                    continue
                span = cell(page, word.x, word.y)
                if span is None:
                    return None
                cells.setdefault((round(word.y), *span), []).append(word)
            for (_y, left, right), said in cells.items():
                middle = (left + right) / 2
                over = [s for s in spans if s[0][0] <= middle <= s[0][1]]
                if len(over) != 1:
                    return None
                _span, kind, number, day = over[0]
                entries = _strict_entries(_text(said), kind, number, day)
                if entries is None:
                    return None
                found += entries
    return found or None


def read_zone_list(layout: PdfWordLayout) -> tuple[str, list[ZoneStreet]] | None:
    """(settlement, streets) of a TAPPE district list, all or nothing."""
    top = _rows_by_baseline(layout.words)
    text = " ".join(line.text for line in layout.lines).casefold()
    if not top or "körzet" not in text:
        return None
    title = top[0][0].text
    town = title.casefold()
    if town in ("orosháza", "szeghalom", "békéscsaba"):
        read = _headed_rows if town == "békéscsaba" else _numbered_lists
        found = read(layout)
        return (title, _unsure_names(found)) if found else None
    if town == "gyula":
        found = _stacked_tables(layout)
        return (title, _unsure_names(found)) if found else None
    if any(_SECTION_HEAD.fullmatch(" ".join(w.text for w in r)) for r in top):
        found = _section_lists(layout)
    elif "régi név" in text:
        found = _code_rows(layout)
    else:
        found = _cell_lists(layout)
    return (title, found) if found else None


def _route(cell: str, weekday: int) -> Listing | None:
    """A REGIO-KOM street; a remark in its cell limits it to a part."""
    lines = [x.strip() for x in cell.split("\n") if x.strip()]
    name = cell.split("(")[0] if "(" in lines[0] else lines[0]
    name = name.strip(" ,;")
    if not name or len(name) > 60:
        return None
    partial = len(lines) > 1 or "(" in cell or bool(_SHEET_REMARK.search(cell))
    return Listing(name, weekday, None, partial)


# The calendar's own page: "2027. évi hulladéknaptár – Jászapáti / Kommunális
# járatok utcáinak listája", the spreadsheet's table drawn under it.
_ROUTE_TITLE = re.compile(
    r"hulladéknaptár\s*[–-]\s*(?P<town>[^\W\d][^\d]*?)\s+Kommunális\s+járatok\s+"
    r"utcáinak\s+listája"
)


def read_route_page(layout: PdfWordLayout) -> tuple[str, list[Listing]] | None:
    """(settlement in the title, listings) of a calendar's page of routes.

    ``layout`` holds the text drawn as a form. All or nothing, like
    :func:`read_day_table`.
    """
    for page in sorted({w.page for w in layout.words}):
        words = [w for w in layout.words if w.page == page]
        title = _ROUTE_TITLE.search(_text(words))
        upright = [
            v
            for v in layout.vectors
            if v.page == page and v.x1 - v.x0 < 2 and v.y1 - v.y0 > 5
        ]
        if not title or not upright:
            continue
        # (The note on the green round stands right of the table.)
        right = max(v.x0 for v in upright)
        top = max(v.y1 for v in upright)
        table = [w for w in words if w.x < right and w.y < top]
        read = read_day_table(layout._replace(words=table))
        if read is None:
            return None
        listings = [_route(x.name, x.weekday) for x in read[1] if x.weekday is not None]
        if len(listings) != len(read[1]) or None in listings:
            return None
        return title["town"], [x for x in listings if x]
    return None


# REGIO-KOM: "jaratok_utca_szerint.xlsx".
SHEET_URL = r"jaratok_utca[^/]*\.xlsx"
_SHEET_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_SHEET_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_CELL_REF = re.compile(r"([A-Z]+)(\d+)")
# A remark in a street's cell: a stretch or a part of the street.
_SHEET_REMARK = re.compile(r"tól\b|től\b|\bfelé\b|ig\b|\bpáros\b|\bpáratlan\b")


def _position(reference: str) -> tuple[int, int]:
    """(row, column) of a cell reference such as "B12", both from 1."""
    match = _CELL_REF.fullmatch(reference)
    if not match:
        raise ValueError(f"unreadable cell reference {reference!r}")
    column = 0
    for letter in match[1]:
        column = column * 26 + ord(letter) - ord("A") + 1
    return int(match[2]), column


def _sheet_cells(
    content: bytes, wanted: str
) -> tuple[dict[tuple[int, int], str], dict[tuple[int, int], int]] | None:
    """({(row, column): text}, {merged cell: its last column}) of one sheet."""

    def fold(name: str) -> str:
        plain = unicodedata.normalize("NFKD", name.casefold())
        return "".join(c for c in plain if c.isalnum())

    with zipfile.ZipFile(io.BytesIO(content)) as archive:

        def xml(path: str) -> ElementTree.Element:
            data = archive.read(path)
            # A spreadsheet's parts declare no DTD; without one there are no
            # entities to expand.
            if b"<!DOCTYPE" in data or b"<!ENTITY" in data or b"\x00" in data:
                raise ValueError(f"unexpected XML in {path}")
            return ElementTree.fromstring(data)  # nosec B314

        ids = [
            sheet.get(_SHEET_REL)
            for sheet in xml("xl/workbook.xml").findall("m:sheets/m:sheet", _SHEET_NS)
            if fold(sheet.get("name", "")) == fold(wanted)
            and sheet.get("state", "visible") == "visible"
        ]
        if len(ids) != 1:
            return None
        targets = {
            rel.get("Id"): rel.get("Target", "")
            for rel in xml("xl/_rels/workbook.xml.rels")
        }
        path = targets[ids[0]].lstrip("/")
        sheet = xml(path if path.startswith("xl/") else f"xl/{path}")
        shared = [
            "".join(t.text or "" for t in item.iterfind(".//m:t", _SHEET_NS))
            for item in xml("xl/sharedStrings.xml").findall("m:si", _SHEET_NS)
        ]
    cells: dict[tuple[int, int], str] = {}
    for cell in sheet.iterfind("m:sheetData/m:row/m:c", _SHEET_NS):
        if cell.find("m:f", _SHEET_NS) is not None:
            return None
        value = cell.findtext("m:v", None, _SHEET_NS)
        kind = cell.get("t")
        if kind == "inlineStr":
            value = "".join(t.text or "" for t in cell.iterfind(".//m:t", _SHEET_NS))
        elif value is not None and kind == "s":
            value = shared[int(value)]
        elif value is not None and kind != "str":
            return None
        if value and value.strip():
            cells[_position(cell.get("r", ""))] = value.strip()
    merged = {}
    for span in sheet.iterfind("m:mergeCells/m:mergeCell", _SHEET_NS):
        first, last = span.get("ref", "").split(":")
        merged[_position(first)] = _position(last)[1]
    return cells, merged


def read_sheet_table(
    content: bytes, settlement: str
) -> tuple[str, list[Listing], str] | None:
    """(settlement in the title, listings, note beside the table) of a sheet.

    The sheet named for the settlement: its name above a header row of
    weekdays (a day may span several columns), the streets below. ``None``
    unless every cell of the sheet is accounted for.
    """
    try:
        read = _sheet_cells(content, settlement)
    except (zipfile.BadZipFile, KeyError, IndexError, ElementTree.ParseError) as error:
        raise ValueError(f"unreadable spreadsheet: {error}") from error
    if read is None:
        return None
    cells, merged = read

    def day_of(text: str) -> int | None:
        # ("Hétfői" heads Jászkisér's two Monday columns.)
        word = text.strip().casefold().removesuffix("i")
        return _DAYS.index(word) if word in _DAYS else None

    headers = sorted({row for (row, _c), text in cells.items() if day_of(text) == 0})
    if len(headers) != 1:
        return None
    header = headers[0]
    days: dict[int, int] = {}
    for (row, column), text in cells.items():
        if row != header:
            continue
        day = day_of(text)
        if day is None:
            continue
        for under in range(column, merged.get((row, column), column) + 1):
            days[under] = day
    titles: list[str] = []
    listings: list[Listing] = []
    notes: list[str] = []
    for (row, column), text in sorted(cells.items()):
        # Beside the table only the note on the other rounds may stand.
        if column not in days and len(text) > 60 and "gyűjtés" in text:
            notes.append(text)
        elif row < header:
            titles.append(text)
        elif column not in days:
            return None
        elif row > header:
            listing = _route(text, days[column])
            if listing is None:
                return None
            listings.append(listing)
    wanted = [t for t in titles if t.casefold() == settlement.casefold()]
    title = wanted[0] if wanted else " / ".join(titles)
    if not listings:
        return None
    return title, listings, "\n".join(notes)
