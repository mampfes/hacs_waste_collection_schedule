import datetime
import logging
import re
import unicodedata
from io import BytesIO
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)

_LOGGER = logging.getLogger(__name__)

TITLE = "Wrocław SZOT / SZOP (Ekosystem)"
DESCRIPTION = (
    "Source for the mobile textile (SZOT) and problem waste (SZOP) collection "
    "vehicles of Ekosystem Wrocław, Poland"
)
URL = "https://ekosystem.wroc.pl"
COUNTRY = "pl"

TEST_CASES = {
    "Biskupin, Sławka": {"osiedle": "Biskupin", "street": "Sławka"},
    "Ołbin, Żeromskiego": {"osiedle": "Ołbin", "street": "Żeromskiego"},
    "Szczepin (all stops)": {"osiedle": "Szczepin"},
    "Kozanów, Sielska": {"osiedle": "Kozanów", "street": "Sielska"},
    "Kozanów, Sielska (SZOP only)": {
        "osiedle": "Kozanów",
        "street": "Sielska",
        "services": ["SZOP"],
    },
}

ICON_MAP = {
    "SZOT": Icons.TEXTILE,
    "SZOP": Icons.HAZARDOUS,
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "Open https://ekosystem.wroc.pl/szot/ or https://ekosystem.wroc.pl/segregacja-odpadow/szop1/ and look up your district (osiedle) and the street of the stop in the schedule PDFs. A characteristic part of the name is enough, e.g. 'Kozanów' and 'Sielska'. Leave the street empty to get all stops in the district.",
}

PARAM_DESCRIPTIONS = {
    "en": {
        "osiedle": "District (osiedle) as written in the schedule PDF, or a characteristic part of it, e.g. 'Biskupin'",
        "street": "Optional: street (or part of the stop address) to keep only one stop, e.g. 'Sławka'",
        "services": "SZOT (clothes and textiles) and/or SZOP (problem waste). Both if empty.",
    },
}

PARAM_TRANSLATIONS = {
    "en": {
        "osiedle": "District (osiedle)",
        "street": "Street",
        "services": "Services",
    },
}

CONFIG_FLOW_TYPES = {
    "services": {
        "type": "SELECT",
        "values": ["SZOT", "SZOP"],
        "multiple": True,
    },
}

# The PDF file names change every month, so the schedules are discovered
# from the links on these pages.
SCHEDULE_PAGES = {
    "SZOT": "https://ekosystem.wroc.pl/szot/",
    "SZOP": "https://ekosystem.wroc.pl/segregacja-odpadow/szop1/",
}
HEADERS = {"User-Agent": "Mozilla/5.0 (waste-collection-schedule)"}
IGNORED_PDF_KEYWORDS = ("regulamin", "plakat")

MONTHS = {
    "stycz": 1,
    "lut": 2,
    "mar": 3,
    "kwie": 4,
    "maj": 5,
    "czerw": 6,
    "lip": 7,
    "sierp": 8,
    "wrze": 9,
    "pazdz": 10,
    "listop": 11,
    "grud": 12,
}

TIME = r"(\d{1,2}[:.]\d{2})\s*[-–—]\s*(\d{1,2}[:.]\d{2})"
# SZOP: "02.09.2026 (środa) 16:00 – 17:00" (also typos like "14.010.2026")
SZOP_ROW_RE = re.compile(r"(\d{1,2})\.(\d{1,3})\.(\d{4})\s*(?:\([^)]*\))?\s*" + TIME)
# SZOT: "poniedziałek 2 listopad 16:00-17:00" (year taken from the page header)
SZOT_ROW_RE = re.compile(
    r"(?:\b(?:poniedzia\w+|wtorek|[sś]roda|czwartek|pi[aą]tek|sobota|niedziela)\s+)?"
    r"\b(\d{1,2})\s+([^\W\d_]{3,})\s+" + TIME,
    re.IGNORECASE,
)
MONTH_YEAR_RE = re.compile(r"\b([^\W\d_]{3,})\s+(20\d{2})\b")
# Page headers that end the text of the last row on a page.
HEADER_RE = re.compile(
    r"Samoch[oó]d Zbieraj|Samochodowy Punkt|Sektor\s*\d|Dzie[nń] i data"
    r"|Data i dzie[nń]|HARMONOGRAM PRACY",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    text = text.lower().replace("ł", "l")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _month(word: str) -> int | None:
    word = _normalize(word)
    for prefix, month in MONTHS.items():
        if word.startswith(prefix):
            return month
    return None


def _clean(text: str) -> str:
    match = HEADER_RE.search(text)
    if match:
        text = text[: match.start()]
    # drop a trailing "Październik 2026" month header (SZOP)
    for match in MONTH_YEAR_RE.finditer(text):
        if _month(match.group(1)):
            text = text[: match.start()]
            break
    return " ".join(text.split()).strip(" -–")


def parse_schedule(text: str) -> list[tuple[datetime.date, str, str]]:
    """Return (date, hours, stop) for every row of a SZOT or SZOP PDF."""
    # (position, month, year) of headers like "Listopad 2026"
    headers: list[tuple[int, int, int]] = []
    for m in MONTH_YEAR_RE.finditer(text):
        header_month = _month(m.group(1))
        if header_month:
            headers.append((m.start(), header_month, int(m.group(2))))

    def header_before(pos: int) -> tuple[int, int] | None:
        found = [(month, year) for p, month, year in headers if p < pos]
        return found[-1] if found else None

    rows = []
    for m in SZOP_ROW_RE.finditer(text):
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        header = header_before(m.start())
        # fix typos like "30.1.2026" in the "Listopad 2026" section
        if header and header[1] == year and str(month) in str(header[0]):
            month = header[0]
        try:
            date = datetime.date(year, month, day)
        except ValueError:
            continue
        rows.append((m.start(), m.end(), date, m.group(4), m.group(5)))
    for m in SZOT_ROW_RE.finditer(text):
        szot_month = _month(m.group(2))
        header = header_before(m.start())
        if szot_month is None or header is None:
            continue
        try:
            date = datetime.date(header[1], szot_month, int(m.group(1)))
        except ValueError:
            continue
        rows.append((m.start(), m.end(), date, m.group(3), m.group(4)))
    rows.sort()

    entries = []
    for i, (_, end, date, start_time, end_time) in enumerate(rows):
        next_start = rows[i + 1][0] if i + 1 < len(rows) else len(text)
        stop = _clean(text[end:next_start])
        if not stop or _normalize(stop).startswith("kurs odwolany"):
            continue
        hours = f"{start_time.replace('.', ':')}-{end_time.replace('.', ':')}"
        entries.append((date, hours, stop))
    return entries


def _parse_hours(hours: str) -> tuple[datetime.time, datetime.time]:
    start, end = hours.split("-")
    return (
        datetime.datetime.strptime(start, "%H:%M").time(),
        datetime.datetime.strptime(end, "%H:%M").time(),
    )


def _matches(needle: str, haystack: str) -> bool:
    # ignore Polish case endings of longer words ("Sielska" / "ul. Sielskiej")
    return all(
        (word[:-2] if len(word) > 5 and word.isalpha() else word) in haystack
        for word in _normalize(needle).split()
    )


class Source:
    def __init__(
        self,
        osiedle: str,
        street: str | None = None,
        services: list[str] | str | None = None,
    ):
        self._osiedle = osiedle
        self._street = street or ""
        if isinstance(services, str):
            services = [services]
        self._services = [s.strip().upper() for s in services or []] or list(
            SCHEDULE_PAGES
        )
        unknown = [s for s in self._services if s not in SCHEDULE_PAGES]
        if unknown:
            raise SourceArgumentNotFoundWithSuggestions(
                "services", unknown[0], list(SCHEDULE_PAGES)
            )
        self._session = requests.Session()
        self._session.headers.update(HEADERS)

    def _get_pdf_links(self, page_url: str) -> tuple[list[str], list[str]]:
        """Return schedule PDF URLs and the district names listed with them."""
        r = self._session.get(page_url, timeout=30)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")

        urls: list[str] = []
        districts: list[str] = []
        for a in soup.find_all("a", href=True):
            href = urljoin(page_url, str(a["href"]))
            label = " ".join(a.get_text(" ").split())
            if not href.lower().split("?")[0].endswith(".pdf"):
                continue
            if any(k in f"{href} {label}".lower() for k in IGNORED_PDF_KEYWORDS):
                continue
            if href not in urls:
                urls.append(href)
            # SZOP links look like "Sektor I - Stare Miasto, Ołbin, ..."
            if " - " in label and label.lower().startswith("sektor"):
                districts += [d.strip() for d in label.split(" - ", 1)[1].split(",")]
        return urls, districts

    def _get_pdf_text(self, url: str) -> str:
        r = self._session.get(url, timeout=60)
        r.raise_for_status()
        reader = PdfReader(BytesIO(r.content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    def fetch(self) -> list[Collection]:
        districts: list[str] = []
        district_stops: set[str] = set()
        entries: list[Collection] = []
        seen = set()

        for waste_type in self._services:
            page_url = SCHEDULE_PAGES[waste_type]
            urls, page_districts = self._get_pdf_links(page_url)
            districts += page_districts
            if not urls:
                raise Exception(f"No {waste_type} schedule PDF found on {page_url}")

            for url in urls:
                try:
                    rows = parse_schedule(self._get_pdf_text(url))
                except Exception as e:
                    _LOGGER.warning(
                        "Could not read %s schedule %s: %s", waste_type, url, e
                    )
                    continue

                for date, hours, stop in rows:
                    normalized = _normalize(stop)
                    if not _matches(self._osiedle, normalized):
                        continue
                    district_stops.add(stop)
                    if not _matches(self._street, normalized):
                        continue
                    key = (date, waste_type, hours, normalized)
                    if key in seen:
                        continue
                    seen.add(key)
                    start_time, end_time = _parse_hours(hours)
                    entries.append(
                        Collection(
                            date=date,
                            start_time=start_time,
                            end_time=end_time,
                            t=waste_type,
                            icon=ICON_MAP.get(waste_type),
                            location=stop,
                            description=f"{hours}, {stop}",
                        )
                    )

        if not district_stops:
            raise SourceArgumentNotFoundWithSuggestions(
                "osiedle", self._osiedle, sorted(set(districts))
            )
        if not entries:
            raise SourceArgumentNotFoundWithSuggestions(
                "street", self._street, sorted(district_stops)
            )
        return entries
