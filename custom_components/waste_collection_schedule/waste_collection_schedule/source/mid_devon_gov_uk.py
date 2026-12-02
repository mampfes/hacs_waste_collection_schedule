"""
Mid Devon District Council - Collection Day Lookup.

The council's Collection Day Lookup form fills one field per waste stream,
each from its own runLookup id. Each lookup returns only the *next* collection
for that stream, so all of them are queried and the results merged.
"""

import re
import time
from datetime import datetime

import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFound,
)

TITLE = "Mid Devon District Council"
DESCRIPTION = "Source for waste collection services for Mid Devon District Council"
URL = "https://www.middevon.gov.uk"

TEST_CASES = {
    "Bradninch": {"uprn": 100040359199},
    "Bradninch - string": {"uprn": "100040359199"},
    "Cullompton": {"uprn": 100040354099},
    "Cullompton - no garden waste": {"uprn": 100040354099, "garden_waste": False},
}

PARAM_TRANSLATIONS = {
    "en": {
        "uprn": "UPRN",
        "garden_waste": "Show garden waste",
    }
}

PARAM_DESCRIPTIONS = {
    "en": {
        "uprn": "Unique Property Reference Number (required)",
        "garden_waste": (
            "Show chargeable garden waste collections. "
            "Untick if you don't subscribe to the garden waste service."
        ),
    }
}

# runLookup ids used by the council's form, one per field on the
# "Collection Details" page. The Combi* lookups return nothing for most
# addresses but are included so properties that use them still work.
LOOKUP_IDS = {
    "OrganicCollections": "641c7ae9b4c96",
    "ResidualCollections": "6423144f50ec0",
    "foodCollections": "645e13a01dba1",
    "RecyclingCollections": "642315aacb919",
    "CombiResidualCollections": "64231699483cf",
    "CombiRecyclingCollections": "642421bab7478",
    "CombiOrganicCollections": "6424229605d13",
    "combiFoodCollections": "645e14020c9cc",
}

ICON_MAP = {
    "recycl": Icons.RECYCLING,
    "garden": Icons.GARDEN,
    "food": Icons.BIO_KITCHEN,
    "caddy": Icons.BIO_KITCHEN,
    "rubbish": Icons.GENERAL_WASTE,
    "refuse": Icons.GENERAL_WASTE,
    "residual": Icons.GENERAL_WASTE,
    "sack": Icons.GENERAL_WASTE,
    "domestic": Icons.GENERAL_WASTE,
}
DEFAULT_ICON = "mdi:trash-can"

# Collection Day Lookup form (same as council's "Check collection dates" page)
FORM_PAGE_URL = (
    "https://my.middevon.gov.uk/en/AchieveForms/"
    "?form_uri=sandbox-publish://AF-Process-2289dd06-9a12-4202-ba09-857fe756f6bd/"
    "AF-Stage-eb382015-001c-415d-beda-84f796dbb167/definition.json"
    "&redirectlink=%2Fen&cancelRedirectLink=%2Fen&consentMessage=yes"
)
AUTH_URL = (
    "https://my.middevon.gov.uk/authapi/isauthenticated"
    "?uri=https%253A%252F%252Fmy.middevon.gov.uk%252Fen%252FAchieveForms%252F"
    "%253Fform_uri%253Dsandbox-publish%253A%252F%252FAF-Process-2289dd06-9a12-4202-ba09-857fe756f6bd%252F"
    "AF-Stage-eb382015-001c-415d-beda-84f796dbb167%252Fdefinition.json"
    "%2526redirectlink%253D%25252Fen%2526cancelRedirectLink%253D%25252Fen%2526consentMessage%253Dyes"
    "&hostname=my.middevon.gov.uk&withCredentials=true"
)
RUN_LOOKUP_BASE = (
    "https://my.middevon.gov.uk/apibroker/runLookup"
    "?id={lookup_id}&repeat_against=&noRetry=false&getOnlyTokens=undefined"
    "&log_id=&app_name=AF-Renderer::Self"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}


class Source:
    def __init__(self, uprn: str | int, garden_waste: bool = True):
        self._uprn = str(uprn).strip()
        self._garden_waste = bool(garden_waste)

    def fetch(self) -> list[Collection]:
        session = requests.Session()
        session.headers.update(HEADERS)

        session_id = self._get_auth_session(session)

        entries: list[Collection] = []
        seen: set = set()
        for lookup_id in LOOKUP_IDS.values():
            rows = self._fetch_lookup_rows(session, session_id, lookup_id)
            for entry in self._parse_rows(rows):
                key = (entry.date, entry.type)
                if key in seen:
                    continue
                seen.add(key)
                entries.append(entry)

        if not self._garden_waste:
            entries = [e for e in entries if "garden" not in e.type.lower()]

        if not entries:
            raise SourceArgumentNotFound(
                "uprn",
                self._uprn,
                "no collection data returned for this address.",
            )
        return sorted(entries, key=lambda e: e.date)

    def _get_auth_session(self, session: requests.Session) -> str:
        """Establish session and return auth-session token."""
        response = session.get(FORM_PAGE_URL, timeout=30)
        response.raise_for_status()

        sid = self._extract_auth_session_from_page(response.text)
        if not sid:
            auth = session.get(AUTH_URL, timeout=30)
            auth.raise_for_status()
            sid = auth.json().get("auth-session")
        if not sid:
            raise SourceArgumentException(
                "uprn",
                "Could not establish session with council form.",
            )
        return sid

    def _fetch_lookup_rows(
        self, session: requests.Session, session_id: str, lookup_id: str
    ) -> dict:
        """Submit UPRN to one runLookup and return its rows_data (may be empty)."""
        now = time.time_ns() // 1_000_000
        lookup_url = (
            RUN_LOOKUP_BASE.format(lookup_id=lookup_id) + f"&_={now}&sid={session_id}"
        )
        payload = {
            "formValues": {
                "Section 1": {
                    "UPRN": {"name": "UPRN", "value": self._uprn},
                    "listAddress": {"name": "listAddress", "value": self._uprn},
                }
            }
        }
        response = session.post(lookup_url, json=payload, timeout=30)
        response.raise_for_status()

        try:
            data = response.json()
        except ValueError as e:
            raise SourceArgumentException(
                "uprn",
                f"Council lookup returned invalid response: {e}",
            ) from e
        return data.get("integration", {}).get("transformed", {}).get("rows_data") or {}

    def _extract_auth_session_from_page(self, html: str) -> str | None:
        """Extract auth-session from the form page script (FS.FormDefinition.data.session)."""
        match = re.search(
            r'["\']auth-session["\']\s*:\s*["\']([^"\']+)["\']',
            html,
        )
        return match.group(1) if match else None

    def _icon_for_type(self, waste_type: str) -> str:
        waste_lower = waste_type.lower()
        for keyword, icon in ICON_MAP.items():
            if keyword in waste_lower:
                return icon
        return DEFAULT_ICON

    def _parse_rows(self, rows: dict) -> list[Collection]:
        """Parse rows like
        {"CollectionDay": "Friday", "display": "04-Dec-26",
         "CollectionItems": "Blue Food Caddy and Chargeable Garden Waste"}
        into one Collection per item.
        """
        entries = []
        for row in rows.values():
            if not isinstance(row, dict) or not row.get("display"):
                continue
            try:
                dt = datetime.strptime(row["display"], "%d-%b-%y").date()
            except ValueError:
                continue

            items_str = row.get("CollectionItems") or ""
            # Split on " and " only: "Black & Green Recycling Boxes" is one item.
            for part in re.split(r"\s+and\s+", items_str, flags=re.I):
                part = part.strip()
                if part:
                    entries.append(
                        Collection(date=dt, t=part, icon=self._icon_for_type(part))
                    )
        return entries
