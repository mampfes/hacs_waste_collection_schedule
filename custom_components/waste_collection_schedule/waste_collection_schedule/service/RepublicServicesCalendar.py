"""RepublicServicesCalendar: provider retrieval and parsing using the shared verified HTTP session."""

from calendar import SUNDAY, Calendar
from datetime import UTC, date, datetime, timedelta
from math import ceil, isfinite
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

DAY = timedelta(days=1)
WEEK = 7 * DAY
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def _native(value, zone):
    """JS Date parses ISO dates at UTC midnight and unzoned times locally."""
    if isinstance(value, date):
        dt = datetime.combine(value, datetime.min.time(), UTC)
    else:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if len(value) == 10:
            dt = dt.replace(tzinfo=UTC)
    return (dt if dt.tzinfo else dt.replace(tzinfo=zone)).astimezone(zone)


def _sunday(day):
    return day - (day.isoweekday() % 7) * DAY


def _week(day):
    """Sunday-based recurrence week 1 contains January 1."""
    if day >= _sunday(date(day.year + 1, 1, 1)):
        return 1
    return 1 + (_sunday(day) - _sunday(date(day.year, 1, 1))) // WEEK


def _delay_week(dt):
    # areDatesInSameWeek counts elapsed milliseconds, including DST changes.
    jan = datetime(dt.year, 1, 1, tzinfo=dt.tzinfo)
    elapsed = (dt.timestamp() - jan.timestamp()) / 86400
    return dt.year, ceil((elapsed + jan.isoweekday() % 7 + 1) / 7)


def _number(value):
    try:
        return float(value or 0)
    except (ValueError, TypeError):
        return float("nan")


def _boundary(value, zone, fallback):
    # Comparisons against an invalid JS Date are false.
    if not value:
        return fallback
    try:
        return _native(value, zone).timestamp()
    except (ValueError, OverflowError):
        return fallback


# Browser time matters for JS native date parsing, the holiday cutoff and DST.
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


def _holidays(rows, now):
    # Keep the first record per date and line of business before normalizing case.
    groups = {}
    for row in rows:
        if row and row.get("LOB") and _native(row["date"], now.tzinfo) > now - 5 * DAY:
            groups.setdefault(row["date"], {}).setdefault(row["LOB"], row)
    return [
        (
            _native(key, now.tzinfo).astimezone(UTC).date(),
            {lob.lower(): row for lob, row in groups[key].items()},
        )
        for key in sorted(groups)
    ]


def _adjust(day, holidays, zone):
    # Cancel only the original pickup. Each delay checks the updated date.
    if any(
        row.get("description") == "Not Running"
        and instant.date() == _native(day, zone).date()
        for _, instant, row in holidays
    ):
        return None
    for holiday, instant, row in holidays:
        if (
            (row.get("description") or "").lower() == "one day delay"
            and day >= holiday
            and _delay_week(_native(day, zone)) == _delay_week(instant)
        ):
            day += DAY
    # Explicit moves run after all delays and never restart the delay pass.
    for holiday, _, row in holidays:
        if (
            day == holiday
            and day.weekday() != SUNDAY
            and row.get("serviceImpacted")
            and row.get("altPickUpDate")
            and (row.get("description") or "").lower() == "service moved"
        ):
            day = _native(row["altPickUpDate"], zone).astimezone(UTC).date()
    return day


def _dates(cart, weeks, now):
    pickups = cart.get("pickups")
    if pickups is None:
        pickups = cart
    offsets = [
        i % 7
        for i, name in enumerate(WEEKDAYS, 1)
        if _number(pickups.get(name + "Pickups")) > 0
    ]
    if not offsets or not cart.get("nextServiceDays"):
        return
    # nextServiceDays determines week parity, not the earliest possible pickup.
    anchor = _week(_native(min(cart["nextServiceDays"]), now.tzinfo).date())
    period = _number(cart.get("numberOfPickupsPeriodLength"))
    start = _boundary(cart.get("serviceStartDate"), now.tzinfo, float("-inf"))
    close = _boundary(cart.get("serviceCloseDate"), now.tzinfo, float("inf"))
    for week in weeks:
        # The first active weekday gates the whole week, Monday through Sunday.
        check = datetime.combine(week[offsets[0]], now.timetz()).timestamp()
        if start <= check <= close and (
            not period
            or not isfinite(period)
            or abs(_week(week[0]) - anchor) % period == 0
        ):
            for offset in offsets:
                yield week[offset]


def _schedule(assets, rows, now):
    end = now.date() + 182 * DAY
    holidays = _holidays(rows, now)
    calendar = Calendar(firstweekday=SUNDAY)
    for bucket in _BUCKETS:
        carts = assets.get(bucket)
        if not carts:
            continue
        # Month grids overlap. Keep the first visible version of each week.
        visible_from = now.date()
        rendered = {}
        while visible_from <= end:
            weeks = calendar.monthdatescalendar(visible_from.year, visible_from.month)
            last = weeks[-1][-1]
            seen = set()
            for cart in carts:
                if cart.get("onCallInd") or cart.get("linkedEligibilityFlag") in (
                    "N",
                    "X",
                ):
                    continue
                lob = (cart.get("containerCategory") or "residential").lower()
                if lob not in ("commercial", "industrial", "residential"):
                    continue
                relevant = [
                    (day, rendered.get(day) or _native(day, now.tzinfo), by_lob[lob])
                    for day, by_lob in holidays
                    if lob in by_lob
                ]
                for original in _dates(cart, weeks, now):
                    day = _adjust(original, relevant, now.tzinfo)
                    key = day, cart.get("productDescription")
                    if (
                        day
                        and visible_from <= day <= min(last, end)
                        and key not in seen
                    ):
                        seen.add(key)
                        yield day, cart
            # Republic writes local grid times back into visible holidays.
            # Later months compare these against date strings parsed at UTC midnight.
            for day, by_lob in holidays:
                if weeks[0][0] <= day <= last and bucket in by_lob:
                    rendered[day] = datetime.combine(day, now.timetz())
            visible_from = last + DAY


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
