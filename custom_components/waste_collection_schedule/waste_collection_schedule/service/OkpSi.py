"""OKP Rogaška Slatina: the yearly collection overview of odvoz.okp.si.

``https://odvoz.okp.si/iskalnik/pregledOdvoza?leto=<year>&tipObjekta=<type>&skupina=<group>``
renders one collection group (regular waste, bio waste, glass/paper of one area)
as twelve month grids whose day cells are painted in the colour of the round
collected that week (two rounds on one day are a two-colour gradient), a legend
naming each colour, and, per weekday, the settlements and streets collected on
it (a settlement split over several days lists its house numbers as
``del*: H. ŠT.: 19-20A, 21-25``).

The painted days already include the utility's holiday moves: a week is painted
on its five collection days, so a weekday holiday is left white and the days
after it (up to Saturday) are painted instead. The household's weekday is the
k-th slot of the week, so its date is the k-th painted day of that week.
"""

from __future__ import annotations

import datetime
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from lxml import html

from waste_collection_schedule import recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.response_shape import ResponseShapeError, source_name

if TYPE_CHECKING:
    from curl_cffi.requests import Response

    from waste_collection_schedule.base_source import BaseSource

OVERVIEW_URL = "https://odvoz.okp.si/iskalnik/pregledOdvoza"

_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
_YEAR = re.compile(r"Koledar za leto:\s*(\d{4})")
_RANGES = re.compile(r"H\.\s*ŠT\.\s*:\s*(.+)$")


@dataclass
class Entry:
    """One settlement or street listed under a weekday."""

    weekday: int
    municipality: str
    name: str
    ranges: str | None = None


@dataclass
class OverviewPage:
    """One parsed ``pregledOdvoza`` page."""

    title: str
    year: int | None
    painted: dict[datetime.date, list[str]] = field(default_factory=dict)
    entries: list[Entry] = field(default_factory=list)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(
        re.findall(
            r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c))
        )
    )


def _text(element: Any) -> str:
    return " ".join(" ".join(element.itertext()).split()) if element is not None else ""


def _all(element: Any, *steps: str) -> list[Any]:
    """The descendants matching ``steps``, each a ``tag.class.class`` selector.

    The pages are megabytes of day cells, on which lxml's own search is several
    times faster than CSS selectors in BeautifulSoup.
    """
    path = "."
    for step in steps:
        tag, *classes = step.split(".")
        path += f"//{tag or '*'}" + "".join(
            f"[contains(concat(' ', normalize-space(@class), ' '), ' {name} ')]"
            for name in classes
        )
    return element.xpath(path)


def _first(element: Any, *steps: str) -> Any:
    return next(iter(_all(element, *steps)), None)


class OverviewParser:
    """Parse one ``pregledOdvoza`` page into an :class:`OverviewPage`.

    A year the utility has not published yet is rendered as the same page with
    no painted day; it parses to a page with an empty ``painted`` map rather than
    an error. A page without the year heading or the weekday columns is not the
    overview (an interstitial, an error page) and raises.
    """

    def __call__(
        self, response: Response, source: BaseSource | None = None
    ) -> list[OverviewPage]:
        # A blank or non-HTML answer must reach the check below, not fail here.
        root = html.document_fromstring(
            response.text.strip() or "<html/>",
            parser=html.HTMLParser(remove_comments=True),
        )
        heading = _YEAR.search(_text(root))
        columns = root.xpath("//div[contains(@class, 'idOdvozCol')]")
        if heading is None or not columns:
            raise ResponseShapeError(
                source_name(source),
                "OKP overview: no 'Koledar za leto' heading or weekday columns",
            )
        year = int(heading.group(1))
        title = _text(_first(root, ".card-title"))

        legend: dict[str, str] = {}
        for item in _all(root, "div.col-md-3.col-sm-4"):
            swatch = item.find(".//div[@style]")
            colour = _COLOUR.search(swatch.get("style")) if swatch is not None else None
            label = _text(_first(item, "span"))
            if colour and label:
                legend[colour.group(0).lower()] = label

        page = OverviewPage(title=title, year=year)
        months = _all(root, "div.border.p-2")
        if len(months) != 12:
            raise ResponseShapeError(
                source_name(source), f"OKP overview: {len(months)} month grids, not 12"
            )
        for month, grid in enumerate(months, start=1):
            for cell in _all(grid, "div.tedenVrstica", "div.calendar-day"):
                day = _text(cell)
                if not day.isdigit():
                    continue
                colours = _COLOUR.findall(cell.get("style", ""))
                labels = [
                    legend[c.lower()]
                    for c in dict.fromkeys(colours)
                    if c.lower() in legend
                ]
                if labels:
                    page.painted[datetime.date(year, month, int(day))] = labels

        for column in columns:
            weekday = recurrence.weekday(_text(_first(column, ".card-title")), "sl")
            if weekday is None:
                continue
            for card in _all(column, ".card"):
                parent = (card.getparent().get("class") or "").split()
                # "card-boy" is how the site spells it on some pages.
                if not {"card-boy", "card-body"}.intersection(parent):
                    continue
                municipality = _text(_first(card, ".card-header", "strong"))
                for item in _all(card, ".mb-2"):
                    name = _text(_first(item, "strong.toggle-hisne"))
                    if not name:
                        continue
                    note = _RANGES.search(_text(_first(item, "small")))
                    page.entries.append(
                        Entry(
                            weekday, municipality, name, note.group(1) if note else None
                        )
                    )
        if not page.entries:
            raise ResponseShapeError(
                source_name(source), "OKP overview: no settlements listed"
            )
        return [page]


def _house(token: str) -> tuple[int, str]:
    match = re.fullmatch(r"(\d+)\s*([A-ZČŠŽ]?)", token.strip().upper())
    if not match:
        raise ValueError(token)
    return int(match.group(1)), match.group(2)


def in_ranges(ranges: str, house_number: str) -> bool:
    """True if ``house_number`` lies in a ``19-20A, 21-25, 8A-8A`` list."""
    number = _house(house_number)
    for part in ranges.split(","):
        low, _, high = part.strip().partition("-")
        try:
            if _house(low) <= number <= _house(high or low):
                return True
        except ValueError:
            continue
    return False


def _pick_entry(
    page: OverviewPage, settlement: str, municipality: str, house_number: str | None
) -> Entry | None:
    wanted, area = _norm(settlement), _norm(municipality)
    candidates = [
        e
        for e in page.entries
        if _norm(e.municipality) == area and _norm(e.name) == wanted
    ]
    if not candidates:
        candidates = [
            e
            for e in page.entries
            if _norm(e.municipality) == area and _norm(e.name).startswith(wanted + " ")
        ]
    if not candidates:
        return None
    ranged = [e for e in candidates if e.ranges]
    whole = [e for e in candidates if not e.ranges]
    if house_number:
        for entry in ranged:
            if in_ranges(entry.ranges or "", house_number):
                return entry
        return whole[0] if whole else None
    if ranged:
        raise SourceArgumentRequired(
            "house_number",
            f"'{settlement}' is collected on several days depending on the house number",
        )
    return whole[0]


def _week(day: datetime.date) -> datetime.date:
    return day - datetime.timedelta(days=day.weekday())


class SelectHousehold:
    """Turn parsed overview pages into ``(date, label)`` rows for one household.

    Pages of the same collection group (its title) are joined across years, so
    the week spanning New Year is read whole. A week only partly covered by the
    fetched years is aligned from the side that is present: the first week of the
    earliest year from its end, the last week of the latest year from its start.
    """

    def __init__(
        self,
        settlement: str = "street",
        municipality: str = "municipality",
        house_number: str = "house_number",
    ):
        self.settlement = settlement
        self.municipality = municipality
        self.house_number = house_number

    def __call__(
        self, pages: Iterable[OverviewPage], source: BaseSource | None = None
    ) -> Iterator[tuple[datetime.date, str]]:
        if source is None:
            raise ValueError("SelectHousehold requires a source")
        settlement = str(source.params[self.settlement] or "").strip()
        municipality = str(source.params[self.municipality] or "").strip()
        house_number = source.params.get(self.house_number)
        house_number = str(house_number).strip() if house_number else None

        groups: dict[str, list[OverviewPage]] = defaultdict(list)
        for page in pages:
            groups[page.title].append(page)

        found = False
        for group in groups.values():
            listing = next((p for p in group if p.entries), group[0])
            entry = _pick_entry(listing, settlement, municipality, house_number)
            if entry is None:
                continue
            found = True
            years = {p.year for p in group if p.year}
            first, last = min(years), max(years)
            by_label: dict[str, dict[datetime.date, list[datetime.date]]] = defaultdict(
                lambda: defaultdict(list)
            )
            for page in group:
                for day, labels in page.painted.items():
                    for label in labels:
                        by_label[label][_week(day)].append(day)
            for label, weeks in by_label.items():
                for monday, days in weeks.items():
                    days.sort()
                    sunday = monday + datetime.timedelta(days=6)
                    if monday.year < first:
                        # first week of the earliest year: slots fill from Friday
                        index = entry.weekday - (5 - len(days))
                    elif sunday.year > last and monday.year == last:
                        index = entry.weekday
                    elif len(days) == 5:
                        index = entry.weekday
                    else:
                        # a week the utility painted on fewer days (a
                        # sacrificed holiday never happens to leave fewer
                        # than five): fall back to the weekday itself
                        same = [d for d in days if d.weekday() == entry.weekday]
                        if same:
                            yield same[0], label
                        continue
                    if 0 <= index < len(days):
                        yield days[index], label

        if not found:
            names = sorted(
                {
                    e.name
                    for g in groups.values()
                    for p in g
                    for e in p.entries
                    if _norm(e.municipality) == _norm(municipality)
                }
            )
            if not names:
                municipalities = sorted(
                    {
                        e.municipality
                        for g in groups.values()
                        for p in g
                        for e in p.entries
                    }
                )
                raise SourceArgumentRequiredWithSuggestions(
                    "municipality", "unknown municipality", municipalities
                )
            raise SourceArgumentNotFoundWithSuggestions("street", settlement, names)


# Glass and paper are published per area; regular and bio waste once for all.
GROUP_REGULAR = 1
GROUP_BIO = 3
GLASS_PAPER_GROUP = {
    "rogaska slatina": 4,
    "smarje pri jelsah": 5,
    "podcetrtek": 6,
    "rogatec": 6,
    "kozje": 7,
    "bistrica ob sotli": 7,
}


def groups_for(municipality: str) -> list[int]:
    """The ``skupina`` pages a household in ``municipality`` appears on."""
    area = GLASS_PAPER_GROUP.get(_norm(municipality))
    if area is None:
        raise SourceArgumentNotFoundWithSuggestions(
            "municipality",
            municipality,
            [
                "Rogaška Slatina",
                "Šmarje pri Jelšah",
                "Podčetrtek",
                "Rogatec",
                "Kozje",
                "Bistrica ob Sotli",
            ],
        )
    return [GROUP_REGULAR, GROUP_BIO, area]


def overview_targets(source: BaseSource, _context: Any = None) -> list[tuple[int, int]]:
    """(year, group) pairs: this year, plus next year from December."""
    today = datetime.date.today()
    years = [today.year] + ([today.year + 1] if today.month == 12 else [])
    groups = groups_for(str(source.params.get("municipality") or ""))
    return [(year, group) for year in years for group in groups]


def is_interstitial(response: Response) -> bool:
    """The host's bot check answers some requests with a self-reloading page."""
    return "Koledar za leto" not in response.text
