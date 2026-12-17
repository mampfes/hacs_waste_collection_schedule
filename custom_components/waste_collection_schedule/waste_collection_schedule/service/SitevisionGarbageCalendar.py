"""SitevisionGarbageCalendar retrieval and parsing, using the pipeline HTTP session."""

import re
from datetime import date, timedelta
from difflib import get_close_matches
from typing import Any

from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

MUNICIPALITIES = {
    "bracke": "https://www.vattenmiljoresurs.se/bracke/avfall-och-atervinning/avfallshamtning/nar-kommer-sopbilen",
    "berg": "https://www.vattenmiljoresurs.se/berg/avfall-och-atervinning/avfallshamtning/nar-kommer-sopbilen",
    "harjedalen": "https://www.vattenmiljoresurs.se/harjedalen/avfall-och-atervinning/avfallshamtning/nar-kommer-sopbilen",
}
_ADDRESS_KEY = "hamtstalle"
_TOWN_KEY = "ort"
_FREQUENCY_KEY = "tbfurenhkorlistarad_strtomningsfrekvenskod"
_MAX_SUGGESTIONS = 20


def _normalize(text: str) -> str:
    """Fold case, whitespace and the optional space in "24 A" / "24A"."""
    text = re.sub(r"\s+", " ", text.lower()).strip()
    return re.sub(r"(\d) (?=[a-zåäö]\b)", r"\1", text)


def _label(entry: dict[str, Any]) -> str:
    address = re.sub(r"\s+", " ", entry.get(_ADDRESS_KEY) or "").strip()
    town = (entry.get(_TOWN_KEY) or "").strip()
    return f"{address}, {town}" if town else address


def _matches(search: str, entry: dict[str, Any]) -> bool:
    """Match the listed address exactly, with or without its town."""
    address = _normalize(entry.get(_ADDRESS_KEY) or "")
    town = _normalize(entry.get(_TOWN_KEY) or "")
    return _normalize(search) in (address, f"{address}, {town}", f"{address} {town}")


def _street(text: str) -> str:
    """Return the part of an address before its house number or town."""
    return re.split(r"[\d,]", _normalize(text))[0].strip()


def _suggestions(search: str, entries: list[dict[str, Any]]) -> list[str]:
    """List the closest listed addresses, best first.

    A street the provider does not list falls back to similarly spelled ones.
    Within a street an exact address comes first, then the town given in
    *search*, then the nearest house numbers.
    """
    by_street: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        by_street.setdefault(_street(entry.get(_ADDRESS_KEY) or ""), []).append(entry)
    street = _street(search)
    streets = (
        [street]
        if street in by_street
        else get_close_matches(street, by_street, n=3, cutoff=0.7)
    )
    rest = _normalize(search)[len(street) :]
    number = re.search(r"\d+", rest)

    def rank(entry: dict[str, Any]) -> tuple[bool, bool, int, str]:
        numbers = re.findall(r"\d+", entry.get(_ADDRESS_KEY) or "")
        distance = (
            min((abs(int(n) - int(number.group())) for n in numbers), default=10**6)
            if number
            else 0
        )
        town = _normalize(entry.get(_TOWN_KEY) or "")
        return (
            not _matches(search, entry),
            not (town and town in rest),
            distance,
            _label(entry),
        )

    labels = [
        _label(entry) for name in streets for entry in sorted(by_street[name], key=rank)
    ]
    return list(dict.fromkeys(labels))[:_MAX_SUGGESTIONS]


def _same_house(search: str, entry: dict[str, Any]) -> bool:
    """Match on street and house number alone, reading "24 -26" as a range."""
    address = _normalize(entry.get(_ADDRESS_KEY) or "")
    if _street(search) != _street(address):
        return False
    wanted = [int(n) for n in re.findall(r"\d+", search)]
    listed = re.findall(r"(\d+)(?:\s*-\s*(\d+))?", address)
    return any(int(lo) <= n <= int(hi or lo) for lo, hi in listed for n in wanted)


def _find_entry(search: str, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the entry for *search*, or raise with suggestions if it is unclear.

    An exact address wins. Otherwise the entries for the same house number (and
    town, if given) are accepted as long as they all share one schedule.
    """
    query = _normalize(search)
    towns = {_normalize(entry.get(_TOWN_KEY) or "") for entry in entries} - {""}
    town = next(
        (
            name
            for name in sorted(towns, key=len, reverse=True)
            if re.search(rf"[\s,]{re.escape(name)}$", query)
        ),
        None,
    )
    house = query.removesuffix(town).rstrip(" ,") if town else query
    candidates = [
        entry
        for entry in entries
        if (town is None or _normalize(entry.get(_TOWN_KEY) or "") == town)
        and _same_house(house, entry)
    ]
    exact = next((entry for entry in entries if _matches(search, entry)), None)
    if exact is not None:
        # Only the same house number in another town can still be meant.
        candidates = [exact] + [
            entry
            for entry in candidates
            if _normalize(entry.get(_TOWN_KEY) or "")
            != _normalize(exact.get(_TOWN_KEY) or "")
        ]
    if not candidates:
        raise SourceArgumentNotFoundWithSuggestions(
            "street_address", search, _suggestions(search, entries)
        )
    if len({entry.get(_FREQUENCY_KEY) for entry in candidates}) > 1:
        raise SourceArgAmbiguousWithSuggestions(
            "street_address", search, _suggestions(search, entries)
        )
    return candidates[0]


def _collection_dates(freq_code: str) -> list[date]:
    """Return a year of collection dates for a provider frequency code.

    The code is ``h<interval><week><weekday>``, e.g. ``h222`` for every other
    week, even ISO weeks, Tuesday. For ``h4`` the week digit is taken as the ISO
    week modulo four; the provider's own page does not interpret that interval.
    """
    match = re.fullmatch(r"h([124])(\d)([1-7])", freq_code)
    if match is None:
        raise ValueError(
            f"The provider lists this address with the collection code '{freq_code}', which does not describe a weekly pattern. Please ask the provider for the dates."
        )
    interval, week, weekday = map(int, match.groups())
    today = date.today()
    days = (today + timedelta(days=offset) for offset in range(366))
    return [
        day
        for day in days
        if day.isoweekday() == weekday
        and day.isocalendar().week % interval == week % interval
    ]


class _CalendarClient:
    _session: Any

    def __init__(self, municipality: str, street_address: str):
        municipality = municipality.lower().strip()
        if municipality not in MUNICIPALITIES:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipality", municipality, list(MUNICIPALITIES.keys())
            )
        self._base_url = MUNICIPALITIES[municipality]
        self._street_address = street_address

    def retrieve(self) -> Any:
        session = self._session
        r = session.get(
            self._base_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20
        )
        r.raise_for_status()
        gc_idx = r.text.find("sv-garbage-collection")
        if gc_idx == -1:
            raise ValueError(
                "Could not locate the garbage-collection portlet on the provider page. The website layout may have changed."
            )
        match = re.search('data-cid="([^"]+)"', r.text[gc_idx : gc_idx + 600])
        if not match:
            raise ValueError(
                "Could not extract the portlet target ID from the provider page. The website layout may have changed."
            )
        target = match.group(1)
        ajax_url = f"{self._base_url}?sv.target={target}&sv.{target}.route=/allAddresses&svAjaxReqParam=ajax"
        r2 = session.get(
            ajax_url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json",
                "Referer": self._base_url,
            },
            timeout=20,
        )
        r2.raise_for_status()
        return r2

    def parse(self, r2):
        entry = _find_entry(self._street_address, r2.json().get("allAddresses", []))
        return [
            {"date": day, "type": "Hushållsavfall"}
            for day in _collection_dates(entry.get(_FREQUENCY_KEY) or "")
        ]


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
