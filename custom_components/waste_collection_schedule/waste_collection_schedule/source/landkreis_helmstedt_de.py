import datetime
import io
import re
from urllib.parse import urljoin

import pypdf
import requests
from bs4 import BeautifulSoup
from waste_collection_schedule import Collection, Icons
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service.ICS import ICS

TITLE = "Landkreis Helmstedt"
DESCRIPTION = (
    "Source for Landkreis Helmstedt, including Gelbe Tonne dates from PreZero."
)
URL = "https://www.landkreis-helmstedt.de"
COUNTRY = "de"
SOURCE_CODEOWNERS = ["@shaguarger"]
TEST_CASES = {
    "Grasleben": {
        "municipal": "Grasleben + Velpke",
        "restabfall": 1,
        "bioabfall": 1,
        "altpapier": 5,
        "gelbe_tonne": 5,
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
        "gelbe_tonne": 2,
    },
    "Essehof": {
        "municipal": "Lehre",
        "restabfall": 1,
        "bioabfall": 1,
        "altpapier": 1,
        "gelbe_tonne": 1,
    },
    "Braunschweiger Str.": {
        "municipal": "Königslutter Stadtgebiet",
        "restabfall": 1,
        "bioabfall": 1,
        "altpapier": 1,
        "gelbe_tonne": 1,
    },
    "Barmke": {
        "municipal": "Helmstedt + OT",
        "restabfall": 3,
        "bioabfall": 3,
        "altpapier": 5,
    },
}

API_URL = "https://www.landkreis-helmstedt.de/portal/seiten/abfuhrkalender-900000002-34150.html"
PREZERO_URL = "https://prezero.com/de/landkreis-helmstedt"
HEADERS = {
    "user-agent": "Mozilla/5.0",
}

# ### Arguments affecting the configuration GUI ####

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "Visit "
    + API_URL
    + " and get the name of the ICS calendar for your municipality, then open the related PDF calendar and find the collection areas. For the Gelbe Tonne, open your municipality's calendar on "
    + PREZERO_URL
    + " and look up your area (Gebiet) in the street list on the last page.",
    "de": "Öffne "
    + API_URL
    + " und finde den Namen des ICS-Kalenders deiner Gemeinde heraus. Öffne danach den PDF-Kalender und suche die passenden Abfuhrgebiete. Für die Gelbe Tonne öffne den Kalender deiner Gemeinde auf "
    + PREZERO_URL
    + " und suche dein Gebiet in der Straßenliste auf der letzten Seite.",
}

PARAM_DESCRIPTIONS = {
    "en": {
        "municipal": 'Name of the ICS calendar of your municipality as shown on the website, without year and file extension. For example: "Nord-Elm + Königslutter OT" (without quotes).',
        "restabfall": "Number of the collection area from the PDF calendar",
        "altpapier": "Number of the collection area from the PDF calendar",
        "bioabfall": "Number of the collection area from the PDF calendar",
        "gelbe_tonne": "Gelbe Tonne area (Gebiet) from the PreZero calendar (optional)",
        "gelber_sack": "Legacy: Gelber Sack area from the county's PDF calendar. Only used if the county calendar contains Gelber Sack dates (optional)",
    },
    "de": {
        "municipal": 'Name des ICS-Kalenders der Gemeinde, wie er auf der Website steht, ohne Jahr und Dateiendung. Z.B. "Nord-Elm + Königslutter OT" (ohne Anführungszeichen).',
        "restabfall": "Nummer des Abfuhrgebietes aus dem PDF-Kalender.",
        "altpapier": "Nummer des Abfuhrgebietes aus dem PDF-Kalender.",
        "bioabfall": "Nummer des Abfuhrgebietes aus dem PDF-Kalender.",
        "gelbe_tonne": "Gebiet der Gelben Tonne aus dem PreZero-Kalender (optional).",
        "gelber_sack": "Veraltet: Gebiet des Gelben Sacks aus dem PDF-Kalender des Landkreises. Wird nur genutzt, wenn der Kalender des Landkreises Termine für den Gelben Sack enthält (optional).",
    },
}

PARAM_TRANSLATIONS = {
    "en": {
        "municipal": "Municipal",
        "restabfall": "Domestic",
        "altpapier": "Paper",
        "bioabfall": "Organic",
        "gelbe_tonne": "Recycling (PreZero)",
        "gelber_sack": "Recycling (legacy)",
    },
    "de": {
        "municipal": "Gemeinde",
        "restabfall": "Restabfall",
        "altpapier": "Altpapier",
        "bioabfall": "Bioabfall",
        "gelbe_tonne": "Gelbe Tonne (PreZero)",
        "gelber_sack": "Gelber Sack (veraltet)",
    },
}

# ### End of arguments affecting the configuration GUI ####


COLLECTION_TYPE_RESTABFALL = "Restabfall"
COLLECTION_TYPE_ALTPAPIER = "Altpapier"
COLLECTION_TYPE_GELBER_SACK = "Gelber Sack"
COLLECTION_TYPE_GELBE_TONNE = "Gelbe Tonne"
COLLECTION_TYPE_BIOABFALL = "Bioabfall"

ICON_MAP = {
    COLLECTION_TYPE_RESTABFALL: Icons.GENERAL_WASTE,
    COLLECTION_TYPE_ALTPAPIER: Icons.PAPER,
    COLLECTION_TYPE_GELBER_SACK: Icons.RECYCLING,
    COLLECTION_TYPE_GELBE_TONNE: Icons.RECYCLING,
    COLLECTION_TYPE_BIOABFALL: Icons.ORGANIC,
}

# County ICS event summaries look like "Restabfall 1" or "Altpapier 12". The
# suffix match (\w*) tolerates typos seen in the published feeds (e.g.
# "Altpapiert 3").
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

# Since 2027 the Gelbe Tonne is emptied by PreZero, which publishes one PDF per
# municipality. Maps the (normalized) county calendar name to a keyword that
# identifies the matching PreZero download link.
PREZERO_KEYWORDS = {
    "grasleben": "grasleben",
    "helmstedt": "helmstedt",
    "königslutter stadtgebiet": "ohne ortsteile",
    "lehre": "lehre",
    "nord-elm": "nord-elm",
    "schöningen": "schöningen",
}

GERMAN_MONTHS = {
    "januar": 1,
    "februar": 2,
    "märz": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "dezember": 12,
}
GERMAN_WEEKDAYS = {"mo": 0, "di": 1, "mi": 2, "do": 3, "fr": 4, "sa": 5, "so": 6}
_WD = "Mo|Di|Mi|Do|Fr|Sa|So"
PDF_MONTH_HEADER = re.compile(
    r"\b(" + "|".join(GERMAN_MONTHS) + r")\s+(\d{4})\b", re.IGNORECASE
)
PDF_ROW_START = re.compile(rf"^\s*(?:{_WD})\s+\d{{1,2}}\b")
PDF_DAY_CELL = re.compile(
    rf"\b({_WD})\s+(\d{{1,2}})\b(.*?)(?=\b(?:{_WD})\s+\d{{1,2}}\b|$)"
)
# Collection days are marked with a yellow circle emoji followed by the area.
PDF_MARKER = re.compile(r"\U0001f7e1\s*(\d+)")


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


def _parse_prezero_pdf(content: bytes) -> set[tuple[datetime.date, int]]:
    """Parse a PreZero 'Abfuhrkalender Gelbe Tonne' PDF.

    Each page holds a grid of six months. Every text row contains one cell
    per month ("Mo 4 🟡 1"), but cells are missing for days a month does not
    have (e.g. 30 February), so a cell's month is determined by finding the
    next month column in which that day falls on the given weekday.
    """
    result: set[tuple[datetime.date, int]] = set()
    for page in pypdf.PdfReader(io.BytesIO(content)).pages:
        text = page.extract_text() or ""
        months = [
            (int(year), GERMAN_MONTHS[month.casefold()])
            for month, year in PDF_MONTH_HEADER.findall(text)
        ]
        if not months:
            continue  # e.g. street list page
        for line in text.splitlines():
            if not PDF_ROW_START.match(line):
                continue
            column = -1
            for weekday, day, rest in PDF_DAY_CELL.findall(line):
                for idx in range(column + 1, len(months)):
                    year, month = months[idx]
                    try:
                        date = datetime.date(year, month, int(day))
                    except ValueError:
                        continue
                    if date.weekday() == GERMAN_WEEKDAYS[weekday.casefold()]:
                        column = idx
                        break
                else:
                    break  # unexpected layout, skip the rest of this row
                for area in PDF_MARKER.findall(rest):
                    result.add((date, int(area)))
    return result


class Source:
    def __init__(
        self,
        municipal: str,
        restabfall: int,
        altpapier: int,
        bioabfall: int,
        gelbe_tonne: int | None = None,
        gelber_sack: int | None = None,
    ):
        self._municipal: str = municipal
        self._gelbe_tonne: int | None = gelbe_tonne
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

    def _fetch_county(self) -> list[Collection]:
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
        # type at all. E.g. the 2027 calendars contain no Gelber Sack dates,
        # which must not break existing configurations.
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

    def _fetch_prezero(self) -> list[Collection]:
        if self._gelbe_tonne is None:
            return []

        wanted = _normalize_calendar_name(self._municipal)
        keyword = next(
            (kw for key, kw in PREZERO_KEYWORDS.items() if wanted.startswith(key)),
            None,
        )
        if keyword is None:
            raise SourceArgumentNotFound(
                "municipal",
                self._municipal,
                "No Gelbe Tonne calendar from PreZero is known for this municipality.",
            )

        r = requests.get(PREZERO_URL, headers=HEADERS)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        urls = [
            urljoin(PREZERO_URL, str(link["href"]))
            for link in soup.select('a[href*="/asset/download/"]')
            if keyword in link.get_text(" ", strip=True).casefold()
        ]
        if not urls:
            raise SourceArgumentNotFound(
                "municipal",
                self._municipal,
                f"No Gelbe Tonne calendar found on {PREZERO_URL}.",
            )

        events: set[tuple[datetime.date, int]] = set()
        for url in dict.fromkeys(urls):
            r = requests.get(url, headers=HEADERS)
            r.raise_for_status()
            events |= _parse_prezero_pdf(r.content)

        areas = {area for _, area in events}
        if int(self._gelbe_tonne) not in areas:
            raise SourceArgumentNotFoundWithSuggestions(
                "gelbe_tonne", self._gelbe_tonne, sorted(areas)
            )

        return [
            Collection(
                date=date,
                t=COLLECTION_TYPE_GELBE_TONNE,
                icon=ICON_MAP[COLLECTION_TYPE_GELBE_TONNE],
            )
            for date, area in sorted(events)
            if area == int(self._gelbe_tonne)
        ]

    def fetch(self) -> list[Collection]:
        return self._fetch_county() + self._fetch_prezero()
