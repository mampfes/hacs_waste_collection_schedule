import json
from datetime import date, timedelta

import requests
from waste_collection_schedule import Collection, Icons
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
)

TITLE = "Brisbane City Council"
DESCRIPTION = "Source for Brisbane City Council rubbish collection."
URL = "https://www.brisbane.qld.gov.au"
TEST_CASES = {
    "Suburban Social": {
        "suburb": "Chapel Hill",
        "street_name": "Moordale St",
        "street_number": "3",
    },
    "The Scratch Bar": {
        "suburb": "Milton",
        "street_name": "Park Rd",
        "street_number": "8/1",
    },
    "Green Beacon": {
        "suburb": "Teneriffe",
        "street_name": "Helen St",
        "street_number": "26",
    },
}

API_URL = "https://data.brisbane.qld.gov.au/api/explore/v2.1/catalog/datasets"
DAYS_DATASET = "waste-collection-days-collection-days"
WEEKS_DATASET = "waste-collection-days-collection-weeks"
WEEKDAYS = (
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
    "SATURDAY",
    "SUNDAY",
)


def _normalise(value: str) -> str:
    return " ".join(str(value).split()).upper()


def _street_number(record: dict) -> str:
    number = (record["house_number"] or "") + (record["house_number_suffix"] or "")
    if record["unit_number"]:
        number = f"{record['unit_number']}/{number}"
    return number


def _records(session: requests.Session, dataset: str, where: str, order_by: str):
    offset = 0
    while True:
        response = session.get(
            f"{API_URL}/{dataset}/records",
            params={
                "where": where,
                "order_by": order_by,
                "limit": 100,
                "offset": offset,
            },
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        records = data["results"]
        yield from records
        offset += len(records)
        if offset >= data["total_count"]:
            return
        if not records:
            raise ValueError("Brisbane open data returned an incomplete page")


class Source:
    def __init__(self, suburb: str, street_name: str, street_number: str):
        self.suburb = _normalise(suburb)
        self.street_name = _normalise(street_name)
        self.street_number = _normalise(street_number)

    def fetch(self) -> list[Collection]:
        today = date.today()
        with requests.Session() as session:
            # JSON quoting escapes user input for the ODSQL string literals.
            where = (
                f"suburb={json.dumps(self.suburb)} AND "
                f"street_name={json.dumps(self.street_name)}"
            )
            properties = list(_records(session, DAYS_DATASET, where, "property_id"))
            matches = [
                record
                for record in properties
                if _normalise(_street_number(record)) == self.street_number
            ]
            if not matches:
                raise SourceArgumentNotFoundWithSuggestions(
                    "street_number",
                    self.street_number,
                    sorted({_street_number(record) for record in properties}),
                )
            # The register lists some addresses more than once; that only matters
            # when the records disagree on the schedule.
            schedules = {
                (_normalise(record["collection_day"]), _normalise(record["zone"]))
                for record in matches
            }
            if len(schedules) != 1:
                raise SourceArgAmbiguousWithSuggestions(
                    "street_number",
                    self.street_number,
                    sorted({_street_number(record) for record in matches}),
                )
            collection_day, zone = schedules.pop()
            weekday = WEEKDAYS.index(collection_day)
            if zone not in {"ZONE 1", "ZONE 2"}:
                raise ValueError(f"Unknown Brisbane collection zone: {zone}")
            monday = today - timedelta(days=today.weekday())
            weeks = _records(
                session,
                WEEKS_DATASET,
                f"week_starting >= date'{monday.isoformat()}'",
                "week_starting",
            )
            entries = []
            for week in weeks:
                week_start = date.fromisoformat(week["week_starting"])
                if week_start.weekday() != 0:
                    raise ValueError(
                        "Brisbane collection week does not start on Monday"
                    )
                week_zone = _normalise(week["zone"])
                if week_zone not in {"ZONE 1", "ZONE 2"}:
                    raise ValueError(f"Unknown Brisbane collection zone: {week_zone}")
                collection_date = week_start + timedelta(days=weekday)
                if collection_date < today:
                    continue
                entries.append(
                    Collection(collection_date, "Rubbish", Icons.GENERAL_WASTE)
                )
                if week_zone == zone:
                    entries.append(
                        Collection(collection_date, "Recycling", Icons.RECYCLING)
                    )
                else:
                    entries.append(Collection(collection_date, "Garden", Icons.GARDEN))
            if not entries:
                raise ValueError("Brisbane open data has no upcoming collection weeks")
            return entries
