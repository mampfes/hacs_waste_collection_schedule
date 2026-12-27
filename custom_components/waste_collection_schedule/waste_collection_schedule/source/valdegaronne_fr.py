"""Waste collection schedules for Val de Garonne Agglomération (Marmande).

The agglomeration publishes one two-page PDF per year. The first page is a
calendar with a column of days per month, in which every other week is painted
in the "semaines bleues" colour (the others are the "semaines blanches"). The
second page is a table giving, per municipality (or part of one), the weekdays
of the grey and the yellow bin, weekly or in blue or white weeks only.

Public holidays are collected except those the calendar names, and the table
page announces the Saturday that makes up for a skipped one.
"""

import datetime
import html
import re
from collections.abc import Iterable
from typing import ClassVar, NamedTuple, final
from urllib.parse import urljoin

from waste_collection_schedule import (
    lookups,
    parsers,
    preprocessors,
    recurrence,
    response_shape,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.transformers import ICSTransformer

_PAGE_URL = "https://valdegaronne.fr/80-collecte-des-dechets.htm"
_PDF_LINK_RE = re.compile(
    r'href="([^"]*path=Calendrier-de-collecte[^"]*?(20\d{2})\.pdf)"', re.IGNORECASE
)

_GREY = "Bac gris"
_YELLOW = "Bac jaune"
_BLUE = "bleues"
_WHITE = "blanches"

_WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_INITIALS = "LMMJVSD"

_SKIPPED_RE = re.compile(r"collectés SAUF (.+)", re.IGNORECASE)
_DAY_MONTH_RE = re.compile(r"\b(\d{1,2})(?:\s*er)?\s+([^\W\d_]+)")
_CATCH_UP_RE = re.compile(
    r"le samedi (\d{1,2})(?:\s*er)?\s+([^\W\d_]+)\s+(20\d{2})", re.IGNORECASE
)


class _Round(NamedTuple):
    weekdays: tuple[int, ...]
    week: str | None  # _BLUE, _WHITE or None for every week


def _pdf_urls(response, *_, **__) -> list[str]:
    """The calendar PDF of every year from the current one on, oldest first."""
    links = {
        int(year): urljoin(_PAGE_URL, html.unescape(href))
        for href, year in _PDF_LINK_RE.findall(response.text)
    }
    if not links:
        raise ValueError(
            f"no collection calendar PDF linked on {_PAGE_URL}, the page may have changed"
        )
    this_year = datetime.date.today().year
    years = [y for y in links if y >= this_year] or [max(links)]
    return [links[y] for y in sorted(years)]


def _expect(condition: bool, source: BaseSource, detail: str) -> None:
    response_shape.expect(
        condition, source_name=response_shape.source_name(source), detail=detail
    )


def _group_rows(words: list, tolerance: float) -> list[list]:
    """Words grouped into printed rows, top to bottom."""
    rows: list[list] = []
    for word in sorted(words, key=lambda w: -w.y):
        if rows and rows[-1][-1].y - word.y <= tolerance:
            rows[-1].append(word)
        else:
            rows.append([word])
    return rows


def _join(words: list) -> str:
    return " ".join(
        word.text
        for row in _group_rows(words, 2.0)
        for word in sorted(row, key=lambda w: w.x)
    )


def _read_round(text: str, source: BaseSource) -> _Round:
    lowered = text.lower()
    weekdays = tuple(
        index
        for index, name in enumerate(_WEEKDAYS)
        if re.search(rf"\b{name}s?\b", lowered)
    )
    week = next((w for w in (_BLUE, _WHITE) if w in lowered), None)
    _expect(
        bool(weekdays) and (week is not None or lowered.startswith("tous les")),
        source,
        f"unreadable collection days {text!r} in the calendar PDF",
    )
    return _Round(weekdays, week)


def _read_table(layout, source: BaseSource) -> dict[str, dict[str, _Round]]:
    """``{municipality: {bin: round}}`` from the table page.

    The page holds two tables side by side, each with a name column, a grey bin
    column and a yellow bin column, located by their headings.
    """
    headings = sorted(
        (line.x, line.y, line.page)
        for line in layout.lines
        if line.text.upper().startswith("COLLECTE DU BAC")
    )
    _expect(len(headings) == 4, source, "collection day table headings not found")
    page, header_y = headings[0][2], headings[0][1]
    grey_left, yellow_left, grey_right, yellow_right = (h[0] for h in headings)
    width = yellow_left - grey_left
    words = [w for w in layout.words if w.page == page and w.y < header_y - 5]

    table: dict[str, dict[str, _Round]] = {}
    for name_start, grey, yellow in (
        (float("-inf"), grey_left, yellow_left),
        (yellow_left + width / 2, grey_right, yellow_right),
    ):
        name_words = [
            w
            for w in words
            if name_start <= w.x < grey - width / 2 and w.text.isupper()
        ]
        # A long name is printed on two lines, closer together than two rows.
        names = _group_rows(name_words, width * 0.13)
        centres = [(row[0].y + row[-1].y) / 2 for row in names]
        _expect(bool(names), source, "no municipality names in the PDF table")

        cells: dict[tuple[int, str], list] = {}
        for label, column in ((_GREY, grey), (_YELLOW, yellow)):
            for word in words:
                if abs(word.x - column) >= width / 2:
                    continue
                nearest = min(range(len(names)), key=lambda i: abs(centres[i] - word.y))
                if abs(centres[nearest] - word.y) <= width * 0.15:
                    cells.setdefault((nearest, label), []).append(word)

        for index, row in enumerate(names):
            table[_join(row)] = {
                label: _read_round(_join(cells.get((index, label), [])), source)
                for label in (_GREY, _YELLOW)
            }
    return table


def _is_week_colour(color) -> bool:
    """The cyan or teal fill of a blue week (holidays and Sundays are green)."""
    if not color or len(color) != 4:
        return False
    cyan, magenta, yellow, black = color
    return cyan > 0.4 and magenta < 0.3 and yellow < 0.5 and black < 0.2


def _read_calendar(
    layout, source: BaseSource
) -> tuple[list[datetime.date], set[datetime.date]]:
    """Every day of the calendar's year and the Mondays of its blue weeks."""
    title = next((line for line in layout.lines if "CALENDRIER DE" in line.text), None)
    match = re.search(r"20\d{2}", title.text) if title else None
    _expect(match is not None, source, "calendar title with its year not found")
    assert title is not None and match is not None
    year = int(match.group(0))
    words = [w for w in layout.words if w.page == title.page]

    # A day row is printed as "<day number> <weekday initial>".
    days = [
        (number, initial.text)
        for number in words
        if re.fullmatch(r"\d{2}", number.text)
        for initial in words
        if re.fullmatch(f"[{_INITIALS}]", initial.text)
        and 0 < initial.x - number.x < 15
        and abs(initial.y - number.y) < 2
    ]
    columns: list[list] = []
    for day in sorted(days, key=lambda d: d[0].x):
        if columns and day[0].x - columns[-1][-1][0].x < 20:
            columns[-1].append(day)
        else:
            columns.append([day])
    _expect(len(columns) == 12, source, f"{len(columns)} month columns, expected 12")

    column_step = (columns[-1][0][0].x - columns[0][0][0].x) / 11
    fills = [
        v
        for v in layout.vectors
        if v.page == title.page
        and v.x1 - v.x0 > column_step * 0.8
        and _is_week_colour(v.fill_color)
    ]

    dates: list[datetime.date] = []
    blue: set[datetime.date] = set()
    for month, column in enumerate(columns, start=1):
        for number, initial in column:
            date = datetime.date(year, month, int(number.text))
            _expect(
                initial == _INITIALS[date.weekday()],
                source,
                f"weekday mismatch for {date.isoformat()} in the calendar PDF",
            )
            dates.append(date)
            # Sundays are painted over, and a week's fill can reach into the
            # Sunday below it, so only the other days tell the week's colour.
            if date.weekday() < 6 and any(
                v.x0 <= number.x <= v.x1 and v.y0 <= number.y <= v.y1 for v in fills
            ):
                blue.add(date - datetime.timedelta(days=date.weekday()))
    _expect(
        len(set(dates)) >= 365 and 20 <= len(blue) <= 33,
        source,
        f"calendar PDF yielded {len(set(dates))} days and {len(blue)} blue weeks",
    )
    return dates, blue


def _month_day(year: int, day: str, month: str) -> datetime.date | None:
    number = recurrence.month(month.lower())
    return datetime.date(year, number, int(day)) if number else None


def _holidays(
    layout, year: int, source: BaseSource
) -> tuple[set[datetime.date], set[datetime.date]]:
    """The holidays without collection and the announced catch-up Saturdays."""
    sentence = next(
        (m for line in layout.lines if (m := _SKIPPED_RE.search(line.text))), None
    )
    _expect(sentence is not None, source, "public holiday rule not found in the PDF")
    assert sentence is not None
    skipped = {
        date
        for day, month in _DAY_MONTH_RE.findall(sentence.group(1))
        if (date := _month_day(year, day, month))
    }
    _expect(bool(skipped), source, "unreadable public holiday rule in the PDF")

    catch_ups = set()
    if any("rattrapage de la collecte" in line.text for line in layout.lines):
        for line in layout.lines:
            for day, month, catch_up_year in _CATCH_UP_RE.findall(line.text):
                if date := _month_day(int(catch_up_year), day, month):
                    catch_ups.add(date)
    return skipped, catch_ups


def _collections(
    records: list, source: BaseSource | None = None
) -> Iterable[tuple[datetime.date, str]]:
    """Expand the municipality's weekdays over each year's calendar."""
    assert source is not None
    for layout in records:
        rounds = lookups.resolve(
            _read_table(layout, source),
            source.params["municipality"],
            argument="municipality",
            normalize=lookups.normalize_loose,
        )
        dates, blue = _read_calendar(layout, source)
        skipped, catch_ups = _holidays(layout, dates[0].year, source)

        for date in dates:
            monday = date - datetime.timedelta(days=date.weekday())
            week = _BLUE if monday in blue else _WHITE
            for label, round_ in rounds.items():
                if date.weekday() not in round_.weekdays or round_.week not in (
                    None,
                    week,
                ):
                    continue
                if date not in skipped:
                    yield date, label
                    continue
                for catch_up in catch_ups:
                    if 0 < (catch_up - date).days < 7:
                        yield catch_up, label


@final
class Source(BaseSource):
    TITLE = "Val de Garonne Agglomération"
    DESCRIPTION = "Source for Val de Garonne Agglomération (Marmande), France."
    URL = "https://valdegaronne.fr"
    COUNTRY = "fr"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]

    TEST_CASES: ClassVar[dict] = {
        "Marcellus": {"municipality": "Marcellus"},
        "Marmande centre-ville": {"municipality": "Marmande Centre-Ville"},
    }

    PARAMS = (municipality(),)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter your municipality as listed in the table of the collection "
            "calendar (https://valdegaronne.fr/80-collecte-des-dechets.htm). Some "
            "are split, e.g. 'Marmande Centre-Ville' or 'Tonneins Extérieur'."
        ),
        "fr": (
            "Saisissez votre commune telle qu'elle figure dans le tableau du "
            "calendrier de collecte "
            "(https://valdegaronne.fr/80-collecte-des-dechets.htm). Certaines sont "
            "divisées, comme « Marmande Centre-Ville » ou « Tonneins "
            "Extérieur »."
        ),
        "de": (
            "Gib deine Gemeinde so ein, wie sie in der Tabelle des Abfallkalenders "
            "steht (https://valdegaronne.fr/80-collecte-des-dechets.htm). Manche "
            "sind unterteilt, z. B. 'Marmande Centre-Ville' oder 'Tonneins "
            "Extérieur'."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_PAGE_URL, raise_for_status=True, pick=_pdf_urls),
        targets=lambda source, urls: urls,
    )
    parse = parsers.EachResponse(parsers.PdfWordLayoutParser(min_words=300))
    preprocess = preprocessors.Compose(
        _collections, preprocessors.Deduplicate(), preprocessors.SortRows()
    )
    transform = ICSTransformer(
        type_value_map={_GREY: wt.GENERAL_WASTE, _YELLOW: wt.RECYCLABLES}
    )
