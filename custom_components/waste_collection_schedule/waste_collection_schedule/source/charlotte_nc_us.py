"""Curbside collection for the City of Charlotte, North Carolina."""

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, ClassVar, NamedTuple, TypedDict, final

from bs4 import Tag
from waste_collection_schedule import recurrence
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.parsers import HtmlParser, NamedResponses
from waste_collection_schedule.preprocessors import ExplodeList
from waste_collection_schedule.response_shape import ResponseShapeError
from waste_collection_schedule.retrievers import FanOutRetriever, Request
from waste_collection_schedule.service.ArcGis import (
    HOUSE_ADDRESS_TYPES,
    ArcGisFeatureParser,
    ArcGisFeatureRetriever,
)
from waste_collection_schedule.transformers import JsonTransformer

_LOGGER = logging.getLogger(__name__)
_TITLE = "City of Charlotte, NC"
_SITE = "https://www.charlottenc.gov/Services/Trash-and-Recycling"
_RECYCLING_URL = f"{_SITE}/Recycling"
# Redirects to the page of the current year.
_HOLIDAY_URL = f"{_SITE}/Holiday-Collection-Schedule"
_GIS_LAYER = (
    "https://services.arcgis.com/9Nl857LBlQVyzq54/arcgis/rest/services/"
    "Solid_Waste_Collection/FeatureServer/0"
)
_WINDOW = timedelta(weeks=12)
_ZONES = {
    "GARBAGE": wt.GENERAL_WASTE,
    "RECYCLING": wt.RECYCLABLES,
    "YARD WASTE": wt.GARDEN_WASTE,
}
_ROUTE_COLOR = re.compile(r"\bon (GREEN|ORANGE) week\b", re.I)
_YEAR = re.compile(r"\b20[0-9]{2}\b")
_COLOR_WEEK = re.compile(
    r"([a-z]+)\.? ([0-9]{1,2})(?: ?[-–] ?([0-9]{1,2}))? ?\*? ?: ?(green|orange) week",
    re.I,
)
_CLOSED = re.compile(
    r"The city will be closed ([a-z]+), ([a-z]+)\.? ([0-9]{1,2}),? "
    r"and there will be no collection",
    re.I,
)
_ONE_DAY_DELAY = re.compile(
    r"Service will operate on a one-day delay for ([a-z]+)(?: and ([a-z]+))? routes "
    r"with Friday collections? occurring on Saturday, [a-z]+\.? [0-9]{1,2}",
    re.I,
)
_LATE_START = re.compile(
    r"Crews will begin collecting ([a-z]+) and ([a-z]+) routes starting ([a-z]+), "
    r"[a-z]+\.? [0-9]{1,2},? and continue through the week until all routes are complete",
    re.I,
)
_NO_YARD_WASTE = re.compile(r"No yard waste will be collected this week", re.I)
_NO_SATURDAY = re.compile(
    r"Collection will occur from Tuesday through Friday,? "
    r"and there is no Saturday collection",
    re.I,
)


class _Holidays(NamedTuple):
    year: int
    shifts: dict[date, date]
    # Mondays of the weeks without yard waste collection.
    no_yard_waste: set[date]


class _Pickup(TypedDict):
    date: date
    zone: str


def _text(tag: Tag) -> str:
    return " ".join(tag.get_text(" ").split()).rstrip(".")


def _city_date(year: int, month_name: str, day: str) -> date:
    # The city abbreviates September as "Sept.".
    month = recurrence.month(month_name[:3], "en", abbreviated=True)
    if month is None:
        raise ResponseShapeError(_TITLE, "Unrecognized month on the city website")
    try:
        return date(year, month, int(day))
    except ValueError as error:
        raise ResponseShapeError(_TITLE, "Invalid date on the city website") from error


def _weekday(name: str) -> int:
    weekday = recurrence.weekday(name, "en", abbreviated=True)
    if weekday is None:
        raise ResponseShapeError(_TITLE, "Unrecognized collection weekday")
    return weekday


def _heading_year(heading: Tag | None) -> int:
    match = _YEAR.search(_text(heading)) if heading else None
    if match is None:
        raise ResponseShapeError(_TITLE, "Missing year on the city website")
    return int(match[0])


def _color_days(months: Sequence[Tag]) -> dict[date, str]:
    """Map every listed day to the recycling color the city gives its week."""
    colors: dict[date, str] = {}
    for month in months:
        year = _heading_year(month.select_one("h3"))
        for week in month.select(".week"):
            match = _COLOR_WEEK.fullmatch(_text(week))
            if match is None:
                raise ResponseShapeError(_TITLE, "Unrecognized recycling week")
            name, first, last, color = match.groups()
            start = _city_date(year, name, first)
            end = _city_date(year, name, last or first)
            for offset in range((end - start).days + 1):
                colors[start + timedelta(days=offset)] = color.upper()
    if not colors:
        raise ResponseShapeError(_TITLE, "Could not find the recycling calendar")
    return colors


def _holiday_rules(tags: Sequence[Tag]) -> _Holidays:
    """Read the published holiday changes, rejecting any wording not understood."""
    year = _heading_year(next((tag for tag in tags if tag.name == "h1"), None))
    shifts: dict[date, date] = {}
    no_yard_waste: set[date] = set()
    cards = [tag for tag in tags if tag.name != "h1"]
    if not cards:
        raise ResponseShapeError(_TITLE, "Could not find the holiday schedule")
    for card in cards:
        rules = [_text(item) for item in card.select("li")]
        closed = [match for rule in rules if (match := _CLOSED.fullmatch(rule))]
        if len(closed) != 1:
            raise ResponseShapeError(_TITLE, "Missing date of a city holiday")
        holiday = _city_date(year, closed[0][2], closed[0][3])
        if holiday.weekday() != _weekday(closed[0][1]):
            raise ResponseShapeError(_TITLE, "Holiday weekday and date disagree")
        monday = holiday - timedelta(days=holiday.weekday())
        covered = False
        for rule in rules:
            if delay := _ONE_DAY_DELAY.fullmatch(rule):
                for name in filter(None, delay.groups()):
                    nominal = monday + timedelta(days=_weekday(name))
                    shifts[nominal] = nominal + timedelta(days=1)
            elif late := _LATE_START.fullmatch(rule):
                # The city names no day per route in these weeks and asks residents
                # to set carts out on their normal day, so only the closed day moves.
                start = monday + timedelta(days=_weekday(late[3]))
                for name in late.groups()[:2]:
                    nominal = monday + timedelta(days=_weekday(name))
                    if nominal < start:
                        shifts[nominal] = start
            elif _NO_YARD_WASTE.fullmatch(rule):
                no_yard_waste.add(monday)
            elif not (_CLOSED.fullmatch(rule) or _NO_SATURDAY.fullmatch(rule)):
                raise ResponseShapeError(_TITLE, "Unrecognized holiday rule")
            covered = holiday in shifts
        if not covered:
            raise ResponseShapeError(_TITLE, "No replacement for a holiday")
    return _Holidays(year, shifts, no_yard_waste)


def _routes(features: Sequence[Mapping[str, Any]]) -> dict[str, tuple[int, str]]:
    """Return the weekday and recycling color per zone."""
    routes: dict[str, tuple[int, str]] = {}
    for feature in features:
        zone = feature.get("WORK_ZONE")
        if zone not in _ZONES:
            raise ResponseShapeError(_TITLE, "Unrecognized collection zone")
        color = ""
        if zone == "RECYCLING":
            match = _ROUTE_COLOR.search(str(feature.get("ROUTE_NOTE") or ""))
            if match is None:
                raise ResponseShapeError(_TITLE, "Missing recycling week color")
            color = match[1].upper()
        route = (_weekday(str(feature.get("WORK_DAY") or "")), color)
        if routes.setdefault(zone, route) != route:
            raise SourceArgumentException(
                "address", "The address lies on routes with different collection days."
            )
    return routes


def _collection_records(
    record: Mapping[str, Any], _source: BaseSource | None
) -> list[_Pickup]:
    routes = _routes(record["routes"])
    colors = _color_days(record["recycling"])
    holidays = _holiday_rules(record["holidays"])
    today = date.today()
    end = today + _WINDOW

    pickups: list[_Pickup] = []
    for zone, (weekday, color) in routes.items():
        # Start a week early: a delayed pickup can still be ahead.
        for nominal in recurrence.recurring_within(
            recurrence.next_weekday(weekday, on_or_after=today),
            recurrence.WEEKLY,
            not_before=today - recurrence.WEEKLY,
            until=end,
        ):
            monday = nominal - timedelta(days=nominal.weekday())
            if zone == "RECYCLING" and colors.get(nominal) != color:
                continue
            if zone == "YARD WASTE" and monday in holidays.no_yard_waste:
                continue
            actual = holidays.shifts.get(nominal, nominal)
            if today <= actual < end:
                pickups.append({"date": actual, "zone": zone})

    if "RECYCLING" in routes and max(colors) < end:
        _LOGGER.info(
            "Charlotte lists recycling weeks up to %s. Later recycling dates "
            "appear once the city publishes them.",
            max(colors),
        )
    if end.year > holidays.year:
        _LOGGER.info(
            "Charlotte has not published its %s holiday schedule. "
            "Dates in that year are provisional.",
            end.year,
        )
    return pickups


@final
class Source(BaseSource):
    TITLE = _TITLE
    DESCRIPTION = "Curbside garbage, recycling and yard waste in Charlotte, NC."
    URL = _SITE
    COUNTRY = "us"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@bbr111"]
    PARAMS = (street_address(),)
    WASTE_TYPES: ClassVar[list[wt.WasteType]] = list(_ZONES.values())
    RAISE_ON_EMPTY = True
    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter the full street address with city and state, for example "
            "400 Hermitage Rd, Charlotte, NC. Recycling dates end with the last "
            "green or orange week the city has published, so they can be missing "
            "around the turn of the year. Other dates in a year without a published "
            "holiday schedule are provisional. In the weeks of Martin Luther King Jr. "
            "Day, Memorial Day and Labor Day the city may collect later than shown."
        )
    }
    TEST_CASES: ClassVar[dict[str, dict[str, str]]] = {
        "Duke Mansion (green week)": {"address": "400 Hermitage Rd, Charlotte, NC"},
        "Compost Central (orange week)": {
            "address": "140 Valleydale Road, Charlotte, NC 28214"
        },
    }
    ERROR_TEST_CASES: ClassVar[dict[str, dict[str, str]]] = {
        "Unknown house number": {"address": "99999 Hermitage Rd, Charlotte, NC"},
        "Outside Charlotte": {"address": "1 E Edenton St, Raleigh, NC 27601"},
    }

    retrieve = FanOutRetriever(
        prepare=ArcGisFeatureRetriever(
            _GIS_LAYER,
            out_fields="WORK_ZONE,WORK_DAY,ROUTE_NOTE",
            address_types=HOUSE_ADDRESS_TYPES,
        ),
        targets=lambda _source, _response: (_RECYCLING_URL, _HOLIDAY_URL),
        fetch=Request(lambda url, *_keys, **_params: url),
        include_prepared=True,
    )
    parse = NamedResponses(
        {
            "routes": ArcGisFeatureParser(argument="address", require_complete=True),
            "recycling": HtmlParser("#months .month"),
            "holidays": HtmlParser("h1, .tile-menu-item"),
        }
    )
    preprocess = ExplodeList(_collection_records)
    transform = JsonTransformer(
        date_key="date",
        type_key="zone",
        type_value_map=_ZONES,
    )
