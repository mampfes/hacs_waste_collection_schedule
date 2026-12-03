import re

import requests
from bs4 import BeautifulSoup
from waste_collection_schedule import Collection, Icons
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service.ICS import ICS

TITLE = "Landkreis Helmstedt"
DESCRIPTION = "Source for Landkreis Helmstedt."
URL = "https://www.landkreis-helmstedt.de"
COUNTRY = "de"
SOURCE_CODEOWNERS = ["@shaguarger"]
TEST_CASES = {
    "Grasleben": {
        "municipal": "Grasleben + Velpke",
        "restabfall": 1,
        "bioabfall": 1,
        "altpapier": 5,
    },
    "Paläon": {
        "municipal": "Schöningen und Heeseberg",
        "restabfall": 1,
        "bioabfall": 1,
        "gelber_sack": 1,
        "altpapier": 2,
    },
    "Rhode": {
        "municipal": "Nord-Elm und Königslutter Ortsteile",
        "restabfall": 2,
        "bioabfall": 2,
        "altpapier": 2,
    },
    "Essehof": {
        "municipal": "Lehre",
        "restabfall": 1,
        "bioabfall": 1,
        "altpapier": 1,
    },
    "Braunschweiger Str.": {
        "municipal": "Königslutter Stadtgebiet",
        "restabfall": 1,
        "bioabfall": 1,
        "altpapier": 1,
    },
    "Barmke": {
        "municipal": "Helmstedt + OT",
        "restabfall": 3,
        "bioabfall": 3,
        "altpapier": 5,
    },
}

API_URL = "https://www.landkreis-helmstedt.de/portal/seiten/abfuhrkalender-900000002-34150.html"
HEADERS = {
    "user-agent": "Mozilla",
}

# ### Arguments affecting the configuration GUI ####

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "Visit "
    + API_URL
    + " and get the name of the ICS calendar for your municipality, then open the related PDF calendar and find the collection areas.",
    "de": "Öffne "
    + API_URL
    + " und finde den Namen des ICS-Kalenders deiner Gemeinde heraus. Öffne danach den PDF-Kalender und suche die passenden Abfuhrgebiete.",
}

PARAM_DESCRIPTIONS = {
    "en": {
        "municipal": 'Name of the ICS calendar of your municipality as shown on the website, without year and file extension. For example: "Nord-Elm + Königslutter OT" (without quotes).',
        "restabfall": "Number of the collection area from the PDF calendar",
        "altpapier": "Number of the collection area from the PDF calendar",
        "gelber_sack": "Number of the collection area from the PDF calendar (optional, only used if the calendar contains Gelber Sack/Gelbe Tonne dates)",
        "bioabfall": "Number of the collection area from the PDF calendar",
    },
    "de": {
        "municipal": 'Name des ICS-Kalenders der Gemeinde, wie er auf der Website steht, ohne Jahr und Dateiendung. Z.B. "Nord-Elm + Königslutter OT" (ohne Anführungszeichen).',
        "restabfall": "Nummer des Abfuhrgebietes aus dem PDF-Kalender.",
        "altpapier": "Nummer des Abfuhrgebietes aus dem PDF-Kalender.",
        "gelber_sack": "Nummer des Abfuhrgebietes aus dem PDF-Kalender (optional, wird nur genutzt, wenn der Kalender Termine für Gelber Sack/Gelbe Tonne enthält).",
        "bioabfall": "Nummer des Abfuhrgebietes aus dem PDF-Kalender.",
    },
}

PARAM_TRANSLATIONS = {
    "en": {
        "municipal": "Municipal",
        "restabfall": "Domestic",
        "altpapier": "Paper",
        "gelber_sack": "Recycling",
        "bioabfall": "Organic",
    },
    "de": {
        "municipal": "Gemeinde",
        "restabfall": "Restabfall",
        "altpapier": "Altpapier",
        "gelber_sack": "Gelber Sack",
        "bioabfall": "Bioabfall",
    },
}

# ### End of arguments affecting the configuration GUI ####


COLLECTION_TYPE_RESTABFALL = "Restabfall"
COLLECTION_TYPE_ALTPAPIER = "Altpapier"
COLLECTION_TYPE_GELBER_SACK = "Gelber Sack"
COLLECTION_TYPE_BIOABFALL = "Bioabfall"

ICON_MAP = {
    COLLECTION_TYPE_RESTABFALL: Icons.GENERAL_WASTE,
    COLLECTION_TYPE_ALTPAPIER: Icons.PAPER,
    COLLECTION_TYPE_GELBER_SACK: Icons.RECYCLING,
    COLLECTION_TYPE_BIOABFALL: Icons.ORGANIC,
}

# ICS event summaries look like "Restabfall 1" or "Altpapier 12". The suffix
# match (\w*) tolerates typos seen in the published feeds (e.g. "Altpapiert 3").
# Since 2027 the county uses "Gelbe Tonne" instead of "Gelber Sack".
SUMMARY_REGEX = re.compile(
    r"^\s*(?P<type>Restabfall|Bioabfall|Altpapier|Gelber? (?:Sack|Tonne))\w*\s+(?P<area>\d+)\s*$",
    re.IGNORECASE,
)

TYPE_ALIASES = {
    "restabfall": COLLECTION_TYPE_RESTABFALL,
    "bioabfall": COLLECTION_TYPE_BIOABFALL,
    "altpapier": COLLECTION_TYPE_ALTPAPIER,
    "gelb": COLLECTION_TYPE_GELBER_SACK,  # Gelber Sack / Gelbe Tonne
}


def _normalize_calendar_name(name: str) -> str:
    """Normalize ICS calendar names so old and new naming schemes match.

    Examples (all normalize to "helmstedt und ortsteile"):
        "Helmstedt und Ortsteile 2025", "Helmstedt + OT 2027.ics"
    """
    name = re.sub(r"\.ics$", "", name.strip(), flags=re.IGNORECASE)
    name = re.sub(r"[\s_-]*\d{4}$", "", name)
    name = re.sub(r"\s*[+&]\s*", " und ", name)
    name = re.sub(r"\bOT\b", "Ortsteile", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip().casefold()


def _display_calendar_name(name: str) -> str:
    name = re.sub(r"\.ics$", "", name.strip(), flags=re.IGNORECASE)
    return re.sub(r"[\s_-]*\d{4}$", "", name).strip()


class Source:
    def __init__(
        self,
        municipal: str,
        restabfall: int,
        altpapier: int,
        bioabfall: int,
        gelber_sack: int | None = None,
    ):
        self._municipal: str = municipal
        self._areas: dict[str, tuple[str, int | None]] = {
            COLLECTION_TYPE_RESTABFALL: ("restabfall", restabfall),
            COLLECTION_TYPE_ALTPAPIER: ("altpapier", altpapier),
            COLLECTION_TYPE_BIOABFALL: ("bioabfall", bioabfall),
            COLLECTION_TYPE_GELBER_SACK: ("gelber_sack", gelber_sack),
        }
        self._ics = ICS()

    def _get_calendar_urls(self) -> list[str]:
        r = requests.get(API_URL, headers=HEADERS, params={"vs": "1"})
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")
        links = soup.select('.abfrage2 .manager_titel [title="herunterladen/öffnen"]')

        wanted = _normalize_calendar_name(self._municipal)
        urls: list[str] = []
        available: list[str] = []
        for link in links:
            href = link.get("href")
            if not isinstance(href, str):
                continue
            name = link.get_text(strip=True)
            display = _display_calendar_name(name)
            if display not in available:
                available.append(display)
            normalized = _normalize_calendar_name(name)
            if (
                wanted
                and (normalized == wanted or normalized.startswith(wanted))
                and href not in urls
            ):
                urls.append(href)

        if not urls:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipal", self._municipal, available
            )
        return urls

    def fetch(self) -> list[Collection]:
        # Collect (date, type, area) from all matching calendars (there may be
        # more than one year listed around the turn of the year).
        events: set = set()
        for url in self._get_calendar_urls():
            r = requests.get(url, headers=HEADERS)
            r.raise_for_status()
            for date, summary in self._ics.convert(
                r.content.decode("utf-8", errors="replace")
            ):
                match = SUMMARY_REGEX.match(summary)
                if not match:
                    continue
                type_key = match.group("type").casefold()
                if type_key.startswith("gelb"):
                    type_key = "gelb"
                waste_type = TYPE_ALIASES[type_key]
                events.add((date, waste_type, int(match.group("area"))))

        available_areas: dict[str, set[int]] = {}
        for _, waste_type, area in events:
            available_areas.setdefault(waste_type, set()).add(area)

        # Only validate a configured area if the calendar contains that waste
        # type at all. E.g. the 2027 calendars contain no Gelber Sack/Gelbe
        # Tonne dates, which must not break existing configurations.
        for waste_type, (argument, value) in self._areas.items():
            if value is None or waste_type not in available_areas:
                continue
            if int(value) not in available_areas[waste_type]:
                raise SourceArgumentNotFoundWithSuggestions(
                    argument, value, sorted(available_areas[waste_type])
                )

        entries = []
        for date, waste_type, area in sorted(events):
            value = self._areas[waste_type][1]
            if value is None or int(value) != area:
                continue
            entries.append(
                Collection(date=date, t=waste_type, icon=ICON_MAP.get(waste_type))
            )
        return entries
