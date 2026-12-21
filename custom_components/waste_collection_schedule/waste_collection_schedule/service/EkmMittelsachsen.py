"""EKM's year-scoped public JSON calendar protocol.

Keep provider-specific request parameters, lookup and parsing in one place.
The WCS source will consume the declared Request/Lookup/YearlyRetriever pipeline;
no HTTP client or ICS download is implemented here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, TypeVar
from urllib.parse import parse_qs, urlsplit

URL = (
    "https://www.ekm-mittelsachsen.de/service-dienstleistungen/"
    "entsorgungstermine-abfallkalender"
)
EVENT_YEAR_FIELD = "tx_ekmabfallkalender_events[year]"
WASTE_LABELS = {
    "r": "Restmüll",
    "p": "Papier",
    "l": "Leichtstoffe",
    "b": "Bioabfall",
}


class EkmResponseError(ValueError):
    """The provider returned an unusable or unexpected response."""


class EkmAddressError(ValueError):
    """A configured name cannot safely be resolved."""

    def __init__(self, field: str, value: str, reason: str, choices: list[str]):
        super().__init__(f"{field}: {value!r} ({reason})")
        self.field = field
        self.value = value
        self.reason = reason
        self.choices = choices


@dataclass(frozen=True)
class City:
    name: str
    id: str
    district_id: str | None
    has_streets: bool


@dataclass(frozen=True)
class Street:
    name: str
    id: str


def _record(value: Any, context: str) -> dict:
    if not isinstance(value, dict):
        raise EkmResponseError(f"{context}: expected object")
    return value


def _items(value: Any, context: str) -> list:
    if not isinstance(value, list) or not value:
        raise EkmResponseError(f"{context}: expected non-empty list")
    return value


def _name(value: Any, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EkmResponseError(f"{context}: missing name")
    return value.strip()


def _id(value: Any, context: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise EkmResponseError(f"{context}: invalid ID")
    result = str(value)
    if not re.fullmatch(r"[0-9]+", result) or int(result) == 0:
        raise EkmResponseError(f"{context}: invalid ID")
    return result


def normalize_name(value: str) -> str:
    """Match case and whitespace only; never guess a district or street."""
    return " ".join(value.split()).casefold()


def city_params(year: int, *_: Any, **__: Any) -> dict[str, str]:
    return {
        "tx_ekmabfallkalender_cities[action]": "getCities",
        "tx_ekmabfallkalender_cities[year]": str(year),
    }


def street_params(
    _year: int, _context: Any, city_row: City, **_: Any
) -> dict[str, str]:
    return {
        "tx_ekmabfallkalender_streets[action]": "getStreets",
        "tx_ekmabfallkalender_streets[city_id]": city_row.id,
    }


def event_params(
    year: int, _context: Any, city_row: City, street_row: Street | None, **_: Any
) -> dict[str, str]:
    prefix = "tx_ekmabfallkalender_events"
    params = {
        f"{prefix}[action]": "getEvents",
        f"{prefix}[city_id]": city_row.id,
        EVENT_YEAR_FIELD: str(year),
    }
    if city_row.district_id is not None:
        params[f"{prefix}[district_id]"] = city_row.district_id
    if street_row is not None:
        params[f"{prefix}[street_id]"] = street_row.id
    return params


def parse_cities(payload: Any) -> list[City]:
    cities = []
    for item in _items(payload, "getCities"):
        row = _record(item, "city")
        flag = row.get("has_streets")
        if not isinstance(flag, bool):
            raise EkmResponseError("city.has_streets: expected boolean")
        raw_district = row.get("district_id")
        cities.append(
            City(
                name=_name(row.get("name"), "city.name"),
                id=_id(row.get("id"), "city.id"),
                district_id=(
                    None
                    if raw_district is None
                    else _id(raw_district, "city.district_id")
                ),
                has_streets=flag,
            )
        )
    return list(dict.fromkeys(cities))


def parse_streets(payload: Any) -> list[Street]:
    streets = []
    for item in _items(payload, "getStreets"):
        row = _record(item, "street")
        streets.append(
            Street(
                _name(row.get("name"), "street.name"),
                _id(row.get("id"), "street.id"),
            )
        )
    return list(dict.fromkeys(streets))


Address = TypeVar("Address", City, Street)


def resolve_name(rows: list[Address], field: str, value: str | None) -> Address:
    names = sorted({row.name for row in rows}, key=normalize_name)
    if not value or not value.strip():
        raise EkmAddressError(field, value or "", "required", names)
    matches = [row for row in rows if normalize_name(row.name) == normalize_name(value)]
    if len(matches) != 1:
        raise EkmAddressError(
            field, value, "ambiguous" if matches else "not_found", names
        )
    return matches[0]


def requires_street(
    _year: int, _context: Any, city_row: City, *, street: str | None = None, **_: Any
) -> bool:
    if not city_row.has_streets and street and street.strip():
        raise EkmAddressError("street", street, "not_applicable", [])
    return city_row.has_streets


def parse_events(payload: Any, year: int) -> list[tuple[date, str]]:
    """Return validated, deduplicated day/type pairs without filtering bins."""
    body = _record(payload, "getEvents")
    entries: set[tuple[date, str]] = set()
    for item in _items(body.get("events"), "getEvents.events"):
        group = _record(item, "event group")
        key = group.get("key")
        if not isinstance(key, str) or key not in WASTE_LABELS:
            raise EkmResponseError(f"unknown waste type: {key!r}")
        dates = group.get("dates")
        if not isinstance(dates, list):
            raise EkmResponseError("event group.dates: expected list")
        for item_date in dates:
            raw = _record(item_date, "event date").get("date")
            if not isinstance(raw, str) or not re.fullmatch(
                r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}", raw
            ):
                raise EkmResponseError(f"invalid event date: {raw!r}")
            try:
                day = datetime.strptime(raw, "%d.%m.%Y").date()
            except ValueError as exc:
                raise EkmResponseError(f"invalid event date: {raw!r}") from exc
            if day.year != year:
                raise EkmResponseError(
                    f"event date {day} does not match requested year {year}"
                )
            entries.add((day, WASTE_LABELS[key]))
    if not entries:
        raise EkmResponseError("getEvents: no collection dates")
    return sorted(entries)


def parse_response(response: Any, _source: Any = None) -> list[tuple[date, str]]:
    """Check the requested year, not a calendar ID or a generated ICS link."""
    years = parse_qs(urlsplit(response.url).query).get(EVENT_YEAR_FIELD, [])
    if len(years) != 1 or not re.fullmatch(r"[0-9]{4}", years[0]):
        raise EkmResponseError(
            "getEvents: response URL does not identify a single year"
        )
    return parse_events(response.json(), int(years[0]))


def _wcs_address_error(exc: EkmAddressError) -> Exception:
    # Keep the protocol independently testable and map errors at the WCS boundary.
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
        SourceArgumentException,
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequiredWithSuggestions,
    )

    if exc.reason == "ambiguous":
        return SourceArgAmbiguousWithSuggestions(exc.field, exc.value, exc.choices)
    if exc.reason == "required":
        return SourceArgumentRequiredWithSuggestions(
            exc.field, "Select an EKM address", exc.choices
        )
    if exc.reason == "not_found":
        return SourceArgumentNotFoundWithSuggestions(exc.field, exc.value, exc.choices)
    return SourceArgumentException(exc.field, str(exc))


def _pick_city(
    response: Any, _year: int, _context: Any, *, city: str, **_: Any
) -> City:
    try:
        return resolve_name(parse_cities(response.json()), "city", city)
    except EkmAddressError as exc:
        raise _wcs_address_error(exc) from exc


def _pick_street(
    response: Any,
    _year: int,
    _context: Any,
    _city: City,
    *,
    street: str | None = None,
    **_: Any,
) -> Street:
    try:
        return resolve_name(parse_streets(response.json()), "street", street)
    except EkmAddressError as exc:
        raise _wcs_address_error(exc) from exc


def _street_when(*args: Any, **kwargs: Any) -> bool:
    try:
        return requires_street(*args, **kwargs)
    except EkmAddressError as exc:
        raise _wcs_address_error(exc) from exc


def build_retriever():
    """Use WCS lookups INSIDE each yearly request, never in prepare().

    YearlyRetriever passes (year, context) to Request; before-lookups append
    the freshly resolved City and Street objects for that exact year.
    """
    from waste_collection_schedule import retrievers

    return retrievers.YearlyRetriever(
        fetch=retrievers.Request(
            URL,
            params=event_params,
            before=(
                retrievers.Lookup(URL, params=city_params, pick=_pick_city),
                retrievers.Lookup(
                    URL, params=street_params, pick=_pick_street, when=_street_when
                ),
            ),
        ),
        rollover_month=12,
    )


def build_parser():
    """Require a valid current year; a not-yet-published next year is optional."""
    from waste_collection_schedule import parsers

    return parsers.EachResponse(parse_response, skip_failures_from=1)
