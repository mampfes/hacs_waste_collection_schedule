from datetime import datetime

import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)

TITLE = "Shropshire Council"
DESCRIPTION = "Source for Shropshire Council."
URL = "https://shropshire.gov.uk"
TEST_CASES = {
    "SY8 1AA, Flat 1, 19 Bull Ring": {
        "postcode": "SY8 1AA",
        "address": "FLAT 1, 19 BULL RING",
    },
    "TF9 1AA, 1 St Marys Street": {
        "postcode": "TF9 1AA",
        "address": "1 ST MARYS STREET",
    },
    "SY1 2BY, single address": {"postcode": "SY1 2BY"},
}

ICON_MAP = {
    "general": Icons.GENERAL_WASTE,
    "recycling": Icons.RECYCLING,
    "garden": Icons.GARDEN,
}

COUNCIL_ID = "32"
API_URL = "https://bins.shropshire.gov.uk/api"


class Source:
    def __init__(
        self,
        postcode: str,
        address: str | None = None,
        uprn: str | int | None = None,
    ):
        self._postcode = str(postcode).strip()
        self._address = str(address).strip().lower() if address else None
        self._uprn = str(uprn).strip() if uprn else None

    def _post(self, endpoint: str, payload: dict) -> dict:
        r = requests.post(f"{API_URL}/{endpoint}", json=payload, timeout=30)
        r.raise_for_status()
        return r.json()

    def _find_point_id(self) -> str:
        data = self._post(
            "getPropertySearch",
            {"councilId": COUNCIL_ID, "searchQuery": self._postcode},
        ).get("data", [])
        if not data:
            raise SourceArgumentNotFound("postcode", self._postcode)

        matches = data
        if self._uprn:
            matches = [p for p in data if str(p.get("uprn")) == self._uprn]
        elif self._address:
            matches = [p for p in data if self._address in p["name"].lower()]
        if len(matches) == 1 or (len(data) == 1 and not matches):
            return matches[0]["id"] if matches else data[0]["id"]
        if not matches:
            matches = data
        raise SourceArgumentNotFoundWithSuggestions(
            "address", self._address or self._uprn or "", [p["name"] for p in matches]
        )

    def fetch(self) -> list[Collection]:
        point_id = self._find_point_id()
        data = self._post(
            "getCollectionDays",
            {
                "councilId": COUNCIL_ID,
                "pointId": point_id,
                "pointType": "PointAddress",
            },
        )

        entries = []
        for service in data.get("activeServices", []):
            name = service.get("serviceName", "")
            if "deliver" in name.lower():
                continue
            bin_type = name.replace("Collection", "").strip()
            icon = ICON_MAP.get(bin_type.split(" ")[0].lower())
            for sched in service.get("serviceSchedules", []):
                if sched.get("completedDate") or not sched.get("currentScheduledDate"):
                    continue
                date = datetime.fromisoformat(sched["currentScheduledDate"]).date()
                entries.append(Collection(date=date, t=bin_type, icon=icon))
        return entries
