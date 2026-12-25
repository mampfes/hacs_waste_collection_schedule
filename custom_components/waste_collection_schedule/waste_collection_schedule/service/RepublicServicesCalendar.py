"""RepublicServicesCalendar: provider retrieval and parsing using the shared verified HTTP session."""

from calendar import monthrange
from dataclasses import dataclass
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
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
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


@dataclass
class _Holiday:
    day: date
    rows: dict
    instant: datetime  # Initially UTC midnight, later the local grid cell time.


class _Calendar:
    def __init__(self, rows, now):
        if now.utcoffset() is None:
            raise ValueError("now must include the browser time zone")
        self.zone = now.tzinfo
        cutoff = (now - 5 * DAY).timestamp()
        groups = {}
        for row in rows:
            lob = row.get("LOB")
            if lob and _native(row["date"], self.zone).timestamp() > cutoff:
                groups.setdefault(row["date"], {}).setdefault(lob, row)
        self.holidays = []
        for key in sorted(groups):
            day = _native(key, self.zone).astimezone(UTC).date()
            # First row per spelling, then last spelling per lowercase key.
            by_category = {lob.lower(): row for lob, row in groups[key].items()}
            self.holidays.append(_Holiday(day, by_category, _native(day, self.zone)))

    def _adjust(self, day, relevant):
        local_day = _native(day, self.zone).date()
        # Cancellations apply once to the original date. Delays accumulate
        # chronologically, then moves apply to the resulting date.
        for holiday, row in relevant:
            if (
                row.get("description") == "Not Running"
                and holiday.instant.date() == local_day
            ):
                return None

        for holiday, row in relevant:
            if (row.get("description") or "").lower() != "one day delay":
                continue
            if day < holiday.day:
                continue
            if _delay_week(_native(day, self.zone)) == _delay_week(holiday.instant):
                day += DAY

        for holiday, row in relevant:
            if (
                day == holiday.day
                and day.isoweekday() != 7
                and row.get("serviceImpacted")
                and row.get("altPickUpDate")
                and (row.get("description") or "").lower() == "service moved"
            ):
                day = _native(row["altPickUpDate"], self.zone).astimezone(UTC).date()
        return day

    def _dates(self, cart, first, last, clock):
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
        anchor = _week(_native(min(cart["nextServiceDays"]), self.zone).date())
        period = _number(cart.get("numberOfPickupsPeriodLength"))
        # A zero or invalid period leaves all weeks eligible on the website.
        if not period or not isfinite(period):
            period = 1
        start = cart.get("serviceStartDate")
        close = cart.get("serviceCloseDate")
        lower = _boundary(start, self.zone, float("-inf"))
        upper = _boundary(close, self.zone, float("inf"))
        sunday = first
        while sunday <= last:
            # The first enabled weekday gates the entire week, Sunday last.
            check = datetime.combine(sunday + offsets[0] * DAY, clock).timestamp()
            if lower <= check <= upper and abs(_week(sunday) - anchor) % period == 0:
                for offset in offsets:
                    yield sunday + offset * DAY
            sunday += WEEK

    def month(self, carts, selected, category):
        """Build complete weeks and retain the first visible event per product."""
        selected = _native(selected, self.zone)
        clock = selected.timetz()
        first = _sunday(selected.date().replace(day=1))
        end = selected.date().replace(day=monthrange(selected.year, selected.month)[1])
        last = _sunday(end) + 6 * DAY
        events = []
        seen = set()
        for cart in carts:
            if cart.get("onCallInd") or cart.get("linkedEligibilityFlag") in ("N", "X"):
                continue
            lob = (cart.get("containerCategory") or "residential").lower()
            if lob not in ("commercial", "industrial", "residential"):
                continue
            relevant = [(h, h.rows[lob]) for h in self.holidays if lob in h.rows]
            product = cart.get("productDescription")
            for original in self._dates(cart, first, last, clock):
                day = self._adjust(original, relevant)
                if day is None:
                    continue
                if not first <= day <= last or (day, product) in seen:
                    continue
                seen.add((day, product))
                events.append((day, cart))

        # The website replaces visible holiday strings with local grid dates.
        # This changes the week comparison when navigating into the next month.
        for holiday in self.holidays:
            if first <= holiday.day <= last and category in holiday.rows:
                holiday.instant = datetime.combine(holiday.day, clock)
        return events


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


def _next(selected):
    first = selected.replace(day=1) + monthrange(selected.year, selected.month)[1] * DAY
    return first.replace(day=min(selected.day, monthrange(first.year, first.month)[1]))


def _schedule(assets, rows, now):
    end = now.date() + 182 * DAY
    # HACS aggregates all services. Start a fresh website calendar per tab.
    for bucket in _BUCKETS:
        carts = assets.get(bucket)
        if not carts:
            continue
        cal = _Calendar(rows, now)
        # Chrome initializes the empty grid before the address is supplied.
        # Only one populated render occurs before forward navigation.
        covered_through = now.date() - DAY
        selected = now
        while selected.date().replace(day=1) <= end:
            for day, cart in cal.month(carts, selected, bucket):
                # Keep the first visible grid for each day, including padded weeks.
                if covered_through < day <= end:
                    yield day, cart
            last = selected.date().replace(
                day=monthrange(selected.year, selected.month)[1]
            )
            covered_through = _sunday(last) + 6 * DAY
            selected = _next(selected)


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
        pickup, holidays, address = raw
        assets = pickup.json()["data"]
        rows = [row for row in holidays.json().get("data") or [] if row]
        entries = []
        for day, cart in _schedule(assets, rows, _now(address)):
            if self._method == 1:
                waste_type = cart["wasteTypeDescription"]
            elif self._method == 2:
                product = cart["productDescription"]
                if "YARD" in product or "ORGANICS" in product:
                    waste_type = "Yard Waste"
                elif "BULK SERVICE" in product:
                    waste_type = "Bulk Waste"
                elif "RECYCLE" in product:
                    waste_type = "Recycle"
                else:
                    waste_type = "Solid Waste"
            else:
                continue
            entries.append({"date": day, "type": waste_type})
        return sorted(entries, key=lambda entry: entry["date"])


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
