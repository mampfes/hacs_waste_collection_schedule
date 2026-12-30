"""Curbside collection for Anne Arundel County, Maryland."""

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, ClassVar, TypedDict, final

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
    ArcGisFeatureParser,
    ArcGisFeatureRetriever,
)
from waste_collection_schedule.transformers import JsonTransformer

_LOGGER = logging.getLogger(__name__)
_TITLE = "Anne Arundel County, MD"
_CURBSIDE_URL = (
    "https://www.aacounty.org/public-works/waste-management/curbside-collection"
)
_HOLIDAY_URL = f"{_CURBSIDE_URL}/holiday-collection-schedule"
_GIS_LAYER = "https://gis.aacounty.org/arcgis/rest/services/OpenData/Utility_WMS_OpenData/FeatureServer/0"
_ADDRESS = re.compile(
    r"(?P<number>[0-9]+)(?P<house_suffix>[a-z]?)\s+(?P<street>[^,]+),\s*"
    r"(?:[a-z][a-z .,'-]*[\s,]+)?(?P<zip>[0-9]{5})(?:-[0-9]{4})?",
    re.IGNORECASE | re.ASCII,
)
_STREET_TYPES = {
    "AVENUE": "AVE",
    "BLV": "BLVD",
    "BOULEVARD": "BLVD",
    "CIRCLE": "CIR",
    "COURT": "CT",
    "DRIVE": "DR",
    "HIGHWAY": "HWY",
    "LANE": "LN",
    "PARKWAY": "PKWY",
    "PLACE": "PL",
    "ROAD": "RD",
    "STREET": "ST",
    "TERRACE": "TER",
    "TRAIL": "TRL",
}
_DIRECTIONS = {
    "N": "N",
    "NORTH": "N",
    "NE": "NE",
    "NORTHEAST": "NE",
    "E": "E",
    "EAST": "E",
    "SE": "SE",
    "SOUTHEAST": "SE",
    "S": "S",
    "SOUTH": "S",
    "SW": "SW",
    "SOUTHWEST": "SW",
    "W": "W",
    "WEST": "W",
    "NW": "NW",
    "NORTHWEST": "NW",
}
_DIRECTION_ABBREVIATIONS = frozenset(_DIRECTIONS.values())
_HOLIDAY_DATE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+([0-9]{1,2})\b",
    re.IGNORECASE,
)
_HOLIDAY_SHIFT = re.compile(
    r"\b([a-z]+)\s+collections\s+occur\s+(?:on\s+)?([a-z]+)\b",
    re.IGNORECASE,
)
_CURBSIDE_TYPES = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]


def _sql_match(field: str, value: str) -> str:
    if not value:
        return f"({field} IS NULL OR {field} IN ('', ' '))"
    quoted = value.replace("'", "''")
    return f"{field}='{quoted}'"


def _street_match(name: str, *, street_type: str = "", direction: str = "") -> str:
    type_match = (
        "ASST_STREET_TYPE IN ('BLVD', 'BLV')"
        if street_type == "BLVD"
        else _sql_match("ASST_STREET_TYPE", street_type)
    )
    return (
        "("
        + " AND ".join(
            (
                _sql_match("ASST_STREET_DIR", direction),
                _sql_match("ASST_STREET_NAME", name),
                type_match,
            )
        )
        + ")"
    )


def _parcel_filter(address: str, **_: Any) -> str:
    match = _ADDRESS.fullmatch(address.strip())
    parts = match["street"].upper().replace(".", "").split() if match else []
    if match is None or not parts:
        raise SourceArgumentException(
            "address",
            "Enter a house number and street, followed by a comma and ZIP code.",
        )

    # Some parcels store the entire street name without a separate street type.
    street_matches = [_street_match(" ".join(parts))]
    if len(parts) > 1 and parts[0] in _DIRECTION_ABBREVIATIONS:
        street_matches.append(_street_match(" ".join(parts[1:]), direction=parts[0]))
    trailing = _DIRECTIONS.get(parts[-1], "") if len(parts) > 1 else ""
    if trailing:
        parts.pop()
        street_matches.append(_street_match(" ".join(parts), direction=trailing))
    if len(parts) > 1:
        suffix = parts.pop()
        street_type = _STREET_TYPES.get(suffix, suffix)
        street_matches.append(
            _street_match(" ".join(parts), street_type=street_type, direction=trailing)
        )
        # A leading abbreviation can be a direction or part of the name (W B & A).
        if not trailing and len(parts) > 1 and parts[0] in _DIRECTION_ABBREVIATIONS:
            street_matches.append(
                _street_match(
                    " ".join(parts[1:]), street_type=street_type, direction=parts[0]
                )
            )

    return " AND ".join(
        (
            f"ASST_HOUSE_NO={int(match['number'])}",
            _sql_match("ASST_HOUSE_NO_SUF", match["house_suffix"].upper()),
            _sql_match("ASST_ZIP_CODE", match["zip"]),
            "(" + " OR ".join(street_matches) + ")",
        )
    )


def _holiday_date(text: str, year: int) -> date:
    match = _HOLIDAY_DATE.search(text)
    month = recurrence.month(match[1][:3], "en", abbreviated=True) if match else None
    if match is None or month is None:
        raise ResponseShapeError(_TITLE, "Missing date in the county holiday table")
    try:
        return date(year, month, int(match[2]))
    except ValueError as error:
        raise ResponseShapeError(
            _TITLE, "Invalid date in the county holiday table"
        ) from error


def _holiday_adjustments(tables: Sequence[Tag]) -> tuple[dict[date, date], set[int]]:
    shifts: dict[date, date] = {}
    years: set[int] = set()
    for table in tables:
        columns = [
            tag.get_text(" ", strip=True).casefold() for tag in table.select("th")
        ]
        if "curbside collection" not in columns:
            continue
        if "holidays" not in columns:
            raise ResponseShapeError(
                _TITLE, "Missing holiday date column in the county table"
            )

        heading = table.find_previous(["h1", "h2", "h3", "h4"])
        match = re.search(r"\b20[0-9]{2}\b", heading.get_text()) if heading else None
        if match is None:
            raise ResponseShapeError(_TITLE, "Missing county holiday schedule year")
        year = int(match[0])
        date_column = columns.index("holidays")
        rule_column = columns.index("curbside collection")
        rows = [
            cells
            for row in table.select("tr")
            if (cells := row.find_all("td", recursive=False))
        ]
        if not rows:
            raise ResponseShapeError(_TITLE, "Empty county holiday table")
        years.add(year)
        for cells in rows:
            if len(cells) != len(columns):
                raise ResponseShapeError(
                    _TITLE, "Unexpected row in the county holiday table"
                )
            holiday = _holiday_date(cells[date_column].get_text(" ", strip=True), year)
            rule = cells[rule_column].get_text(" ", strip=True)
            if rule.casefold().rstrip(".") in {
                "normal collections will occur",
                "no collection changes",
            }:
                continue
            pairs = _HOLIDAY_SHIFT.findall(rule)
            if not pairs or _HOLIDAY_SHIFT.sub("", rule).strip(" \t\r\n.;,"):
                raise ResponseShapeError(
                    _TITLE, "Unrecognized county curbside holiday rule"
                )
            for original, replacement in pairs:
                original_day = recurrence.weekday(original, "en")
                replacement_day = recurrence.weekday(replacement, "en")
                if original_day is None or replacement_day is None:
                    raise ResponseShapeError(
                        _TITLE, "Unrecognized day in county holiday rule"
                    )
                # The county describes postponed pickups starting on the holiday.
                nominal = recurrence.next_weekday(original_day, on_or_after=holiday)
                moved = recurrence.next_weekday(replacement_day, on_or_after=nominal)
                if shifts.setdefault(nominal, moved) != moved:
                    raise ResponseShapeError(
                        _TITLE, "Conflicting county curbside holiday rules"
                    )
    if not years:
        raise ResponseShapeError(
            _TITLE, "Could not find the county curbside holiday schedule"
        )
    return shifts, years


def _collection_dates(
    weekday: int, today: date, shifts: Mapping[date, date]
) -> list[date]:
    end = today + timedelta(weeks=12)
    ordinary = recurrence.recurring_within(
        recurrence.next_weekday(weekday, on_or_after=today),
        recurrence.WEEKLY,
        not_before=today,
        until=end - timedelta(days=1),
    )
    moved = {
        actual
        for nominal, actual in shifts.items()
        if nominal.weekday() == weekday and today <= actual < end
    }
    return sorted((set(ordinary) - shifts.keys()) | moved)


class _Collection(TypedDict):
    date: date
    location: str


def _collection_records(
    record: Mapping[str, Any], _source: BaseSource | None
) -> list[_Collection]:
    parcels = record["parcels"]
    # A serviced address can also match parcels without curbside collection.
    details = set()
    for parcel in parcels:
        day = str(parcel.get("COLLECTION_DAY") or "").strip().upper()
        if day != "NOT SERVICED":
            details.add((day, str(parcel.get("SERVICE_AREA") or "").strip()))
    if parcels and not details:
        raise SourceArgumentException(
            "address", "The county does not collect curbside waste at this address."
        )
    if len(details) != 1:
        raise SourceArgumentException(
            "address", "The address matches parcels with different collection details."
        )
    day, area = next(iter(details))
    weekday = recurrence.weekday(day, "en")
    if weekday is None or not re.fullmatch(r"[1-9][0-9]*", area):
        raise ResponseShapeError(
            _TITLE, "Invalid curbside weekday or service area in county GIS"
        )
    shifts, years = _holiday_adjustments(record["holidays"])
    dates = _collection_dates(weekday, date.today(), shifts)
    unpublished = {day.year for day in dates} - years
    if unpublished:
        _LOGGER.info(
            "Anne Arundel County holiday schedules for %s are unpublished. "
            "Projected dates for those years are provisional.",
            ", ".join(map(str, sorted(unpublished))),
        )
    return [{"date": day, "location": f"Service Area {area}"} for day in dates]


@final
class Source(BaseSource):
    TITLE = _TITLE
    DESCRIPTION = (
        "Curbside waste collection schedules for Anne Arundel County, Maryland."
    )
    URL = _CURBSIDE_URL
    COUNTRY = "us"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@sclutzo"]
    PARAMS = (street_address(),)
    WASTE_TYPES: ClassVar[list[wt.WasteType]] = _CURBSIDE_TYPES
    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter the house number and street as shown in county records, followed "
            "by a comma and ZIP code. Include a street suffix if the address has one. "
            "For example, enter 580 Broadneck Road, 21409. "
            "City and state are optional. "
            "Abbreviate a directional prefix, such as N or NW. "
            "Dates for years without a published county holiday schedule are provisional."
        )
    }
    TEST_CASES: ClassVar[dict[str, dict[str, str]]] = {
        # County-owned facility's assessor address. Its visitor address is different.
        "Andy Smith Equestrian Center": {"address": "580 Broadneck Road, 21409"}
    }

    retrieve = FanOutRetriever(
        prepare=ArcGisFeatureRetriever(
            _GIS_LAYER,
            where=_parcel_filter,
            out_fields="COLLECTION_DAY,SERVICE_AREA",
        ),
        targets=lambda _source, _response: (_HOLIDAY_URL,),
        fetch=Request(lambda url, *_keys, **_params: url),
        include_prepared=True,
    )
    parse = NamedResponses(
        {
            "parcels": ArcGisFeatureParser(argument="address", require_complete=True),
            "holidays": HtmlParser("table"),
        }
    )
    preprocess = ExplodeList(_collection_records)
    transform = JsonTransformer(
        date_key="date",
        type_key=lambda _record: "Curbside",
        type_value_map={"Curbside": _CURBSIDE_TYPES},
        location_key="location",
    )
