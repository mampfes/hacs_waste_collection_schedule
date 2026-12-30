"""Knittel Entsorgung's yearly calendar page (shop.knittel-entsorgung.de).

The Shopify page ``/pages/abfuhrkalender-<year>`` renders its calendar in the
browser from data embedded in the page, so there is no feed to subscribe to
(the "ICS" button builds the file locally). The page carries:

* a directory of municipalities (``details[data-region]``), each linking the
  PDF of its collection areas, identified by ``data-document``;
* ``script[data-plan-data]``: ``plans`` maps a document id to a set of
  ``streams``; a stream is ``[type, remark, schedule]``, and a schedule is a
  list of day gaps counted from 31 December of the previous year;
* ``script[data-copy]``: the page's texts, among them the calendar's year.
"""

import datetime
import json
from typing import Any, NamedTuple

from bs4 import BeautifulSoup
from curl_cffi.requests import Response

from waste_collection_schedule import lookups, retrievers
from waste_collection_schedule.exceptions import (
    SourceArgumentRequired,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.response_shape import ResponseShapeError, source_name
from waste_collection_schedule.service.ICS import IcsEvent

PAGE_URL = "https://shop.knittel-entsorgung.de/pages/abfuhrkalender-{year}"

# Residual waste alternates between two tours in some municipalities. The value
# the user sets, against the variant the page's data uses.
_TOURS = {"gerade": "even", "ungerade": "odd"}
_TOUR_LABELS = {
    "gerade": "Gerade Kalenderwochen",
    "ungerade": "Ungerade Kalenderwochen",
}


class _Calendar(NamedTuple):
    year: int
    data: dict[str, Any]
    # municipality -> collection area -> document id
    towns: dict[str, dict[str, str]]


def _read(response: Response, name: str) -> _Calendar:
    soup = BeautifulSoup(response.text, "html.parser")
    plan_data = soup.select_one("script[data-plan-data]")
    copy = soup.select_one("script[data-copy]")
    towns: dict[str, dict[str, str]] = {}
    for place in soup.select("details[data-region]"):
        summary = place.select_one("summary")
        if summary is None:
            continue
        towns[summary.get_text(strip=True)] = {
            link.get_text(strip=True): str(link["data-document"])
            for link in place.select("a[data-document]")
        }
    if plan_data is None or copy is None or not towns:
        raise ResponseShapeError(name, "the calendar data is missing from the page")
    try:
        title = json.loads(copy.get_text())["calendar_name"]
        year = int(title.split()[-1])
        data = json.loads(plan_data.get_text())
    except (ValueError, KeyError, IndexError) as error:
        raise ResponseShapeError(name, "the calendar data is unreadable") from error
    return _Calendar(year, data, towns)


def _streams(calendar: _Calendar, document: str) -> list[tuple[list, int, int]]:
    """Return the ``(type, remark, schedule)`` streams of one collection area."""
    data = calendar.data
    plan_set = data["plans"][document][0]
    return [
        (data["types"][kind], remark, schedule)
        for kind, remark, schedule in (
            data["streams"][i] for i in data["sets"][plan_set]
        )
    ]


def _has_tours(streams: list[tuple[list, int, int]]) -> bool:
    return any(kind[2] in _TOURS.values() for kind, _, _ in streams)


class KnittelCalendarParser(Parser["list[IcsEvent]"]):
    """Read one year's page into events of the user's collection area.

    The event title is the page's stream code (``RM``, ``BIO``, ``PT``, ``GS``,
    ``GT``), the description the page's remark on that stream.

    Args:
        town: source param naming the municipality.
        area: source param naming the collection area, needed only where the
            municipality has more than one.
        tour: source param naming the residual waste tour (``gerade`` or
            ``ungerade`` calendar weeks), needed only where there are two.
    """

    def __init__(
        self, town: str = "gemeinde", area: str = "gebiet", tour: str = "tour"
    ):
        self.town = town
        self.area = area
        self.tour = tour

    def __call__(self, response: Response, source: Any = None) -> "list[IcsEvent]":
        calendar = _read(response, source_name(source))
        params = source.params
        town = params.get(self.town)
        if not town:
            raise SourceArgumentRequired(self.town, "")
        areas = lookups.resolve(
            calendar.towns,
            town,
            argument=self.town,
            normalize=lookups.normalize_loose,
        )
        area = params.get(self.area)
        if area:
            document = lookups.resolve(
                areas, area, argument=self.area, normalize=lookups.normalize_loose
            )
        elif len(areas) == 1:
            document = next(iter(areas.values()))
        else:
            raise SourceArgumentRequiredWithSuggestions(
                self.area, "the municipality has several collection areas", list(areas)
            )

        streams = _streams(calendar, document)
        variant = None
        if _has_tours(streams):
            tour = params.get(self.tour)
            if not tour:
                raise SourceArgumentRequiredWithSuggestions(
                    self.tour,
                    "residual waste is collected in two tours here",
                    list(_TOURS),
                )
            variant = lookups.resolve(_TOURS, tour, argument=self.tour)

        new_year = datetime.date(calendar.year, 1, 1)
        events: dict[tuple[datetime.date, str], IcsEvent] = {}
        for (code, _label, kind), remark, schedule in streams:
            if kind in _TOURS.values() and kind != variant:
                continue
            day = 0
            for gap in calendar.data["schedules"][schedule]:
                day += gap
                date = new_year + datetime.timedelta(days=day - 1)
                events[date, code] = IcsEvent(
                    date, code, None, calendar.data["remarks"][remark] or None
                )
        return sorted(events.values(), key=lambda event: (event.date, event.title))


# The page of the current year; from December also next year's.
RETRIEVE = retrievers.YearlyRetriever(fetch=retrievers.YearUrl(PAGE_URL))


def discover_choices(
    field: str, selections: dict[str, str]
) -> list[str] | list[tuple[str, str]]:
    """Return the config flow's options for one level, from the newest page."""
    response = RETRIEVE(retrievers.detached_source())[-1]
    calendar = _read(response, "knittel_entsorgung_de")
    if field == "gemeinde":
        return sorted(calendar.towns)
    areas = calendar.towns.get(selections.get("gemeinde", ""), {})
    if field == "gebiet":
        return list(areas) if len(areas) > 1 else []
    if field == "tour":
        document = areas.get(selections.get("gebiet", ""))
        if document is None and len(areas) == 1:
            document = next(iter(areas.values()))
        if document is not None and _has_tours(_streams(calendar, document)):
            return [(label, value) for value, label in _TOUR_LABELS.items()]
    return []
