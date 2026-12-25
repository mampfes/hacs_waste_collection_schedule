"""ZVO Entsorgung - Zweckverband Ostholstein calendar retriever.

The provider serves its calendar from two APIs. ``/api/wastecollection`` is the
one this source used to read: it still answers, but it stopped taking new dates
at the end of 2026. The calendar on the website now comes from
``/api/wastecollectionNEW/calendar``, which publishes one year at a time through
a city -> district -> street -> house number cascade. Both are read, so the
remaining dates of the year that is running and the dates of the year that has
just been published are both in the calendar.
"""

from datetime import date
from typing import TYPE_CHECKING, Any

import requests as _plain_requests
from curl_cffi.requests import RequestsError as _CurlRequestsError

from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

API_URL = "https://www.zvo.com/api/wastecollection"
CALENDAR_URL = "https://www.zvo.com/api/wastecollectionNEW/calendar"

# The calendar API's own keys. Two keys can share one label: the 2-weekly and
# the 4-weekly residual bin are the same waste type on a different cycle.
LABEL_BY_KEY = {
    "yellow": "Gelbe Tonne",
    "bio": "Biotonne",
    "residual2w": "Restmülltonne",
    "residual4w": "Restmülltonne",
    "paper": "Papiertonne",
    "christmasTree": "Tannenbaumabfuhr",
}

LEGACY_LABELS = ("Gelbe Tonne", "Biotonne", "Restmülltonne")


def _payload(response: Any) -> Any:
    response.raise_for_status()
    return response.json()


def _match(items: list[dict], wanted: str, field: str) -> dict:
    """The item named ``wanted``, or the error that tells the user what is there."""
    for item in items:
        if item["name"].casefold() == wanted.casefold():
            return item
    suggestions = [
        item["name"] for item in items if wanted.casefold() in item["name"].casefold()
    ]
    if suggestions:
        raise SourceArgumentNotFoundWithSuggestions(field, wanted, suggestions)
    raise SourceArgumentNotFound(field, wanted)


class ZvoCalendarRetriever:
    """Retrieve ZVO collection dates from the new calendar API and legacy API."""

    def __call__(self, source: "BaseSource") -> list[tuple[date, str]]:
        cutoff = date.today().replace(month=1, day=1)
        year, cities = self._calendar_year(source)
        try:
            rows = self._calendar_rows(source, year, cutoff, cities)
        except SourceArgumentException as calendar_error:
            if calendar_error.argument != "city":
                raise
            # A town the new calendar does not know (it is a district there
            # now) can still be in the old one, so its dates are worth
            # returning before the address is called unknown.
            legacy = self._legacy_rows(source, cutoff)
            if legacy:
                return sorted(set(legacy))
            raise calendar_error from None
        # The old API is a supplement: a village it does not list must not
        # take the whole calendar down with it.
        rows.extend(self._legacy_rows(source, cutoff))
        return sorted(set(rows))

    # --- the year-scoped calendar API the website uses ---

    def _calendar_rows(
        self, source: "BaseSource", year: int, cutoff: date, cities: list[dict]
    ) -> list[tuple[date, str]]:
        city = _match(cities, source.params["city"], "city")

        candidates = self._street(source, year, city["id"])
        number: dict | None = None
        first_error: SourceArgumentException | None = None
        for district_id, street_id in candidates:
            numbers = _payload(
                source.session.get(
                    f"{CALENDAR_URL}/housenumbers",
                    params={
                        "year": year,
                        "district": district_id,
                        "street": street_id,
                    },
                    timeout=30,
                )
            )
            try:
                number = _match(numbers, source.params["housenumber"], "housenumber")
                break
            except SourceArgumentException as error:
                if first_error is None:
                    first_error = error
        if number is None:
            assert first_error is not None
            raise first_error
        calendar = _payload(
            source.session.get(f"{CALENDAR_URL}/dates/{number['id']}", timeout=30)
        )

        rows: list[tuple[date, str]] = []
        for waste_type in calendar.get("wasteTypes", []):
            label = LABEL_BY_KEY.get(waste_type["key"])
            if label is None:
                continue
            rows.extend(
                (date.fromisoformat(day), label)
                for day in waste_type.get("dates", [])
                if date.fromisoformat(day) >= cutoff
            )
        return rows

    def _calendar_year(self, source: "BaseSource") -> tuple[int, list[dict]]:
        """The year the calendar API publishes and its city list.

        The provider publishes next year's calendar in the autumn and only then
        fills it, so the year is read from the API rather than assumed.
        """
        for year in (date.today().year, date.today().year + 1):
            response = source.session.get(
                f"{CALENDAR_URL}/cities", params={"year": year}, timeout=30
            )
            cities = _payload(response)
            if cities:
                return year, cities
        return date.today().year + 1, []

    def _street(
        self, source: "BaseSource", year: int, city_id: int
    ) -> list[tuple[int, int]]:
        """All (district_id, street_id) candidates for the requested street.

        A city holds several districts and the street list is per district. The
        same street name can appear in more than one district with different
        house numbers, so every matching pair is returned, ordered with the
        district named like the city first and the rest in API order.
        """
        districts = _payload(
            source.session.get(
                f"{CALENDAR_URL}/districts",
                params={"year": year, "city": city_id},
                timeout=30,
            )
        )
        if not districts:
            raise SourceArgumentNotFound("city", source.params["city"])
        matches = []
        for district in districts:
            streets = _payload(
                source.session.get(
                    f"{CALENDAR_URL}/streets",
                    params={"year": year, "district": district["id"]},
                    timeout=30,
                )
            )
            for street in streets:
                if street["name"].casefold() == source.params["street"].casefold():
                    matches.append((district, street))
        if not matches:
            _match(
                _payload(
                    source.session.get(
                        f"{CALENDAR_URL}/streets",
                        params={"year": year, "district": districts[0]["id"]},
                        timeout=30,
                    )
                ),
                source.params["street"],
                "street",
            )
            raise SourceArgumentNotFound("street", source.params["street"])
        named = [
            match
            for match in matches
            if match[0]["name"].casefold() == source.params["city"].casefold()
        ]
        ordered = [*named, *(match for match in matches if match not in named)]
        return [(district["id"], street["id"]) for district, street in ordered]

    # --- the 2.x API, which still holds the dates of the year it covered ---

    def _legacy_rows(
        self, source: "BaseSource", cutoff: date
    ) -> list[tuple[date, str]]:
        """The dates the old API still holds, and nothing when it cannot help.

        The old API lists villages as their own towns with their own street
        lists, and those lists do not always carry the street the new calendar
        knows (or only partially match a name, such as "Bad Malente-Gremsmühlen"
        for "Malente"). A miss, near miss, HTTP error or non-JSON reply here
        means "no old dates", never an error.
        """
        try:
            cities = _payload(source.session.get(f"{API_URL}/cities", timeout=30))
            try:
                city = _match(cities, source.params["city"], "city")
            except SourceArgumentException:
                return []
            streets = _payload(
                source.session.post(
                    f"{API_URL}/streets", json={"city": city["id"]}, timeout=30
                )
            )
            try:
                street = _match(streets, source.params["street"], "street")
            except SourceArgumentException:
                return []
            collections = _payload(
                source.session.post(
                    f"{API_URL}/wastecollection",
                    json={"city": city["id"], "street": street["id"]},
                    timeout=30,
                )
            )
            if not collections:
                return []
            latest = max(collections, key=lambda item: item["tstamp"])
            dates = _payload(
                source.session.post(
                    f"{API_URL}/wastecollectiondates",
                    json={"collection": latest["id"]},
                    timeout=30,
                )
            )
        except (_plain_requests.RequestException, _CurlRequestsError, ValueError):
            # ValueError: a retired endpoint can answer 200 with a page, not JSON.
            return []
        rows: list[tuple[date, str]] = []
        for item in dates:
            day = date.fromisoformat(item["collect_date"]["date"][:10])
            if day < cutoff:
                continue
            labels = list(LEGACY_LABELS)
            if item["color"] == latest["color"]:
                labels.append("Papiertonne")
            rows.extend((day, label) for label in labels)
        return rows
