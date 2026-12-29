"""Mobile collection vehicle stops of Ekosystem Wrocław, Poland.

SZOT (clothes and textiles) and SZOP (problem waste) stops are published only
as text PDFs whose names change every month, linked from one page per vehicle.
"""

import datetime
import re
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from waste_collection_schedule import recurrence, retrievers
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.lookups import normalize_loose

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

SZOT_URL = "https://ekosystem.wroc.pl/szot/"
SZOP_URL = "https://ekosystem.wroc.pl/segregacja-odpadow/szop1/"
_IGNORED_PDF_KEYWORDS = ("regulamin", "plakat")

_TIME = r"(\d{1,2}[:.]\d{2})\s*[-–—]\s*(\d{1,2}[:.]\d{2})"
# SZOP: "02.09.2026 (środa) 16:00 – 17:00" (also typos like "14.010.2026")
_SZOP_ROW_RE = re.compile(r"(\d{1,2})\.(\d{1,3})\.(\d{4})\s*(?:\([^)]*\))?\s*" + _TIME)
# SZOT: "poniedziałek 2 listopad 16:00-17:00" (year taken from the page header)
_SZOT_ROW_RE = re.compile(
    r"(?:\b(?:poniedzia\w+|wtorek|[sś]roda|czwartek|pi[aą]tek|sobota|niedziela)\s+)?"
    r"\b(\d{1,2})\s+([^\W\d_]{3,})\s+" + _TIME,
    re.IGNORECASE,
)
_MONTH_YEAR_RE = re.compile(r"\b([^\W\d_]{3,})\s+(20\d{2})\b")
# Page headers that end the text of the last row on a page.
_HEADER_RE = re.compile(
    r"Samoch[oó]d Zbieraj|Samochodowy Punkt|Sektor\s*\d|Dzie[nń] i data"
    r"|Data i dzie[nń]|HARMONOGRAM PRACY",
    re.IGNORECASE,
)


def _links(response) -> "Iterable[tuple[str, str]]":
    """Yield ``(url, label)`` for every schedule PDF linked from a page."""
    soup = BeautifulSoup(response.text, "html.parser")
    for a in soup.find_all("a", href=True):
        href = urljoin(str(response.url), str(a["href"]))
        label = " ".join(a.get_text(" ").split())
        if not href.lower().split("?")[0].endswith(".pdf"):
            continue
        if any(k in f"{href} {label}".lower() for k in _IGNORED_PDF_KEYWORDS):
            continue
        yield href, label


def pdf_links(response, *_keys: Any, **_params: Any) -> list[str]:
    """``Lookup`` pick: the schedule PDFs linked from a vehicle's page."""
    urls = list(dict.fromkeys(url for url, _ in _links(response)))
    if not urls:
        raise ValueError(f"No schedule PDF found on {response.url}")
    return urls


def district_names(response, **_params: Any) -> list[str]:
    """``Suggestions`` pick: districts named in the SZOP link labels."""
    districts: set[str] = set()
    for _, label in _links(response):
        # "Sektor I - Stare Miasto, Ołbin, ..."
        if " - " in label and label.lower().startswith("sektor"):
            districts.update(d.strip() for d in label.split(" - ", 1)[1].split(","))
    return sorted(districts)


DISTRICT_SUGGESTIONS = retrievers.Suggestions(
    SZOP_URL, pick=district_names, fallback=[]
)

# One response per PDF of both vehicles.
RETRIEVER = retrievers.FanOutRetriever(
    prepare=retrievers.Chain(
        retrievers.Lookup(SZOT_URL, pick=pdf_links, raise_for_status=True),
        retrievers.Lookup(SZOP_URL, pick=pdf_links, raise_for_status=True),
    ),
    targets=lambda source, pages: [url for urls in pages for url in urls],
)


def _month(word: str) -> int | None:
    return recurrence.month(word, "pl")


def _clean(text: str) -> str:
    match = _HEADER_RE.search(text)
    if match:
        text = text[: match.start()]
    # drop a trailing "Październik 2026" month header (SZOP)
    for match in _MONTH_YEAR_RE.finditer(text):
        if _month(match.group(1)):
            text = text[: match.start()]
            break
    return " ".join(text.split()).strip(" -–")


def _time(value: str) -> datetime.time:
    hour, minute = re.split(r"[:.]", value)
    return datetime.time(int(hour), int(minute))


def parse_schedule(text: str) -> list[dict]:
    """Return one record per row of a SZOT or SZOP PDF."""
    # (position, month, year) of headers like "Listopad 2026"
    headers: list[tuple[int, int, int]] = []
    for m in _MONTH_YEAR_RE.finditer(text):
        header_month = _month(m.group(1))
        if header_month:
            headers.append((m.start(), header_month, int(m.group(2))))

    def header_before(pos: int) -> tuple[int, int] | None:
        found = [(month, year) for p, month, year in headers if p < pos]
        return found[-1] if found else None

    # (start, end, date, vehicle, from, to)
    rows: list[tuple[int, int, datetime.date, str, str, str]] = []
    for m in _SZOP_ROW_RE.finditer(text):
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        header = header_before(m.start())
        # fix typos like "30.1.2026" in the "Listopad 2026" section
        if header and header[1] == year and str(month) in str(header[0]):
            month = header[0]
        try:
            date = datetime.date(year, month, day)
        except ValueError:
            continue
        rows.append((m.start(), m.end(), date, "SZOP", m.group(4), m.group(5)))
    for m in _SZOT_ROW_RE.finditer(text):
        szot_month = _month(m.group(2))
        header = header_before(m.start())
        if szot_month is None or header is None:
            continue
        try:
            date = datetime.date(header[1], szot_month, int(m.group(1)))
        except ValueError:
            continue
        rows.append((m.start(), m.end(), date, "SZOT", m.group(3), m.group(4)))
    rows.sort()

    records = []
    for i, (_, end, date, vehicle, start_time, end_time) in enumerate(rows):
        next_start = rows[i + 1][0] if i + 1 < len(rows) else len(text)
        stop = _clean(text[end:next_start])
        if not stop or normalize_loose(stop).startswith("kurs odwolany"):
            continue
        records.append(
            {
                "date": date,
                "vehicle": vehicle,
                "start_time": _time(start_time),
                "end_time": _time(end_time),
                "stop": stop,
            }
        )
    return records


class ScheduleRows:
    """Turn the text of one schedule PDF into stop records."""

    def __call__(self, records: str, source: "BaseSource | None" = None) -> list[dict]:
        return parse_schedule(records)


def _matches(needle: str, haystack: str) -> bool:
    # ignore Polish case endings of longer words ("Sielska" / "ul. Sielskiej")
    return all(
        (word[:-2] if len(word) > 5 and word.isalpha() else word) in haystack
        for word in normalize_loose(needle).split()
    )


class StopFilter:
    """Keep the stops of the configured district and, optionally, street."""

    def __init__(self, district: str, street: str):
        self.district = district
        self.street = street

    def __call__(
        self, records: list[dict], source: "BaseSource | None" = None
    ) -> "Iterable[dict]":
        assert source is not None
        if not records:
            raise ValueError("No rows found in any schedule PDF")
        district = source.params[self.district]
        street = source.params[self.street] or ""

        district_stops: set[str] = set()
        matched: list[dict] = []
        seen = set()
        for record in records:
            normalized = normalize_loose(record["stop"])
            if not _matches(district, normalized):
                continue
            district_stops.add(record["stop"])
            if not _matches(street, normalized):
                continue
            key = (
                record["date"],
                record["vehicle"],
                record["start_time"],
                record["end_time"],
                normalized,
            )
            if key not in seen:
                seen.add(key)
                matched.append(record)

        if not district_stops:
            raise SourceArgumentNotFoundWithSuggestions(
                self.district, district, DISTRICT_SUGGESTIONS(source)
            )
        if not matched:
            raise SourceArgumentNotFoundWithSuggestions(
                self.street, street, sorted(district_stops)
            )
        return matched


def description(record: dict) -> str:
    return (
        f"{record['vehicle']} {record['start_time']:%H:%M}-"
        f"{record['end_time']:%H:%M}, {record['stop']}"
    )
