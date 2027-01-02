"""The bulky waste days of Budapest, one page per district.

https://mohubudapest.hu/ii-keruleti-lomtalanitasi-korzetek.html has a table under
the heading "Lomkikészítés napja 2026 - II. kerület": a row per sector ("1. körzet:",
"augusztus 4., kedd"), or a single one for a district that is not divided
("V. kerület:"). The day is the one to put the waste out on, after 18:00; it is taken
the day after. MOHU announces the districts one by one during the year on the same
pages.

Which sector an address is in is only shown on a map: a Google My Maps map embedded
in the page, with one polygon per sector, named like its table row ("1. körzet:
augusztus 4., kedd"). Where no sector is entered and
``find_bulky_sector`` is switched on, :class:`BulkyRetriever` downloads
the map as KML and places the address in it with the coordinates OpenStreetMap's
Nominatim has for that house. It gives no sector rather than a doubtful one: the map
must show the same days as the table, Nominatim must know the house itself (not only
the street), and the house must be inside one sector, away from the others.
"""

from __future__ import annotations

import datetime
import logging
import math
import re
import threading
import time
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.ArcGis import point_in_polygon
from waste_collection_schedule.service.HuWasteCalendar import MONTHS

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

BULKY = "Lomtalanítás"
NOTE = "Kirakás 18 óra után, másnap viszik el."

_ROMAN = (
    "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx xxi xxii "
    "xxiii"
).split()
# Collected in one day in 2026, so there is no sector to ask for.
_UNDIVIDED = ("i", "v")

_MAP_URL = "https://www.google.com/maps/d/kml"
_GEOCODER_URL = "https://nominatim.openstreetmap.org/search"
# Nominatim's usage policy asks for a User-Agent that names the application.
_USER_AGENT = (
    "hacs_waste_collection_schedule "
    "(+https://github.com/mampfes/hacs_waste_collection_schedule)"
)
# How far a house must be from every other sector. The sectors are drawn by hand,
# mostly along the middle of streets.
_MARGIN_METRES = 25
# The policy allows one request a second, and asks not to repeat a query.
_SECONDS_BETWEEN = 1.1
_GEOCODER_LOCK = threading.Lock()
_last_query = [-math.inf]
_PLACES: dict[tuple[str, str, str], Any] = {}
_GEOCODER = retrievers.Request(
    _GEOCODER_URL,
    params=lambda query, **_: {
        "street": f"{query[2]} {query[1]}",
        "city": "Budapest",
        "postalcode": query[0],
        "countrycodes": "hu",
        "format": "jsonv2",
        "addressdetails": "1",
        # The district is read as "XI. kerület", not "11th district".
        "accept-language": "hu",
        "limit": "10",
    },
    headers={"User-Agent": _USER_AGENT},
)
_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")

_Ring = list[tuple[float, float]]
# A sector's polygons, each an outer ring and its holes.
_Sectors = dict[str, list[tuple[_Ring, list[_Ring]]]]

_MAP_ID = re.compile(r"google\.com/maps/d/(?:u/\d+/)?embed\?mid=([\w-]+)")
_PLACEMARK = re.compile(r"(\d+)\.? ?körzet")
_HEADING = re.compile(r"Lomkikészítés napja (20\d\d)")
_SECTOR = re.compile(r"(\d+)\. ?körzet:?")
_WHOLE = re.compile(r"[IVX]+\. ?kerület:?")
_DAY = re.compile(rf"({'|'.join(MONTHS)}) (\d{{1,2}})\b", re.IGNORECASE)


def _district(postcode: Any) -> str | None:
    """The district of a Budapest postcode: "xi" for 1114."""
    match = re.fullmatch(r"1(\d\d)\d", str(postcode).strip())
    number = int(match[1]) if match else 0
    return _ROMAN[number - 1] if 1 <= number <= len(_ROMAN) else None


def page_url(district: Any, **_params: Any) -> str:
    return (
        f"https://mohubudapest.hu/{_district(district)}"
        "-keruleti-lomtalanitasi-korzetek.html"
    )


def is_wanted(
    district: Any,
    bulky_sector: Any = None,
    house_number: Any = None,
    street: Any = None,
    find_bulky_sector: Any = False,
    **_params: Any,
) -> bool:
    """Whether the page can answer.

    The sector is known, there is only one, or it can be looked up for a house.
    """
    name = _district(district)
    return name is not None and (
        bulky_sector not in (None, "")
        or name in _UNDIVIDED
        or (bool(find_bulky_sector) and house_number not in (None, "") and bool(street))
    )


def _table(response: Any) -> tuple[int | None, dict[str, datetime.date], set[str]]:
    """The year of the page's table, its days by sector, and the unreadable rows.

    The key of the single row of an undivided district is ``""``.
    """
    year: int | None = None
    days: dict[str, datetime.date] = {}
    undated: set[str] = set()
    for row in parsers.HtmlParser("tr")(response):
        cells = [
            " ".join(cell.get_text(" ", strip=True).split())
            for cell in row.find_all("td", recursive=False)
        ]
        if heading := _HEADING.search(cells[0] if cells else ""):
            year = int(heading[1])
        if year is None or len(cells) != 2:
            continue
        sector = _SECTOR.fullmatch(cells[0])
        if not sector and not _WHOLE.fullmatch(cells[0]):
            continue
        day = _DAY.match(cells[1])  # ("május 13, szerda" is printed too)
        if not day:
            _LOGGER.warning("Unreadable bulky waste day: %s", " ".join(cells))
            undated.add(sector[1] if sector else "")
        else:
            days[sector[1] if sector else ""] = datetime.date(
                year, MONTHS[day[1].lower()], int(day[2])
            )
    return year, days, undated


def _sectors_of(kml: Any, days: dict[str, datetime.date]) -> _Sectors | None:
    """The polygons of the map, if it shows the very days of the page's table.

    The map does not name its year, so each sector's day and weekday must be those
    of the table: a map of another year, or one not yet redrawn, is not used.
    """
    sectors: _Sectors = {}
    for placemark in parsers.XmlParser()(kml)[0].iter("{*}Placemark"):
        name = " ".join((placemark.findtext("{*}name") or "").split())
        sector = _PLACEMARK.match(name)
        day = _DAY.search(name)
        if not sector or not day or sector[1] not in days:
            return None
        date = days[sector[1]]
        if (MONTHS[day[1].lower()], int(day[2])) != (date.month, date.day):
            return None
        if _WEEKDAYS[date.weekday()] not in name.lower():
            return None
        for polygon in placemark.iter("{*}Polygon"):
            outer = _ring(polygon.find("{*}outerBoundaryIs"))
            holes = [_ring(hole) for hole in polygon.findall("{*}innerBoundaryIs")]
            sectors.setdefault(sector[1], []).append((outer, holes))
    return sectors if set(sectors) == set(days) else None


def _ring(boundary: Any) -> _Ring:
    text = boundary.findtext("{*}LinearRing/{*}coordinates")
    points = [point.split(",") for point in text.split()]
    ring = [(float(point[0]), float(point[1])) for point in points]
    if len(ring) < 3:
        raise ValueError("a sector of the map has no area")
    return ring


def _metres_to_edge(point: tuple[float, float], ring: _Ring) -> float:
    """The distance of a longitude/latitude point from the edge of a ring."""
    # Flat coordinates are exact enough over the few metres that matter here.
    east = 111_320 * math.cos(math.radians(point[1]))
    north = 111_200
    flat = [((x - point[0]) * east, (y - point[1]) * north) for x, y in ring]
    nearest = math.inf
    for (ax, ay), (bx, by) in zip(flat, flat[1:] + flat[:1], strict=True):
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        along = max(0.0, min(1.0, -(ax * dx + ay * dy) / length)) if length else 0.0
        nearest = min(nearest, math.hypot(ax + along * dx, ay + along * dy))
    return nearest


def _sector_of(point: tuple[float, float], sectors: _Sectors) -> str | None:
    """The only sector holding the point, if no other one comes near it."""
    inside = [
        sector
        for sector, polygons in sectors.items()
        if any(
            point_in_polygon(*point, outer)
            and not any(point_in_polygon(*point, hole) for hole in holes)
            for outer, holes in polygons
        )
    ]
    if len(inside) != 1:
        return None
    near = any(
        _metres_to_edge(point, ring) < _MARGIN_METRES
        for sector, polygons in sectors.items()
        if sector != inside[0]
        for outer, holes in polygons
        for ring in (outer, *holes)
    )
    return None if near else inside[0]


def _number(house_number: Any) -> str:
    """A house number as compared: "4/A." and "4a" are "4a"."""
    return re.sub(r"[\s.]|/(?=\D)", "", str(house_number)).casefold()


def _same_house(wanted: str, found: str) -> bool:
    """Whether OpenStreetMap's house number is (a part of) the entered one."""
    ends = re.fullmatch(r"(\d+)-(\d+)\.?", wanted.strip())
    numbers = {_number(end) for end in ends.groups()} if ends else {_number(wanted)}
    for part in re.split(r"[;,-]", found):
        for number in numbers:
            if _number(part) == number:
                return True
            # 14 is also the buildings 14/a and 14/b, but 4/a is not 4.
            if number.isdigit() and re.fullmatch(rf"{number}[a-z]", _number(part)):
                return True
    return False


def _points(
    places: Any, district: Any, street: str, house_number: str
) -> list[tuple[float, float]]:
    """Where Nominatim has this very house of this district."""
    roman = str(_district(district)).upper()
    points = []
    for place in places:
        address = place.get("address", {})
        borough = address.get("borough") or address.get("city_district") or ""
        names = (address.get(key) for key in ("road", "pedestrian", "square"))
        # A "place/house" way is an interpolation between two other houses.
        interpolated = (
            place.get("category"),
            place.get("type"),
            place.get("osm_type"),
        ) == ("place", "house", "way")
        if (
            place.get("place_rank", 0) >= 30
            and not interpolated
            and any(
                name
                and lookups.normalize_loose(name) == lookups.normalize_loose(street)
                for name in names
            )
            and _same_house(house_number, address.get("house_number", ""))
            and (
                borough.startswith(f"{roman}. ")
                if borough
                else address.get("postcode") == str(district).strip()
            )
        ):
            points.append((float(place["lon"]), float(place["lat"])))
    return points


class BulkyRetriever:
    """The district's page, with ``bulky_sector_found`` where it can be told.

    ``None`` where the page could not answer (:func:`is_wanted`). The sector is
    only looked up if ``find_bulky_sector`` asks for it, none is entered and the
    district has several, and no
    failure of the lookup is an error: there is then no sector.
    """

    def __init__(self) -> None:
        self.page = retrievers.Request(
            page_url, when=is_wanted, optional=True, raise_for_status=False
        )

    def __call__(self, source: BaseSource) -> Any:
        page = self.page(source)
        if page is not None:
            page.bulky_sector_found = None
            if source.params.get("find_bulky_sector") and source.params.get(
                "bulky_sector"
            ) in (None, ""):
                try:
                    page.bulky_sector_found = self._find(source, page)
                except Exception as error:
                    # The weekly collections must not depend on two other services.
                    _LOGGER.warning(
                        "Could not look up the bulky waste sector, enter it as "
                        "bulky_sector: %s",
                        error,
                    )
        return page

    def _find(self, source: BaseSource, page: Any) -> str | None:
        district = source.params["district"]
        street = source.params.get("street")
        house_number = str(source.params.get("house_number") or "").strip(" .")
        if not street or not house_number or page.status_code != 200:
            return None
        _year, days, _undated = _table(page)
        if not days or "" in days:
            return None  # not announced, or one day for the whole district
        map_id = set(_MAP_ID.findall(page.text))
        if len(map_id) != 1:
            _LOGGER.warning("No map of the bulky waste sectors at %s", page.url)
            return None
        kml = retrievers.Request(
            _MAP_URL, params={"mid": map_id.pop(), "forcekml": "1"}
        )(source)
        sectors = _sectors_of(kml, days)
        if sectors is None:
            _LOGGER.warning(
                "The map of the bulky waste sectors does not match the days at %s, "
                "enter your sector as bulky_sector",
                page.url,
            )
            return None
        points = _points(
            self._places(source, district, street, house_number),
            district,
            street,
            house_number,
        )
        found = {_sector_of(point, sectors) for point in points}
        if len(found) != 1 or None in found:
            _LOGGER.warning(
                "The bulky waste sector of this address cannot be told for sure "
                "(%s), enter it as bulky_sector",
                "too near a boundary or outside the map"
                if points
                else "OpenStreetMap does not have the house",
            )
            return None
        return found.pop()

    @staticmethod
    def _places(
        source: BaseSource, district: Any, street: str, house_number: str
    ) -> Any:
        query = (str(district).strip(), street, house_number)
        # One request at a time for all configured addresses, and none repeated.
        with _GEOCODER_LOCK:
            if query not in _PLACES:
                wait = _last_query[0] + _SECONDS_BETWEEN - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                try:
                    _PLACES[query] = _GEOCODER(source, query).json()
                finally:
                    _last_query[0] = time.monotonic()
            return _PLACES[query]


class BulkyDaysParser(Parser["list[dict[str, str]]"]):
    """The day of the sector, as a record of the calendar API.

    The sector is the configured ``bulky_sector``, or else the one
    :class:`BulkyRetriever` found.
    """

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, str]]:
        if response.status_code != 200:
            # The weekly collections must not be lost with a page that moved or fails.
            _LOGGER.warning(
                "No MOHU BUDAPEST bulky waste page at %s (%s)",
                response.url,
                response.status_code,
            )
            return []
        _year, days, undated = _table(response)
        if not days:
            return []  # not announced yet
        if set(days) == {""}:
            return [self._record(days[""])]
        wanted = (source.params if source else {}).get("bulky_sector")
        if wanted in (None, ""):
            found = getattr(response, "bulky_sector_found", None)
            return [self._record(days[found])] if found in days else []
        number = re.sub(r"\D", "", str(wanted)).lstrip("0")
        if number in undated - set(days):
            return []  # a sector of the district, only without a readable day
        if number not in days:
            raise SourceArgumentNotFoundWithSuggestions(
                "bulky_sector", wanted, list(days)
            )
        return [self._record(days[number])]

    @staticmethod
    def _record(day: datetime.date) -> dict[str, str]:
        return {
            "collectionDate": day.isoformat(),
            "wasteStream": BULKY,
            "description": NOTE,
        }
