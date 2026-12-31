"""Suburban Waste Services, Minnesota, USA.

Suburban Waste publishes one yearly recycling calendar PDF, linked from its home
page. Every day of its month grids is painted: maroon or gray for the two
alternating recycling weeks, red for a holiday without collection and yellow for
the delayed days that follow it. Trash is collected every week on the service
day; a pick-up falling on or after a holiday moves one day later, which is
exactly the days painted red or yellow.
"""

import datetime
from collections.abc import Iterable
from typing import ClassVar, final

from waste_collection_schedule import config_params, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.service.PdfMarkerCalendar import (
    Marker,
    MarkerCalendarParser,
)
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://www.suburbanwastemn.com"

_MAROON = "Maroon"
_GRAY = "Gray"
_HOLIDAY = "Holiday"
_DELAYED = "Delayed"

_TRASH = "Trash"
_RECYCLING = "Recycling"

_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
_CELL = (11.0, 19.0)
_WEEK = datetime.timedelta(days=7)


def _sunday(day: datetime.date) -> datetime.date:
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def _schedule(
    rows: list[tuple[datetime.date, str]], source: BaseSource | None = None
) -> Iterable[tuple[datetime.date, str]]:
    """Weekly trash and, in the household's colour weeks, recycling."""
    params = source.params if source else {}
    offset = _DAYS.index(params.get("service_day") or "Monday") + 1
    colour = params.get("recycling_week")

    cells = dict(rows)
    first, last = min(cells), max(cells)
    if len(cells) != (last - first).days + 1:
        raise ValueError("The recycling calendar has unreadable days")

    weeks: dict[datetime.date, str] = {}
    for day, label in cells.items():
        if label in (_MAROON, _GRAY) and weeks.setdefault(_sunday(day), label) != label:
            raise ValueError("The recycling calendar mixes two colours in one week")
    other = {_MAROON: _GRAY, _GRAY: _MAROON}

    sunday = _sunday(first)
    while sunday <= last:
        day = sunday + datetime.timedelta(days=offset)
        if cells.get(day) in (_HOLIDAY, _DELAYED):
            day += datetime.timedelta(days=1)
        if day in cells:
            yield day, _TRASH
            # A week cut short by the start of the year can consist of holiday
            # cells only: its colour is the opposite of the following week's.
            week = weeks.get(sunday) or other.get(weeks.get(sunday + _WEEK, ""))
            if colour and week == colour:
                yield day, _RECYCLING
        sunday += _WEEK


@final
class Source(BaseSource):
    TITLE = "Suburban Waste Services (MN)"
    DESCRIPTION = (
        "Source for Suburban Waste Services trash and recycling collection "
        "in the southwest Twin Cities metro, Minnesota."
    )
    URL = _URL
    COUNTRY = "us"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]

    TEST_CASES: ClassVar[dict] = {
        "Monday, maroon week": {
            "service_day": "Monday",
            "recycling_week": _MAROON,
        },
        "Friday, gray week": {"service_day": "Friday", "recycling_week": _GRAY},
        "Wednesday, trash only": {"service_day": "Wednesday"},
    }

    PARAMS = (
        config_params.dropdown("service_day", _DAYS, label="Service day"),
        config_params.dropdown(
            "recycling_week",
            [_MAROON, _GRAY],
            label="Recycling week",
            optional=True,
        ),
    )

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Select your weekly service day and, if Suburban Waste collects your "
            "recycling, your recycling week (Maroon or Gray, as on the "
            "recycling calendar on suburbanwastemn.com). Leave the recycling "
            "week empty if your city uses another recycling hauler. Yard waste "
            "is not included."
        ),
    }

    retrieve = retrievers.PdfLinkRetriever(
        index_url=f"{_URL}/",
        pattern=r"(20\d{2})-Recycling-Calendar[^/]*\.pdf",
        timeout=60,
    )
    parse = MarkerCalendarParser(
        [
            Marker(_MAROON, (0.44, 0.05, 0.13), width=_CELL, height=_CELL),
            Marker(_GRAY, (0.77, 0.78, 0.77), width=_CELL, height=_CELL),
            Marker(_HOLIDAY, (1.0, 0.19, 0.19), width=_CELL, height=_CELL),
            Marker(_DELAYED, (1.0, 0.87, 0.35), width=_CELL, height=_CELL),
        ],
        placement="cell",
        include_form_text=True,
        year_pattern=r"(20\d{2})\s+Recycle\s+Calendar",
    )
    preprocess = staticmethod(_schedule)
    transform = ICSTransformer(
        type_value_map={
            _TRASH: wt.GENERAL_WASTE,
            _RECYCLING: wt.RECYCLABLES,
        }
    )
