"""RepublicServicesCalendar: provider retrieval and parsing using the shared verified HTTP session."""

from calendar import SUNDAY
from datetime import date, datetime, timedelta
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

DAY = timedelta(days=1)
WEEK = 7 * DAY
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def _sunday(day):
    return day - (day.isoweekday() % 7) * DAY


def _number(value):
    try:
        return float(value or 0)
    except (ValueError, TypeError):
        return float("nan")


def _boundary(value, fallback):
    try:
        return date.fromisoformat(value[:10]) if value else fallback
    except ValueError:
        return fallback


# Use the service address to determine today's date.
_ZONES = {
    "Pacific Standard Time": "America/Los_Angeles",
    "Mountain Standard Time": "America/Denver",
    "US Mountain Standard Time": "America/Phoenix",
    "Central Standard Time": "America/Chicago",
    "Eastern Standard Time": "America/New_York",
    "Alaskan Standard Time": "America/Anchorage",
    "Hawaiian Standard Time": "Pacific/Honolulu",
    "Atlantic Standard Time": "America/Puerto_Rico",
}
_BUCKETS = ("commercial", "residential", "industrial", "contract")


def _now(address):
    name = address.get("timeZoneName")
    zone = _ZONES.get((name or "").replace("Daylight", "Standard"), name)
    if zone:
        try:
            return datetime.now(ZoneInfo(zone))
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return datetime.now().astimezone()


def _holidays(rows):
    groups = {}
    for row in rows:
        if row and row.get("LOB"):
            day = date.fromisoformat(row["date"][:10])
            groups.setdefault(day, {}).setdefault(row["LOB"].lower(), row)
    return sorted(groups.items())


def _adjust(day, holidays):
    # Cancel only the original pickup. Each delay checks the updated date.
    if any(
        row.get("description") == "Not Running" and day == holiday
        for holiday, row in holidays
    ):
        return None
    for holiday, row in holidays:
        if (
            (row.get("description") or "").lower() == "one day delay"
            and day >= holiday
            and _sunday(day) == _sunday(holiday)
        ):
            day += DAY
    # Explicit moves run after all delays and never restart the delay pass.
    for holiday, row in holidays:
        if (
            day == holiday
            and day.weekday() != SUNDAY
            and row.get("serviceImpacted")
            and row.get("altPickUpDate")
            and (row.get("description") or "").lower() == "service moved"
        ):
            day = date.fromisoformat(row["altPickUpDate"][:10])
    return day


def _dates(cart, weeks):
    seeds = cart.get("nextServiceDays")
    if not seeds:
        return
    if (cart.get("numberOfPickupsPeriodUnit") or "").lower() not in ("w", "week"):
        for seed in seeds:
            yield date.fromisoformat(seed[:10])
        return

    pickups = cart.get("pickups")
    if pickups is None:
        pickups = cart
    offsets = [
        i % 7
        for i, name in enumerate(WEEKDAYS, 1)
        if _number(pickups.get(name + "Pickups")) > 0
    ]
    if not offsets:
        return
    # A delayed pickup can precede the next listed service week.
    anchor = _sunday(date.fromisoformat(min(seeds)[:10]))
    period = _number(cart.get("numberOfPickupsPeriodLength"))
    start = _boundary(cart.get("serviceStartDate"), date.min)
    close = _boundary(cart.get("serviceCloseDate"), date.max)
    for week in weeks:
        if period and isfinite(period) and ((week - anchor) // WEEK) % period:
            continue
        # The first active weekday gates the whole week, Monday through Sunday.
        if start <= week + offsets[0] * DAY <= close:
            for offset in offsets:
                yield week + offset * DAY


def _schedule(assets, rows, now):
    today = now.date()
    end = today + 182 * DAY
    # Include pickups delayed into this week. Filter only after holiday changes.
    first = _sunday(today) - WEEK
    holidays = _holidays(rows)
    # A pickup outside the forecast can be moved into it, even across weeks.
    move_weeks = {
        _sunday(day)
        for day, group in holidays
        if any(row.get("altPickUpDate") for row in group.values())
    }
    weeks = sorted(
        move_weeks.union(first + i * WEEK for i in range((end - first) // WEEK + 1))
    )
    for bucket in _BUCKETS:
        seen = set()
        for cart in assets.get(bucket) or []:
            if cart.get("onCallInd") or cart.get("linkedEligibilityFlag") in ("N", "X"):
                continue
            lob = (cart.get("containerCategory") or "residential").lower()
            if lob not in ("commercial", "industrial", "residential"):
                continue
            relevant = [(day, group[lob]) for day, group in holidays if lob in group]
            for original in _dates(cart, weeks):
                day = _adjust(original, relevant)
                key = day, cart.get("productDescription")
                if day and today <= day <= end and key not in seen:
                    seen.add(key)
                    yield day, cart


class _CalendarClient:
    _session: Any

    def __init__(self, street_address, method=1):
        self._street_address = street_address
        self._method = int(method)

    def retrieve(self):
        s = self._session
        r0 = s.get(
            "https://www.republicservices.com/api/v1/addresses",
            params={"addressLine1": self._street_address},
        )
        r0.raise_for_status()
        r0_data = r0.json().get("data")
        if not r0_data:
            raise SourceArgumentNotFound(
                "street_address",
                self._street_address,
                "No address found matching the provided street address.",
            )
        r0_json = r0_data[0]
        address_hash = r0_json["addressHash"]
        longitude = r0_json["longitude"]
        latitude = r0_json["latitude"]
        r1 = s.get(
            "https://www.republicservices.com/api/v1/publicPickup",
            params={"siteAddressHash": address_hash},
        )
        if r1.status_code == 404:
            raise SourceArgumentNotFound(
                "street_address",
                self._street_address,
                "Republic Services returned no pickup schedule for this address (HTTP 404).",
            )
        r1.raise_for_status()
        r1_data = r1.json().get("data")
        if r1_data is None:
            raise SourceArgumentNotFound(
                "street_address",
                self._street_address,
                "Republic Services does not provide schedule data via their API for this address. This is a known limitation for some service areas (e.g. parts of Massachusetts). Contact Republic Services directly for your collection schedule.",
            )
        services = {
            item["containerCategory"]
            for key, items in r1_data.items()
            if key != "isColaAccount" and isinstance(items, list)
            for item in items
        }
        lobs = sorted({service.lower() for service in services})
        r2 = s.post(
            "https://www.republicservices.com/api/v2/holidaySchedules/schedule",
            json={"latitude": latitude, "longitude": longitude, "lobs": lobs},
        )
        r2.raise_for_status()
        return r1, r2, r0_json

    def parse(self, raw):
        r1, r2, address = raw
        r1_data = r1.json()["data"]
        r2_data = r2.json().get("data") or []
        schedule = [
            {
                "date": day,
                "waste_type": item["wasteTypeDescription"],
                "waste_description": item["productDescription"],
            }
            for day, item in _schedule(r1_data, r2_data, _now(address))
        ]
        schedule.sort(key=lambda item: item["date"])
        entries = []
        if self._method == 1:
            for item in schedule:
                entries.append({"date": item["date"], "type": item["waste_type"]})
        elif self._method == 2:
            for item in schedule:
                if (
                    "YARD" in item["waste_description"]
                    or "ORGANICS" in item["waste_description"]
                ):
                    waste_type = "Yard Waste"
                elif "BULK SERVICE" in item["waste_description"]:
                    waste_type = "Bulk Waste"
                elif "RECYCLE" in item["waste_description"]:
                    waste_type = "Recycle"
                else:
                    waste_type = "Solid Waste"
                entries.append({"date": item["date"], "type": waste_type})
        return entries


class CalendarRetriever(RetrieverFunc):
    def __call__(self, source: BaseSource) -> Any:
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.retrieve()


class CalendarParser(Parser[list[dict[str, Any]]]):
    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        if source is None:
            raise ValueError("Calendar parser requires a source")
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.parse(response)
