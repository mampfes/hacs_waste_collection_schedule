"""Kreisstadt Neunkirchen (Saar), Germany.

The city publishes one "Abfuhrkalender" PDF per year, linked from a stable
page. It holds a street directory and a day-per-row calendar for the whole
year. The directory gives every street a letter (residual and organic waste
group) and two round numbers (recyclables, paper). In the calendar a day prints
the letters that are due beside a grey (residual) or green (organic) bin, and
the round numbers inside yellow (recyclables) and blue (paper) bins.
"""

import datetime
import re
from collections.abc import Iterable, Sequence
from typing import ClassVar, final

from waste_collection_schedule import parsers, response_shape, retrievers, tls
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = "https://www.neunkirchen.de/abfuhrkalender"
_PDF_PATTERN = r"Abfuhr-?Kalender_(20\d\d)_A4\.pdf"

# Bin pictograms by their CMYK fill.
_BINS = {
    "Restabfall": (0.0, 0.0, 0.0, 0.7),
    "Biogut": (0.6, 0.0, 1.0, 0.0),
    "Wertstoffe": (0.0, 0.1, 1.0, 0.0),
    "Papier": (1.0, 0.3, 0.0, 0.0),
}
_WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
_YEAR_RE = re.compile(r"^Abfuhrkalender (20\d\d)$")
# A directory row: "Adlerstraße F 2 6" (group, recyclables round, paper round).
_STREET_RE = re.compile(r"^(.+?) ([A-N]) ([1-6]) ([1-6])$")
# A day of the calendar: "7 Mo". The same day of two neighbouring months can be
# one run of text, "7 Mo 7 Do", starting in the left month.
_DAY_RE = re.compile(
    r"^(\d{1,2}) (Mo|Di|Mi|Do|Fr|Sa|So)(?: \1 (Mo|Di|Mi|Do|Fr|Sa|So))?$"
)
# The groups due on a day: "A B C", possibly in two runs (black and red).
_GROUPS_RE = re.compile(r"^[A-N](?: ?[A-N])*$")
_ROUND_RE = re.compile(r"^[1-6]$")

# The PDF pages hold a whole spread, of which only the page area is shown.
_PAGE_WIDTH = 842
_PAGE_HEIGHT = 596


def _fold(name: str) -> str:
    text = name.casefold().replace("strasse", "str")
    return re.sub(r"[\W_]", "", text)


def _expect(ok: bool, detail: str, raw) -> None:
    response_shape.expect(ok, source_name="neunkirchen_de", detail=detail, raw=raw)


def _day_labels(words: Sequence) -> list[tuple[float, float, int, tuple]]:
    """Each run of day labels on a page as (x, y, day, weekdays left to right)."""
    labels = [
        (w.x, w.y, int(m.group(1)), m.group(2, 3))
        for w in words
        if (m := _DAY_RE.match(w.text))
    ]
    # Now and then number and weekday are two runs ("31", "Fr").
    labels += [
        (number.x, number.y, int(number.text), (weekday.text,))
        for weekday in words
        if weekday.text in _WEEKDAYS
        for number in words
        if number.text.isdigit()
        and abs(number.y - weekday.y) < 3
        and 0 < weekday.x - number.x < 20
    ]
    return labels


def _calendar(
    fragments: Sequence, vectors: Sequence, year: int
) -> Iterable[tuple[datetime.date, str, str]]:
    """Every printed (date, bin, group letter or round number) of one year.

    Each calendar page holds six month columns with one row per day.
    """
    month = 0
    days: set[datetime.date] = set()
    for page in sorted({f.page for f in fragments}):
        words = [f for f in fragments if f.page == page]
        labels = _day_labels(words)
        if not labels:
            continue
        # Month columns, told apart by the position of their day numbers.
        columns: list[float] = []
        for x in sorted(label[0] for label in labels):
            if not columns or x - columns[-1] > 50:
                columns.append(x)
        _expect(
            len(columns) == 6,
            "expected six month columns on a calendar page",
            columns,
        )
        bins = []
        for vector in vectors:
            width, height = vector.x1 - vector.x0, vector.y1 - vector.y0
            if vector.page != page or not (7 < width < 10 and 10 < height < 14):
                continue
            fill = vector.fill_color or ()
            for label, color in _BINS.items():
                if len(fill) == 4 and all(
                    abs(a - b) < 0.1 for a, b in zip(fill, color, strict=True)
                ):
                    bins.append((label, vector))

        printed = []
        for x, y, number, weekdays in labels:
            first = max(i for i, start in enumerate(columns) if x >= start - 5)
            for column, weekday in enumerate(weekdays, first):
                if weekday:
                    printed.append((column, number, weekday, y))

        for column, number, weekday, y in printed:
            date = datetime.date(year, month + column + 1, number)
            _expect(
                _WEEKDAYS[date.weekday()] == weekday,
                "printed weekday does not match the date",
                (date.isoformat(), weekday),
            )
            days.add(date)
            left, right = columns[column] + 20, columns[column] + 110
            row = [w for w in words if left < w.x < right and abs(w.y - y) < 5]
            letters = [
                letter
                for w in row
                if _GROUPS_RE.match(w.text)
                for letter in w.text.replace(" ", "")
            ]
            # Text starts on its baseline, a little below the middle of a row.
            cell = [
                (label, v)
                for label, v in bins
                if left < (v.x0 + v.x1) / 2 < right
                and abs((v.y0 + v.y1) / 2 - y - 2) < 7
            ]
            # A set: some pictograms are drawn twice on top of each other.
            weekly = sorted(
                {label for label, _ in cell if label in ("Restabfall", "Biogut")}
            )
            # A bin without letters is left over in the artwork where the day's
            # groups were moved away (24 and 31 December 2027); letters always
            # need exactly one bin.
            _expect(
                not letters or len(weekly) == 1,
                "group letters without a single grey or green bin",
                (date.isoformat(), letters, weekly),
            )
            for label in weekly:
                for letter in letters:
                    yield date, label, letter

            for label, v in cell:
                if label in weekly:
                    continue
                inside = {w.text for w in row if v.x0 < w.x < v.x1}
                _expect(
                    len(inside) == 1 and bool(_ROUND_RE.match(min(inside))),
                    "yellow or blue bin without a round number",
                    (date.isoformat(), label, sorted(inside)),
                )
                yield date, label, inside.pop()
        month += 6
    _expect(
        month == 12 and len(days) == (datetime.date(year, 12, 31).timetuple().tm_yday),
        "the calendar does not cover a whole year",
        (year, month, len(days)),
    )


def _collections(layout, source) -> Iterable[tuple[datetime.date, str]]:
    """The collections of the configured street in one year's calendar."""
    wanted = source.params["street"]
    fragments = [
        f
        for f in layout.fragments
        if 0 <= f.x <= _PAGE_WIDTH and 0 <= f.y <= _PAGE_HEIGHT
    ]
    year = next(
        (int(m.group(1)) for f in fragments if (m := _YEAR_RE.match(f.text))), None
    )
    streets = {
        m.group(1): (m.group(2), m.group(3), m.group(4))
        for f in fragments
        if (m := _STREET_RE.match(f.text))
    }
    _expect(
        year is not None and len(streets) > 300,
        "calendar year or street directory not found",
        (year, len(streets)),
    )
    if year is None:
        return
    name = next((n for n in streets if _fold(n) == _fold(wanted)), None)
    if name is None:
        raise SourceArgumentNotFoundWithSuggestions("street", wanted, sorted(streets))
    group, recyclables, paper = streets[name]
    own = {
        "Restabfall": group,
        "Biogut": group,
        "Wertstoffe": recyclables,
        "Papier": paper,
    }
    for date, label, key in _calendar(fragments, layout.vectors, year):
        if own[label] == key:
            yield date, label


@final
class Source(BaseSource):
    TITLE = "Kreisstadt Neunkirchen (Saar)"
    DESCRIPTION = "Source for waste collection in Neunkirchen, Saarland, Germany."
    URL = "https://www.neunkirchen.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Oberer Markt": {"street": "Oberer Markt"},
        "Bahnhofstraße": {"street": "Bahnhofstr."},
    }

    PARAMS = (street(),)

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.PAPER,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street as listed in the street directory of the calendar "
            "PDF on https://www.neunkirchen.de/abfuhrkalender. Where the directory "
            "splits a street by house numbers, include them, e.g. "
            "'Kuchenbergstr. 1-201'."
        ),
        "de": (
            "Gib deine Straße so an, wie sie im Straßenverzeichnis des "
            "Abfuhrkalenders (PDF) auf https://www.neunkirchen.de/abfuhrkalender "
            "steht. Ist eine Straße dort nach Hausnummern geteilt, gehören diese "
            "dazu, z. B. 'Kuchenbergstr. 1-201'."
        ),
    }

    # The host omits its intermediate certificate, hence ``tls.AIA``. This year's
    # and next year's calendar are both read once the latter is published.
    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _INDEX_URL, pick=retrievers.yearly_links(_PDF_PATTERN), verify=tls.AIA
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url, verify=tls.AIA),
    )
    # pypdf's text runs keep the numbers of adjacent bins apart, and each row
    # of the street directory in one piece.
    parse = parsers.EachResponse(
        parsers.PdfLayoutParser(min_fragments=500), then=_collections
    )
    transform = ICSTransformer(
        type_value_map={
            "Restabfall": wt.GENERAL_WASTE,
            "Biogut": wt.ORGANIC,
            "Wertstoffe": wt.RECYCLABLES,
            "Papier": wt.PAPER,
        }
    )
