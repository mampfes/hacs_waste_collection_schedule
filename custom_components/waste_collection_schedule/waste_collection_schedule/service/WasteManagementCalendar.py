"""Waste Management guest calendar retrieval; no login is required."""

from __future__ import annotations

import datetime
import re
from typing import Any

from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentRequired,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import Request, RetrieverFunc

_REST_BASE = "https://rest-api.wm.com/"
_TIMEOUT = 30
# WM's guest API occasionally returns one of these under load. Asking again keeps
# such a blip from failing the whole fetch.
_RETRY_STATUS_CODES = (502, 503, 504)
_MAX_RETRIES = 3
_RETRY_DELAY = 5
_API_KEY_GUEST = "498C9CEE262DA37A80AA"
_API_KEY_HOLIDAYS = "C2068E03CB6B73D4FEBA"
# Account states wm.com treats as usable (a closed one is not in this list).
_ACTIVE_STATUSES = ("ACTIVE", "BNKPCYACTV", "BNKPCYCAN", "CUTOFF")
_MULTIPLE_ACCOUNTS_REASON = "WM found multiple accounts matching this address. Enter the Customer ID shown on your WM bill."
_HOLIDAY_DATE_RE = re.compile(
    "\\d{1,2}/\\d{1,2}(?:/(?:\\d{4}|\\d{2}))?|\\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\\s+\\d{1,2}(?:st|nd|rd|th)?(?:,\\s*\\d{4})?",
    re.IGNORECASE,
)
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_DELAY_RE = re.compile(
    "(?:(?P<before>\\d+)(?: days?)? delay(?:ed|s)?|delay(?:ed|s)?(?: of| by)?(?: up to)?\\s+(?:(?P<after>\\d+)|(?P<word>"
    + "|".join(_NUMBER_WORDS)
    + "))\\b(?: days?)?)",
    re.IGNORECASE,
)
# Structured delay length, as given in holidayData[].resiHolidayDelayType,
# e.g. "1 Day Delay". Preferred over parsing the prose notice.
_DELAY_TYPE_RE = re.compile("(\\d+)\\s*day", re.IGNORECASE)
# Phrases WM uses when a delay covers the whole holiday week rather than the
# holiday date alone. Without one of these only the holiday date is shifted,
# which is the conservative reading.
_WEEK_SCOPE_RE = re.compile(
    "holiday week|weekday collections|rest of the week|remainder of the week|entire week|all week",
    re.IGNORECASE,
)
HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "Enter your WM service address. No account is needed — this uses the same guest lookup as wm.com/us/en/mywm/my-services/view-pickup-eta."
}
PARAM_DESCRIPTIONS = {
    "en": {
        "street": "Street address (e.g. '123 Main St')",
        "city": "City name",
        "state": "Two-letter state code (e.g. 'MI')",
        "zip_code": "5-digit ZIP code",
        "country": "Country code — 'US' or 'CA' (default: US)",
    }
}
PARAM_TRANSLATIONS = {
    "en": {
        "street": "Street Address",
        "city": "City",
        "state": "State",
        "zip_code": "ZIP Code",
        "country": "Country",
    }
}


def _guest_headers(api_key: str) -> dict[str, str]:
    return {
        "accept": "application/json, text/plain, */*",
        "apiKey": api_key,
        "origin": "https://www.wm.com",
        "referer": "https://www.wm.com/",
    }


def _get(source: BaseSource, url: str, **request: Any) -> Any:
    """GET from WM. The caller checks the status, as some errors are an answer."""
    return Request(
        url,
        retry_if=lambda response: response.status_code in _RETRY_STATUS_CODES,
        retries=_MAX_RETRIES,
        retry_delay=_RETRY_DELAY,
        raise_for_status=False,
        **request,
    )(source)


def _to_ezpay_id(customer_id: str) -> str | None:
    """
    Convert a Customer ID as printed on a WM bill into the ezpayId to search.

    Same normalisation as wm.com: drop the dashes and pad with zeros to 15
    digits. Returns None if the value cannot be a Customer ID.
    """
    digits = re.sub(r"[\s-]", "", customer_id)
    if not re.fullmatch(r"\d{1,15}", digits):
        return None
    return digits.zfill(15)


def _select_account(accounts: list[dict]) -> str | None:
    """
    Pick the account to use from the matches, or None if it is ambiguous.

    Closed accounts are ignored while a usable one exists, and residential
    accounts are preferred over other lines of business.
    """
    candidates = [
        a for a in accounts if (a.get("status") or "").upper() in _ACTIVE_STATUSES
    ] or accounts
    candidates = [
        a for a in candidates if a.get("lineOfBusiness") == "RESIDENTIAL"
    ] or candidates
    ids = {a["ezpayId"] for a in candidates}
    return ids.pop() if len(ids) == 1 else None


def _holiday_shifts(
    holiday_dt: datetime.datetime, offset: int, whole_week: bool
) -> dict[datetime.datetime, datetime.datetime]:
    """
    Expand one holiday into the per-day shifts it causes.

    A holiday falling at the weekend is observed on the adjacent weekday:
    Saturday on the Friday before, Sunday on the Monday after.

    ``whole_week`` reflects what WM's own notice says about scope. When the
    notice states that service during the holiday week is delayed, every
    remaining weekday in that week moves, so a Thursday holiday with a one day
    delay sends Thursday to Friday and Friday to Saturday while Monday through
    Wednesday are untouched. Otherwise only the holiday date itself moves.
    """
    cursor = holiday_dt
    if cursor.weekday() == 5:
        cursor -= datetime.timedelta(days=1)
    elif cursor.weekday() == 6:
        cursor += datetime.timedelta(days=1)
    if not whole_week:
        return {cursor: cursor + datetime.timedelta(days=offset)}
    shifts: dict[datetime.datetime, datetime.datetime] = {}
    while cursor.weekday() < 5:
        shifts[cursor] = cursor + datetime.timedelta(days=offset)
        cursor += datetime.timedelta(days=1)
    return shifts


def _delay_offset(entry: dict) -> int | None:
    """
    Determine the delay length in days for one holidayData entry.

    Prefers the structured ``resiHolidayDelayType`` field ("1 Day Delay") and
    falls back to the delay phrase inside the prose notice.
    """
    m = _DELAY_TYPE_RE.search(entry.get("resiHolidayDelayType") or "")
    if m:
        return int(m.group(1))
    text = entry.get("resiHolidayHours") or entry.get("holidayHours") or ""
    m = _DELAY_RE.search(text)
    if not m:
        return None
    digits = m.group("before") or m.group("after")
    if digits:
        return int(digits)
    return _NUMBER_WORDS.get((m.group("word") or "").lower(), 1)


def _parse_holiday_message(
    message: str, today: datetime.date | None = None
) -> dict[datetime.datetime, datetime.datetime]:
    """
    Parse a WM holiday text message into a mapping of
    original_date -> adjusted_date.

    WM returns human-readable strings such as:
      "Due to the Thanksgiving holiday, your service on 11/24 will be on
       a 1 day delay."

    ``today`` is the reference date used to resolve messages that omit the
    year; it defaults to the current date and exists so tests can pin it.
    """
    if today is None:
        today = datetime.date.today()
    date_spans: list[tuple[datetime.datetime, int, int]] = []
    for m in _HOLIDAY_DATE_RE.finditer(message):
        raw = m.group()
        try:
            if "/" in raw:
                has_year = raw.count("/") == 2
                if has_year:
                    year_format = "%y" if len(raw.rsplit("/", 1)[1]) == 2 else "%Y"
                    dt = datetime.datetime.strptime(raw, f"%m/%d/{year_format}")
                else:
                    dt = datetime.datetime.strptime(raw, "%m/%d").replace(
                        year=today.year
                    )
            else:
                raw = re.sub("(\\d)(?:st|nd|rd|th)\\b", "\\1", raw)
                has_year = "," in raw
                date_format = "%B %d, %Y" if has_year else "%B %d"
                dt = datetime.datetime.strptime(raw, date_format)
                if not has_year:
                    dt = dt.replace(year=today.year)
            if not has_year and dt.date() + datetime.timedelta(days=6) < today:
                dt = dt.replace(year=today.year + 1)
        except ValueError:
            continue
        date_spans.append((dt, m.start(), m.end()))
    result: dict[datetime.datetime, datetime.datetime] = {}
    for i, (dt, _start, end) in enumerate(date_spans):
        next_start = date_spans[i + 1][1] if i + 1 < len(date_spans) else len(message)
        segment = message[end:next_start]
        delay_match = _DELAY_RE.search(segment)
        if not delay_match:
            continue
        digits = delay_match.group("before") or delay_match.group("after")
        if digits:
            offset = int(digits)
        else:
            offset = _NUMBER_WORDS.get((delay_match.group("word") or "").lower(), 1)
        if "weekday collections" in segment.lower():
            result.update(_holiday_shifts(dt, offset, whole_week=True))
        else:
            result[dt] = dt + datetime.timedelta(days=offset)
    return result


class _CalendarClient:
    _source: BaseSource

    def __init__(
        self,
        street: str,
        city: str,
        state: str,
        zip_code: str,
        country: str = "US",
        customer_id: str | None = None,
    ) -> None:
        self._customer_id = str(customer_id or "").strip()
        self._street = street
        self._city = city
        self._state = state
        self._zip_code = zip_code
        self._country = country.upper()

    def _search_account(self, source: BaseSource) -> str:
        """
        Step 1: Resolve the service address to a hashed ezpayId token.
        Returns the ezpayId string used in all subsequent API calls.

        With a Customer ID the account is looked up directly, which is the only
        way in when WM reports several accounts for one address.
        """
        if self._customer_id:
            return self._search_customer_id(source)
        resp = _get(
            source,
            _REST_BASE + "account/search",
            params={
                "street": self._street,
                "city": self._city,
                "state": self._state,
                "country": self._country,
                "address": f"{self._street}, {self._city}, {self._state}",
                "postalCode": self._zip_code,
                "lang": "en_US",
            },
            headers=_guest_headers(_API_KEY_GUEST),
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        body = {} if resp.status_code == 204 or not resp.content else resp.json()
        # Several matches come back as HTTP 206 with no account list at all.
        if (body.get("accountsError") or {}).get("Error") == "Narrow Search":
            raise SourceArgumentRequired("customer_id", _MULTIPLE_ACCOUNTS_REASON)
        accounts = body.get("accounts") or []
        if not accounts:
            raise SourceArgumentNotFound(
                "street",
                self._street,
                "No WM account found for this address. Check that the street, city, state, and ZIP are correct.",
            )
        ezpay_id = _select_account(accounts)
        if ezpay_id is None:
            raise SourceArgumentRequired("customer_id", _MULTIPLE_ACCOUNTS_REASON)
        return ezpay_id

    def _search_customer_id(self, source: BaseSource) -> str:
        not_found = SourceArgumentNotFound(
            "customer_id",
            self._customer_id,
            "WM found no account for this Customer ID. Check the number on your WM bill.",
        )
        ezpay_id = _to_ezpay_id(self._customer_id)
        if ezpay_id is None:
            raise not_found
        resp = _get(
            source,
            _REST_BASE + "account/search",
            params={"ezpayId": ezpay_id, "lang": "en_US"},
            headers=_guest_headers(_API_KEY_GUEST),
            timeout=_TIMEOUT,
        )
        # WM answers an ID it does not accept with 400, or with a 403 from its API
        # gateway. Other 403s (the CDN blocking the client) are left as errors.
        if resp.status_code in (204, 400) or (
            resp.status_code == 403 and "explicit deny" in resp.text
        ):
            raise not_found
        resp.raise_for_status()
        accounts = (resp.json() if resp.content else {}).get("accounts") or []
        if not accounts:
            raise not_found
        return accounts[0]["ezpayId"]

    def _get_services(self, source: BaseSource, ezpay_id: str) -> list[dict]:
        """
        Step 2: List the waste collection services on this account.
        Returns a list of service dicts with at least 'serviceId' and
        'serviceDescription'.
        """
        resp = _get(
            source,
            _REST_BASE + f"account/{ezpay_id}/services",
            params={"lang": "en_US", "serviceChangeEligibility": "Y"},
            headers=_guest_headers(_API_KEY_GUEST),
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        if resp.status_code == 204 or not resp.content:
            return []
        return resp.json().get("services") or []

    def _get_pickup_info(
        self, source: BaseSource, ezpay_id: str, service_id: str
    ) -> Any:
        """
        Step 3: Fetch pickup dates for one service.
        Returns a list of (waste_type_name, waste_stream_code, date) tuples.
        """
        resp = _get(
            source,
            _REST_BASE + f"account/{ezpay_id}/services/{service_id}/pickupinfo",
            params={"lang": "en_US", "checkAlerts": "Y"},
            headers=_guest_headers(_API_KEY_GUEST),
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        return resp

    def _parse_pickup_info(self, resp):
        if resp.status_code == 204 or not resp.content:
            return []
        body = resp.json()
        results: list[tuple[str, str, datetime.date]] = []
        waste_streams: dict = (body.get("data") or {}).get("wasteStreams") or {}
        for stream_code, stream_data in waste_streams.items():
            for svc in stream_data.get("services") or []:
                name: str = (
                    svc.get("containerType") or stream_code.replace("_", " ").title()
                )
                pickup_dates: list[str] = (svc.get("pickupScheduleInfo") or {}).get(
                    "pickupDates"
                ) or []
                for date_str in pickup_dates:
                    try:
                        date = datetime.datetime.strptime(date_str, "%m-%d-%Y").date()
                    except ValueError:
                        continue
                    results.append((name, stream_code, date))
        return results

    def _get_holiday_adjustments(self, source: BaseSource) -> Any:
        """
        Step 4: Fetch upcoming holiday schedule shifts for this address.
        """
        resp = _get(
            source,
            _REST_BASE + "holidays",
            params={
                "lang": "en_US",
                "street": self._street,
                "city": self._city,
                "state": self._state,
                "postalCode": self._zip_code,
                "country": self._country,
                "type": "upcoming",
            },
            headers=_guest_headers(_API_KEY_HOLIDAYS),
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        return resp

    def _parse_holiday_adjustments(self, resp):
        if resp.status_code == 204 or not resp.content:
            return {}
        adjustments: dict[datetime.datetime, datetime.datetime] = {}
        for holiday in resp.json().get("holidayData") or []:
            # Preferred path: WM gives the holiday date and the delay length as
            # structured fields. The prose notice routinely omits the date
            # altogether ("Service(s) scheduled during the holiday week will be
            # delayed by one day"), leaving the text parser with nothing to
            # anchor a shift to.
            raw_date = holiday.get("holidayDate") or ""
            offset = _delay_offset(holiday)
            msg = holiday.get("resiHolidayHours") or holiday.get("holidayHours") or ""
            if raw_date and offset:
                try:
                    holiday_dt = datetime.datetime.strptime(raw_date, "%Y-%m-%d")
                except ValueError:
                    holiday_dt = None
                if holiday_dt is not None:
                    adjustments.update(
                        _holiday_shifts(
                            holiday_dt,
                            offset,
                            whole_week=bool(_WEEK_SCOPE_RE.search(msg)),
                        )
                    )
                    continue
            # Fallback for payloads carrying only a prose notice with the date
            # embedded in it.
            if msg:
                adjustments.update(_parse_holiday_message(msg))
        return adjustments

    def retrieve(self) -> Any:
        source = self._source
        ezpay_id = self._search_account(source)
        services = self._get_services(source, ezpay_id)
        if not services:
            raise SourceArgumentNotFound(
                "street", self._street, "No active WM services found for this address."
            )
        responses = []
        for svc in services:
            service_id = str(svc["serviceId"])
            responses.append(self._get_pickup_info(source, ezpay_id, service_id))
        holidays = self._get_holiday_adjustments(source)
        return responses, holidays

    def parse(self, response):
        responses, holidays = response
        raw = [item for resp in responses for item in self._parse_pickup_info(resp)]
        if not raw:
            raise SourceArgumentNotFound(
                "street",
                self._street,
                "No upcoming pickup dates found for this address.",
            )
        holiday_map = self._parse_holiday_adjustments(holidays)
        entries: list[dict] = []
        for name, stream_code, pickup_date in raw:
            final_date = pickup_date
            if holiday_map:
                as_dt = datetime.datetime(
                    pickup_date.year, pickup_date.month, pickup_date.day
                )
                if as_dt in holiday_map:
                    final_date = holiday_map[as_dt].date()
            entries.append({"date": final_date, "type": stream_code, "label": name})
        return entries


class CalendarRetriever(RetrieverFunc):
    def __call__(self, source: BaseSource) -> Any:
        client = _CalendarClient(**source.params)
        client._source = source
        return client.retrieve()


class CalendarParser(Parser[list[dict[str, Any]]]):
    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        if source is None:
            raise ValueError("Calendar parser requires a source")
        client = _CalendarClient(**source.params)
        client._source = source
        return client.parse(response)
