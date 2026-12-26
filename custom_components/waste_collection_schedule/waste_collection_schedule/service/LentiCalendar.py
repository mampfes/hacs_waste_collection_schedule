"""Reader for the year calendar of Lenti Hulladékkezelő Kft. (lentihuke.hu).

The site's ``naptarmutat.php`` answers a settlement and a year with twelve
month grids, a table per month with a column per weekday (Monday first). A
collection day carries the waste type as the CSS class of its day cell, two
types on one day joined into one class::

    <div class="honap"><span>Január</span><table>
      <tr><th>Hé</th><th>Ke</th>...</tr>
      <tr><td></td>...<td class="kommu" title="Kommunális hulladék szállítás">1</td>
          <td>2</td>...</tr>
      <tr>...<td class="papir-fem-kommu" title="...">26</td>...</tr>

The classes are :data:`MIXED` ("kommu"), :data:`SELECTIVE` ("papir-fem"),
:data:`ORGANIC` ("bio") and :data:`BULKY` ("lomi"), as the legend on the
calendar page names them; "papir-fem-kommu" and "bio-kommu" are two
collections on one day.

The answer does not print its year, and the posted form is not part of the
response. The source therefore repeats the year in the query string of the
request (``naptarmutat.php?datumvalaszt=2027``, ignored by the server), and
the reader takes it from the response URL. The weekday column of every day
must then fit that year, which catches an answer for another year.

:class:`LentiCalendarParser` returns ``(date, label)`` rows for an
``ICSTransformer``; this module issues no requests.
"""

from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from waste_collection_schedule import recurrence
from waste_collection_schedule.parsers import Parser

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

MIXED = "kommu"
SELECTIVE = "papir-fem"
ORGANIC = "bio"
BULKY = "lomi"
# The form field (and query parameter) holding the year.
YEAR_FIELD = "datumvalaszt"
_MARKERS = (SELECTIVE, MIXED, ORGANIC, BULKY)

# (month, day, weekday column, CSS class of the cell)
_Cell = tuple[int, int, int, str]


def _labels(css_class: str) -> list[str]:
    """Split a day cell's class into its markers: "bio-kommu" -> bio, kommu.

    A class that is not made up of known markers is returned whole, so a new
    waste type shows up under its own name instead of being dropped.
    """
    rest = f"-{css_class}-"
    found = []
    for marker in _MARKERS:
        if f"-{marker}-" in rest:
            found.append(marker)
            rest = rest.replace(f"-{marker}-", "-", 1)
    return found if not rest.strip("-") else [css_class]


def _cells(markup: str) -> list[_Cell]:
    cells: list[_Cell] = []
    for block in BeautifulSoup(markup, "html.parser").select("div.honap"):
        title = block.find("span")
        month = recurrence.month(title.get_text(strip=True), "hu") if title else None
        if month is None:
            raise ValueError("a month grid of the calendar names no month")
        for row in block.select("tr"):
            for column, cell in enumerate(row.find_all("td", recursive=False)):
                text = cell.get_text(strip=True)
                if text.isdigit():
                    css_class = " ".join(cell.get("class") or [])
                    cells.append((month, int(text), column, css_class))
    return cells


def _fits(cells: list[_Cell], year: int) -> bool:
    for month, day, column, _css_class in cells:
        try:
            if datetime.date(year, month, day).weekday() != column:
                return False
        except ValueError:
            return False
    return True


def _year(url: str, cells: list[_Cell]) -> int:
    """The year the request asked for, checked against the grid's weekdays."""
    asked = parse_qs(urlsplit(url).query).get(YEAR_FIELD, [""])[0]
    if not asked.isdigit():
        raise ValueError(f"the calendar request names no year: {url}")
    if not _fits(cells, int(asked)):
        raise ValueError(f"the calendar grid is not the calendar of {asked}")
    return int(asked)


class LentiCalendarParser(Parser["list[tuple[datetime.date, str]]"]):
    """Decode ``naptarmutat.php`` answers into ``(date, label)`` rows.

    Accepts one response or a list of responses (one per year), each requested
    with the year in the :data:`YEAR_FIELD` query parameter. Labels are
    :data:`MIXED`, :data:`SELECTIVE`, :data:`ORGANIC` and :data:`BULKY`. A
    response without month grids raises ``ValueError`` (the page changed); a
    settlement without marked days yields no rows.
    """

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[tuple[datetime.date, str]]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        rows: list[tuple[datetime.date, str]] = []
        for item in responses:
            cells = _cells(item.text)
            if not cells:
                raise ValueError("no month grid in the calendar answer")
            year = _year(str(item.url), cells)
            for month, day, _column, css_class in cells:
                for label in _labels(css_class) if css_class else ():
                    rows.append((datetime.date(year, month, day), label))
        return rows
