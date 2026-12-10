from datetime import date

import requests
from bs4 import BeautifulSoup
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import SourceArgumentNotFound

TITLE = "Blackburn with Darwen Borough Council"
DESCRIPTION = "Source for the waste collection schedule on blackburn.gov.uk, Blackburn with Darwen Borough Council, UK."
URL = "https://blackburn.gov.uk/waste-collection-schedule"
TEST_CASES = {
    "Test_001": {"uprn": "10091617919"},
    "Test_002": {"uprn": "100010732130"},
    "Test_003": {"uprn": 100010729702},
    "Test_004": {"uprn": 100010751876},
}

ICON_MAP = {
    "Burgundy": Icons.GENERAL_WASTE,
    "Grey": Icons.RECYCLING,
    "Blue": Icons.PAPER,
}

VIEW_URL = URL + "/view/{uprn}"


class Source:
    def __init__(self, uprn: str):
        self._uprn = str(uprn)

    def fetch(self) -> list[Collection]:
        r = requests.get(VIEW_URL.format(uprn=self._uprn), timeout=30)
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")

        entries: list[Collection] = []
        for day in soup.select("li.waste-collection__day"):
            collection_date = day.select_one("time[datetime]")
            colour = day.select_one(".waste-collection__day--colour-label")
            if collection_date is None or colour is None:
                continue

            bin_type = f"{colour.get_text(strip=True).capitalize()} bin"
            entries.append(
                Collection(
                    date=date.fromisoformat(collection_date["datetime"]),
                    t=bin_type,
                    icon=ICON_MAP.get(bin_type.split(" ")[0]),
                )
            )

        if not entries:
            raise SourceArgumentNotFound("uprn", self._uprn)

        return entries
