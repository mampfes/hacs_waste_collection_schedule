"""Street lists published apart from the calendar, one column per weekday.

NHSZ Tisza links a ruled table beside a town's calendar ("Utcajegyzék a
kommunális hulladék begyűjtéséhez"): the settlement's name, a header row of
weekdays (a day may span several columns) and the street names under them.
Some tables add a house-number column ("Szakasz") beside the names.

:func:`read_day_table` reads such a PDF by its ruled cells. It is all or
nothing: a word it cannot place in a cell, a page without a header or two
headers that disagree give ``None``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from itertools import pairwise
from typing import NamedTuple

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
    """

    name: str
    weekday: int | None
    numbers: str | None = None
    partial: bool = False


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
