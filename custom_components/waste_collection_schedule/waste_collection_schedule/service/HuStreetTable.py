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
:func:`read_mark_table` Dorog's table of day marks.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from itertools import pairwise
from typing import Any, NamedTuple

from waste_collection_schedule import parsers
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
