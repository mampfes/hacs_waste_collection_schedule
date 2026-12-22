"""ZVO Entsorgung - Zweckverband Ostholstein.

The provider serves its calendar from two APIs. ``/api/wastecollection`` is the
one this source used to read: it still answers, but it stopped taking new dates
at the end of 2026. The calendar on the website now comes from
``/api/wastecollectionNEW/calendar``, which publishes one year at a time through
a city -> district -> street -> house number cascade. Both are read, so the
remaining dates of the year that is running and the dates of the year that has
just been published are both in the calendar.
"""

from datetime import date
from typing import Any, ClassVar, final

from waste_collection_schedule import field_terms, regions
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.transformers import RowTransformer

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


@final
class Source(BaseSource):
    TITLE = "ZVO Entsorgung - Zweckverband Ostholstein"
    DESCRIPTION = "Source for ZVO waste collection schedule in Ostholstein, Germany."
    URL = "https://www.zvo.com"
    COUNTRY = "de"
    TEST_CASES: ClassVar[dict] = {
        "Bad Schwartau, Lindenstraße 1": {
            "city": "Bad Schwartau",
            "street": "Lindenstraße",
            "housenumber": "1",
        },
        "Eutin, Bahnhofstraße": {
            "city": "Eutin",
            "street": "Bahnhofstraße",
            "housenumber": "1",
        },
    }
    HOWTO: ClassVar[dict[str, str]] = {
        "en": "Find your city, street and house number at "
        "https://www.zvo.com/abfuhrkalender. The house number decides which "
        "round your street is collected on.",
        "de": "Finden Sie Ihren Ort, Ihre Straße und Ihre Hausnummer unter "
        "https://www.zvo.com/abfuhrkalender. Die Hausnummer entscheidet, auf "
        "welcher Tour Ihre Straße abgefahren wird.",
    }
    RAISE_ON_EMPTY = True

    PARAMS = (
        text_field("city", term=field_terms.MUNICIPALITY),
        text_field("street", term=field_terms.STREET),
        text_field("housenumber", term=field_terms.HOUSE_NUMBER),
    )
    REGIONS = regions.from_yaml("zvo_com", country="country")
    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown city": {
            "city": "__unknown_city__",
            "street": "Lindenstraße",
            "housenumber": "1",
        }
    }
    WASTE_TYPES: ClassVar[list] = [
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.GENERAL_WASTE,
        wt.PAPER,
    ]
    parse = staticmethod(lambda rows, source: rows)
    transform = RowTransformer(
        type_value_map={
            "Gelbe Tonne": wt.RECYCLABLES,
            "Biotonne": wt.ORGANIC,
            "Restmülltonne": wt.GENERAL_WASTE,
            "Papiertonne": wt.PAPER,
        },
        carry_raw_label=True,
    )

    def retrieve(self, source: "Source") -> list[tuple[date, str]]:
        cutoff = date.today().replace(month=1, day=1)
        rows = self._calendar_rows(cutoff)
        rows.extend(self._legacy_rows(cutoff))
        return sorted(set(rows))

    # --- the year-scoped calendar API the website uses ---

    def _calendar_rows(self, cutoff: date) -> list[tuple[date, str]]:
        response = self.session.get(
            f"{CALENDAR_URL}/cities",
            params={"year": self._calendar_year()},
            timeout=30,
        )
        city = _match(_payload(response), self.params["city"], "city")

        district_id, street_id = self._street(city["id"])
        numbers = _payload(
            self.session.get(
                f"{CALENDAR_URL}/housenumbers",
                params={
                    "year": self._calendar_year(),
                    "district": district_id,
                    "street": street_id,
                },
                timeout=30,
            )
        )
        number = _match(numbers, self.params["housenumber"], "housenumber")
        calendar = _payload(
            self.session.get(f"{CALENDAR_URL}/dates/{number['id']}", timeout=30)
        )

        rows = []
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

    def _calendar_year(self) -> int:
        """The year the calendar API publishes, which is not always this one.

        The provider publishes next year's calendar in the autumn and only then
        fills it, so the year is read from the API rather than assumed.
        """
        for year in (date.today().year, date.today().year + 1):
            response = self.session.get(
                f"{CALENDAR_URL}/cities", params={"year": year}, timeout=30
            )
            if _payload(response):
                return year
        return date.today().year + 1

    def _street(self, city_id: int) -> tuple[int, int]:
        """The district and street ids for the requested street.

        A city holds several districts and the street list is per district, so
        the street is what picks the district. A name that matches in more than
        one district prefers the district named like the city.
        """
        year = self._calendar_year()
        districts = _payload(
            self.session.get(
                f"{CALENDAR_URL}/districts",
                params={"year": year, "city": city_id},
                timeout=30,
            )
        )
        matches = []
        for district in districts:
            streets = _payload(
                self.session.get(
                    f"{CALENDAR_URL}/streets",
                    params={"year": year, "district": district["id"]},
                    timeout=30,
                )
            )
            for street in streets:
                if street["name"].casefold() == self.params["street"].casefold():
                    matches.append((district, street))
        if not matches:
            _match(
                _payload(
                    self.session.get(
                        f"{CALENDAR_URL}/streets",
                        params={"year": year, "district": districts[0]["id"]},
                        timeout=30,
                    )
                ),
                self.params["street"],
                "street",
            )
            raise SourceArgumentNotFound("street", self.params["street"])
        named = [
            match
            for match in matches
            if match[0]["name"].casefold() == self.params["city"].casefold()
        ]
        district, street = (named or matches)[0]
        return district["id"], street["id"]

    # --- the 2.x API, which still holds the dates of the year it covered ---

    def _legacy_rows(self, cutoff: date) -> list[tuple[date, str]]:
        cities = _payload(self.session.get(f"{API_URL}/cities", timeout=30))
        city = _match(cities, self.params["city"], "city")
        streets = _payload(
            self.session.post(
                f"{API_URL}/streets", json={"city": city["id"]}, timeout=30
            )
        )
        street = _match(streets, self.params["street"], "street")
        collections = _payload(
            self.session.post(
                f"{API_URL}/wastecollection",
                json={"city": city["id"], "street": street["id"]},
                timeout=30,
            )
        )
        if not collections:
            return []
        latest = max(collections, key=lambda item: item["tstamp"])
        dates = _payload(
            self.session.post(
                f"{API_URL}/wastecollectiondates",
                json={"collection": latest["id"]},
                timeout=30,
            )
        )
        rows = []
        for item in dates:
            day = date.fromisoformat(item["collect_date"]["date"][:10])
            if day < cutoff:
                continue
            labels = list(LEGACY_LABELS)
            if item["color"] == latest["color"]:
                labels.append("Papiertonne")
            rows.extend((day, label) for label in labels)
        return rows
