"""Curbside trash and recycling for Howard County, Maryland."""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, ClassVar, NamedTuple, TypedDict, final

from bs4 import BeautifulSoup, Tag
from waste_collection_schedule import recurrence
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentException,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import HtmlParser, NamedResponses
from waste_collection_schedule.preprocessors import ExplodeList
from waste_collection_schedule.response_shape import ResponseShapeError
from waste_collection_schedule.retrievers import (
    FanOutRetriever,
    Lookup,
    Request,
    Response,
)
from waste_collection_schedule.service.HtmlForms import form_values
from waste_collection_schedule.transformers import JsonTransformer

_TITLE = "Howard County, MD"
_SITE = "https://www.howardcountymd.gov"
_EXPLORER = "https://data.howardcountymd.gov/DataExplorer"
_SEARCH = f"{_EXPLORER}/Search.aspx?Application=TrashRecycling"
_HOLIDAYS = f"{_SITE}/bureau-environmental-services/holidayinclement-weather-trash-recycling-schedule"
_SEARCH_BUTTON = "ctl00$ContentPlaceHolder1$btnSearch"
_FIELDS = {
    "ContentPlaceHolder1_lnkTrashDay": wt.GENERAL_WASTE,
    "ContentPlaceHolder1_lnkRecyclingDay": wt.RECYCLABLES,
}
_ADDRESS_ID = "ContentPlaceHolder1_lbl_Address"
_SERVICE_ID = "ContentPlaceHolder1_lbl_TrashServiceSummary"
_RESULT_SELECTOR = ", ".join(
    f"#{field}" for field in (_ADDRESS_ID, _SERVICE_ID, *_FIELDS)
)
_STREET_TYPES = {
    "ALLEY": "ALY",
    "AVENUE": "AVE",
    # Both BLV and BLVD must match the prefix sent to FetchAddress.
    "BOULEVARD": "BLV",
    "BLVD": "BLV",
    "CIRCLE": "CIR",
    "COURT": "CT",
    "DRIVE": "DR",
    "HIGHWAY": "HWY",
    "LANE": "LN",
    "PARKWAY": "PKWY",
    "PLACE": "PL",
    "RIDGE": "RDG",
    "ROAD": "RD",
    "SQUARE": "SQ",
    "STREET": "ST",
    "TERRACE": "TER",
    "TRAIL": "TRL",
}
_DIRECTIONS = frozenset({"N", "NE", "E", "SE", "S", "SW", "W", "NW"})
_RECORD = re.compile(r"\s+\[record ([0-9]+)\]$", re.I)
_ZIP = re.compile(r"\b([0-9]{5})(?:-[0-9]{4})?$")
_DATE = re.compile(r"\b([A-Za-z]+)\s+([0-9]{1,2}),\s*(20[0-9]{2})\b")
_SLIDE = re.compile(r"\b([a-z]+)\s+collections?\s+slide\s+to\s+([a-z]+)\b", re.I)


class _Address(NamedTuple):
    street: str
    city: str
    zip_code: str
    key: str


def _street_key(street: str) -> str:
    parts = street.upper().replace(".", "").split()
    # Keep the house number and at least one word of the street name intact.
    suffix = len(parts) - (2 if parts and parts[-1] in _DIRECTIONS else 1)
    if suffix >= 2:
        parts[suffix] = _STREET_TYPES.get(parts[suffix], parts[suffix])
    return " ".join(parts)


def _address_parts(address: str) -> tuple[str, str, str, str]:
    address = address.strip()
    record = _RECORD.search(address)
    if record:
        address = address[: record.start()]
    street, _, locality = address.partition(",")
    prefix = _street_key(street)
    if not re.fullmatch(r"[0-9]+[A-Z]?\s+\S.*", prefix):
        raise SourceArgumentException(
            "address", "Enter a house number and street name."
        )
    locality = locality.strip()
    zip_match = _ZIP.search(locality)
    city = locality[: zip_match.start()] if zip_match else locality
    if re.search(r"[0-9]", city):
        raise SourceArgumentException("address", "Enter a valid five-digit ZIP code.")
    city = re.sub(r"(?:^|[\s,])(?:MD|MARYLAND)$", "", city.strip(), flags=re.I)
    return (
        prefix,
        city.strip(" ,").upper(),
        zip_match[1] if zip_match else "",
        record[1] if record else "",
    )


def _lookup_payload(_form: dict[str, str], *, address: str) -> dict[str, str]:
    street = _address_parts(address)[0]
    # Search a shared prefix before exact matching, even with a trailing direction.
    name, _, last = street.rpartition(" ")
    base = name if last in _DIRECTIONS else street
    if base.endswith(" RDG"):
        # Some suffixless street names literally end in RIDGE.
        return {"prefix": base.removesuffix("DG")}
    if base.endswith(" BLV"):
        return {"prefix": base}
    return {"prefix": street}


def _pick_address(
    response: Response, _form: dict[str, str], *, address: str
) -> _Address:
    prefix, city, zip_code, key = _address_parts(address)
    payload = response.json()
    rows = payload.get("d") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        raise ResponseShapeError(_TITLE, "Missing Howard County address suggestions")

    candidates: dict[str, _Address] = {}
    for row in rows:
        parts = row.rsplit("-", 7) if isinstance(row, str) else []
        if len(parts) != 8 or not parts[3].isdigit():
            raise ResponseShapeError(
                _TITLE, "Unrecognized Howard County address suggestion"
            )
        candidate = _Address(*parts[:4])
        candidates[candidate.key] = candidate

    matches = [
        candidate
        for candidate in candidates.values()
        if _street_key(candidate.street) == prefix
        and (not key or candidate.key == key)
        and (not zip_code or candidate.zip_code == zip_code)
        and (not city or candidate.city.upper() == city)
    ]
    if len(matches) == 1:
        return matches[0]

    # Identical labels need a stable choice even if the lookup order changes.
    choices = matches or list(candidates.values())[:8]
    labels = [f"{item.street}, {item.city}, {item.zip_code}" for item in choices]
    counts = Counter(labels)
    suggestions = [
        f"{label} [record {item.key}]" if counts[label] > 1 else label
        for label, item in zip(labels, choices, strict=True)
    ]
    if matches:
        raise SourceArgAmbiguousWithSuggestions("address", address, suggestions)
    if suggestions:
        raise SourceArgumentNotFoundWithSuggestions("address", address, suggestions)
    raise SourceArgumentNotFound("address", address)


def _search_form(response: Response, *, address: str) -> dict[str, str]:
    _address_parts(address)
    form = BeautifulSoup(response.text, "html.parser").select_one("form#form1")
    if form is None:
        raise ResponseShapeError(_TITLE, "Missing Howard County address search form")
    fields = form_values(form, _SEARCH_BUTTON)
    if (
        _SEARCH_BUTTON not in fields
        or "ctl00$ContentPlaceHolder1$hfPKAddress" not in fields
    ):
        raise ResponseShapeError(_TITLE, "Missing Howard County search form fields")
    return fields


def _submit_fields(
    form: dict[str, str], selected: _Address, **_: Any
) -> dict[str, str]:
    return {
        **form,
        "ctl00$ContentPlaceHolder1$hfPKAddress": selected.key,
        "ctl00$ContentPlaceHolder1$txtSearch": selected.street,
    }


def _pickup_weekdays(tags: Sequence[Tag], address: str) -> dict[str, set[int]]:
    values = {str(tag.get("id")): tag.get_text(" ", strip=True) for tag in tags}
    if _street_key(values.get(_ADDRESS_ID, "")) != _address_parts(address)[0]:
        raise ResponseShapeError(
            _TITLE, "Howard County returned a different or missing address"
        )

    days = {}
    for field, waste_type in _FIELDS.items():
        value = values.get(field, "")
        if not value or value.casefold() in {"n/a", "none", "no service"}:
            continue
        weekdays = set()
        for token in re.split(r"[\s,;/]+", value):
            weekday = recurrence.weekday(token, "en")
            if weekday is None:
                raise ResponseShapeError(
                    _TITLE, "Unrecognized Howard County pickup weekday"
                )
            weekdays.add(weekday)
        days[waste_type.id] = weekdays
    if not days:
        if values.get(_SERVICE_ID, "").casefold() in {"", "label"}:
            raise ResponseShapeError(
                _TITLE, "Missing Howard County curbside service details"
            )
        raise SourceArgumentException(
            "address",
            "The county lists no curbside trash or recycling schedule for this address.",
        )
    return days


def _holiday_date(label: str) -> date:
    match = _DATE.search(label)
    month = recurrence.month(match[1][:3], "en", abbreviated=True) if match else None
    if match is None or month is None:
        raise ResponseShapeError(
            _TITLE, "Missing date in the Howard County holiday table"
        )
    try:
        return date(int(match[3]), month, int(match[2]))
    except ValueError as error:
        raise ResponseShapeError(
            _TITLE, "Invalid date in the Howard County holiday table"
        ) from error


def _holiday_shifts(tables: Sequence[Tag]) -> dict[date, date]:
    shifts: dict[date, date] = {}
    # Monday holidays can still move Friday pickups to Saturday.
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    found_row = False
    for table in tables:
        headings = [
            cell.get_text(" ", strip=True).casefold() for cell in table.select("th")
        ]
        if "holiday" not in headings or "curbside collections" not in headings:
            continue
        for row in table.select("tr"):
            cells = row.find_all("td", recursive=False)
            if not cells:
                continue
            if len(cells) != len(headings):
                raise ResponseShapeError(
                    _TITLE, "Unexpected Howard County holiday table row"
                )
            holiday = _holiday_date(
                cells[headings.index("holiday")].get_text(" ", strip=True)
            )
            found_row = True
            if holiday < week_start:
                continue
            rule = cells[headings.index("curbside collections")].get_text(
                " ", strip=True
            )
            if rule.casefold().rstrip(".") == "no change to collections":
                continue
            pairs = _SLIDE.findall(rule)
            if not pairs or _SLIDE.sub("", rule).strip(" \t\r\n.;,"):
                raise ResponseShapeError(
                    _TITLE, "Unrecognized Howard County holiday rule"
                )
            for before, after in pairs:
                original = recurrence.weekday(before, "en")
                replacement = recurrence.weekday(after, "en")
                if original is None or replacement is None:
                    raise ResponseShapeError(
                        _TITLE, "Invalid weekday in Howard County holiday rule"
                    )
                scheduled = recurrence.next_weekday(original, on_or_after=holiday)
                moved = recurrence.next_weekday(replacement, on_or_after=scheduled)
                if shifts.setdefault(scheduled, moved) != moved:
                    raise ResponseShapeError(
                        _TITLE, "Conflicting Howard County holiday rules"
                    )
    if not found_row:
        raise ResponseShapeError(
            _TITLE, "Could not find the Howard County holiday schedule"
        )
    return shifts


class _Pickup(TypedDict):
    date: date
    waste_type: str


def _collection_records(
    record: Mapping[str, Any], source: BaseSource | None
) -> list[_Pickup]:
    if source is None:
        raise ResponseShapeError(_TITLE, "Missing Howard County source arguments")
    days = _pickup_weekdays(record["service"], source.params["address"])
    shifts = _holiday_shifts(record["holidays"])
    today = date.today()
    end = today + timedelta(weeks=12)
    pickups: list[_Pickup] = []
    for waste_type, weekdays in days.items():
        ordinary = {
            day
            for weekday in weekdays
            for day in recurrence.recurring_within(
                recurrence.next_weekday(weekday, on_or_after=today),
                recurrence.WEEKLY,
                not_before=today,
                until=end - timedelta(days=1),
            )
        }
        moved = {
            replacement
            for original, replacement in shifts.items()
            if original.weekday() in weekdays and today <= replacement < end
        }
        pickups.extend(
            {"date": day, "waste_type": waste_type}
            for day in sorted((ordinary - shifts.keys()) | moved)
        )
    return pickups


@final
class Source(BaseSource):
    TITLE = _TITLE
    DESCRIPTION = "Howard County, Maryland curbside trash and recycling schedules."
    URL = f"{_SITE}/trash-recycling"
    COUNTRY = "us"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@sclutzo"]
    PARAMS = (street_address(),)
    WASTE_TYPES: ClassVar[list[wt.WasteType]] = list(_FIELDS.values())
    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter the house number and street name, including any leading direction. "
            "Include the street type only if the street has one. For example, enter "
            "8156 Main St, 21043. Add a comma and ZIP code to distinguish "
            "multiple matches. Use the city shown by the county lookup if including one. "
            "Only curbside trash and recycling are supported. Future dates use the regular "
            "schedule where the county has yet to publish a holiday adjustment."
        )
    }
    TEST_CASES: ClassVar[dict[str, dict[str, str]]] = {
        "Cherry Brae sales model": {"address": "11935 Simpson Road, 21029"},
        "Historic Ellicott City bookstore": {"address": "8156 Main St, 21043"},
    }
    ERROR_TEST_CASES: ClassVar[dict[str, dict[str, str]]] = {
        "County office without curbside service": {
            "address": "3430 Court House Dr, 21043"
        },
    }

    retrieve = FanOutRetriever(
        prepare=Request(
            _SEARCH,
            method="POST",
            before=(
                Lookup(_SEARCH, pick=_search_form),
                Lookup(
                    f"{_EXPLORER}/Search.aspx/FetchAddress",
                    method="POST",
                    json=_lookup_payload,
                    pick=_pick_address,
                ),
            ),
            data=_submit_fields,
        ),
        targets=lambda _source, _response: (_HOLIDAYS,),
        fetch=Request(lambda url, *_keys, **_params: url),
        include_prepared=True,
    )
    parse = NamedResponses(
        {"service": HtmlParser(_RESULT_SELECTOR), "holidays": HtmlParser("table")}
    )
    preprocess = ExplodeList(_collection_records)
    transform = JsonTransformer(
        date_key="date",
        type_key="waste_type",
        type_value_map={waste_type.id: waste_type for waste_type in _FIELDS.values()},
    )
