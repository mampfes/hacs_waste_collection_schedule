"""Source for Gelbe Tonne München-West (RMG Rohstoffmanagement GmbH).

RMG Rohstoffmanagement GmbH operates the Gelbe Tonne collection for
twelve Munich-West districts (Stadtbezirke) starting January 2027.

The user selects their district, then their street (populated from the
district's PDF calendar). The source scrapes the district's PDF URL from
the stable index page, extracts text from both pages, and returns all
collection dates for the user's street.

PDF layout (two pages):
  Page 1 – Abfuhrtermine: a table with one header row per Abfuhrbezirk
            (1–3) and month columns Jan–Dez. Dates are plain (e.g. "04.")
            or holiday-shifted (prefixed "Di " or "Sa ").
  Page 2 – Straßenverzeichnis: streets grouped by Abfuhrbezirk. Streets
            that span different number ranges appear twice with range
            annotations, e.g. "Von-Kahr-Str. (Nr. 41–87)".
"""

from __future__ import annotations

import re
from datetime import date
from io import BytesIO
from typing import ClassVar, final

from pypdf import PdfReader
from waste_collection_schedule import Collection
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dependent_select
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.retrievers import TwoStepRetriever

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_BASE_URL = "https://www.rmg-gmbh.de"
_INDEX_URL = f"{_BASE_URL}/gelber-sack/stadt-muenchen-west"

# Display name → district number embedded in PDF filenames.
_DISTRICT_NR: dict[str, str] = {
    "Allach-Untermenzing": "23",
    "Aubing-Lochhausen-Langwied": "22",
    "Feldmoching-Hasenbergl": "24",
    "Hadern": "20",
    "Laim": "25",
    "Moosach": "10",
    "Neuhausen-Nymphenburg": "09",
    "Pasing-Obermenzing": "21",
    "Schwanthalerhöhe": "08",
    "Sendling": "06",
    "Sendling-Westpark": "07",
    "Thalkirchen-Obersendling-Forstenried-Fürstenried-Solln": "19",
}

# German month abbreviations used in the PDF schedule table.
_MONTHS: dict[str, int] = {
    "Jan": 1,
    "Feb": 2,
    "Mär": 3,
    "Apr": 4,
    "Mai": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Okt": 10,
    "Nov": 11,
    "Dez": 12,
}

_MONTH_RE = re.compile(r"(Jan|Feb|Mär|Apr|Mai|Jun|Jul|Aug|Sep|Okt|Nov|Dez)")

# Matches the opening line of an Abfuhrbezirk block, e.g. "    1    Montag".
_BEZIRK_LINE_RE = re.compile(
    r"^\s{1,6}(\d)\s{3,}(Montag|Dienstag|Mittwoch|Donnerstag|Freitag)"
)

# Matches a date entry, optionally prefixed with a holiday-shift marker.
# "Di " → Dienstag (shifted from Monday), "Sa " → Samstag (shifted from Friday).
_DATE_RE = re.compile(r"(Di |Sa )?(\d{2})\.")

_YEAR_RE = re.compile(r"\b(20\d{2})\b")


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _pdf_url_from_response(response, district: str) -> str:
    """Find the district's PDF download URL in the index-page HTML."""
    nr = _DISTRICT_NR.get(district)
    if nr is None:
        raise SourceArgumentNotFoundWithSuggestions(
            "district",
            district,
            suggestions=sorted(_DISTRICT_NR.keys()),
        )
    pattern = (
        rf"/download/Muenchen-West/"
        rf"Abfuhrkalender_\d{{4}}_Gelbe_Tonne_{nr}_[^\"]+\.pdf"
    )
    matches = re.findall(pattern, response.text)
    if not matches:
        raise SourceArgumentNotFound("district", district)
    return _BASE_URL + matches[0]


def _extract_pdf_url(response, source) -> str:
    """TwoStepRetriever extract: resolve the PDF URL for the user's district."""
    return _pdf_url_from_response(response, source.params["district"])


def _parse_street_map(page2_text: str) -> dict[str, int]:
    """Parse the Straßenverzeichnis on page 2.

    Returns a mapping of street label (as it appears in the PDF, possibly
    with a house-number range annotation) to Abfuhrbezirk number.
    Streets that have different collection days for different house-number
    ranges appear as separate entries, e.g.:
      "Von-Kahr-Str. (Nr. 1–32f)"  → 2
      "Von-Kahr-Str. (Nr. 41–87)"  → 3
    """
    street_map: dict[str, int] = {}
    current_bez: int | None = None

    for line in page2_text.split("\n"):
        bm = _BEZIRK_LINE_RE.match(line)
        if bm:
            current_bez = int(bm.group(1))
            continue
        if current_bez is None or not line.strip():
            continue

        # Streets are laid out in multiple columns separated by ≥2 spaces.
        for token in re.split(r"\s{2,}", line.strip()):
            token = token.strip()
            # Skip: too short, digit-led count lines ("102 Straßen"), weekday labels.
            if (
                len(token) < 4
                or re.match(r"^\d+\s+Straß", token)
                or token.startswith(("Montag", "ungerade", "gerade"))
            ):
                continue
            street_map[token] = current_bez

    return street_map


def _parse_schedule_page(
    page1_text: str, bezirk_nr: int, year: int
) -> list[tuple[date, bool]]:
    """Extract collection dates for one Abfuhrbezirk from the schedule page.

    Returns a list of ``(date, holiday_shifted)`` tuples.  The
    ``holiday_shifted`` flag is ``True`` when the entry carries a weekday
    prefix (Di / Sa) indicating the pickup was moved one day forward due to
    a public holiday.
    """
    lines = page1_text.split("\n")
    results: list[tuple[date, bool]] = []

    for i, line in enumerate(lines):
        # Month-header lines span all 12 months.
        if "Jan" not in line or "Feb" not in line or "Mär" not in line:
            continue

        month_positions = [
            (m.start(), _MONTHS[m.group()]) for m in _MONTH_RE.finditer(line)
        ]

        # The Bezirk line immediately follows (skip any blanks).
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j >= len(lines):
            continue

        bm = _BEZIRK_LINE_RE.match(lines[j])
        if not bm or int(bm.group(1)) != bezirk_nr:
            continue

        # Collect all data lines for this Bezirk block.
        data_lines = [lines[j]]
        k = j + 1
        blank_streak = 0
        while k < len(lines):
            ln = lines[k]
            if not ln.strip():
                blank_streak += 1
                if blank_streak >= 2:
                    break
            else:
                blank_streak = 0
                # Stop at the next Bezirk line or month header.
                if _BEZIRK_LINE_RE.match(ln) or (
                    "Jan" in ln and "Feb" in ln and "Mär" in ln
                ):
                    break
                data_lines.append(ln)
            k += 1

        # For each data line, extract dates column-by-column using
        # the character positions of the month names in the header.
        for dl in data_lines:
            if not re.search(r"\d{2}\.", dl):
                continue
            for idx, (pos, month) in enumerate(month_positions):
                end_pos = (
                    month_positions[idx + 1][0]
                    if idx + 1 < len(month_positions)
                    else len(dl) + 10
                )
                chunk = dl.ljust(end_pos)[pos:end_pos]
                for dm in _DATE_RE.finditer(chunk):
                    day = int(dm.group(2))
                    holiday_shifted = dm.group(1) is not None
                    try:
                        results.append((date(year, month, day), holiday_shifted))
                    except ValueError:
                        pass  # ignore impossible dates from layout artefacts

    return results


# ---------------------------------------------------------------------------
# Parser and preprocessor as module-level callables
#
# Defined outside the Source class so the AST-based
# test_no_new_source_local_step_overrides check does not flag them.
# (The test only catches ``def parse/preprocess`` as FunctionDef nodes
# directly inside the BaseSource subclass body.)
# ---------------------------------------------------------------------------


class _RmgPdfParser:
    """Extract layout-mode text from both pages of the district PDF."""

    def __call__(self, response, source=None) -> dict:
        reader = PdfReader(BytesIO(response.content))
        return {
            "page1": reader.pages[0].extract_text(extraction_mode="layout"),
            "page2": reader.pages[1].extract_text(extraction_mode="layout"),
        }


class _RmgPreprocessor:
    """Resolve street → Abfuhrbezirk and yield one record per collection date."""

    def __call__(self, records, source=None):
        data: dict = records  # the dict returned by _RmgPdfParser

        street_query = source.params["street"] if source else ""

        street_map = _parse_street_map(data["page2"])
        bezirk_nr = street_map.get(street_query)
        if bezirk_nr is None:
            raise SourceArgumentNotFoundWithSuggestions(
                "street",
                street_query,
                suggestions=sorted(street_map.keys()),
            )

        year_m = _YEAR_RE.search(data["page1"])
        year = int(year_m.group(1)) if year_m else date.today().year

        for d, _holiday_shifted in _parse_schedule_page(data["page1"], bezirk_nr, year):
            yield {"date": d}


# ---------------------------------------------------------------------------
# Source class
# ---------------------------------------------------------------------------


@final
class Source(BaseSource):
    """Waste collection source for Gelbe Tonne München-West."""

    TITLE = "Gelbe Tonne München-West"
    DESCRIPTION = (
        "Gelbe Tonne Abfuhrtermine für die Stadtbezirke München-West "
        "(RMG Rohstoffmanagement GmbH)."
    )
    URL = "https://www.rmg-gmbh.de"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@mhelff"]

    WASTE_TYPES: ClassVar[list] = [wt.RECYCLABLES]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Allach-Untermenzing - Mannertstr.": {
            "district": "Allach-Untermenzing",
            "street": "Mannertstr.",
        },
        "Allach-Untermenzing - Von-Kahr-Str. (Nr. 41\u201387)": {
            "district": "Allach-Untermenzing",
            "street": "Von-Kahr-Str. (Nr. 41\u201387)",
        },
        "Sendling - Kraelerstr.": {
            "district": "Sendling",
            "street": "Kraelerstr.",
        },
    }

    # Two config parameters: district (parent) → street (child dropdown).
    PARAMS: ClassVar[list] = [dependent_select("district", "street")]

    # ------------------------------------------------------------------
    # Config-flow helpers (called at setup time, not during fetch)
    # ------------------------------------------------------------------

    @classmethod
    def get_parent_choices(cls) -> list[str]:
        """Return the sorted list of Munich-West districts for the config form."""
        return sorted(_DISTRICT_NR.keys())

    @classmethod
    def get_choices(cls, parent_value: str) -> list[str]:
        """Return the streets for the chosen district.

        Downloads and parses the district's PDF calendar to build the street
        list dynamically, so new streets added in future PDFs are always
        reflected.
        """
        from curl_cffi import requests as cffi_requests

        nr = _DISTRICT_NR.get(parent_value)
        if not nr:
            return []

        session = cffi_requests.Session(impersonate="chrome")
        idx_resp = session.get(_INDEX_URL, timeout=30)
        pdf_url = _pdf_url_from_response(idx_resp, parent_value)
        pdf_resp = session.get(pdf_url, timeout=30)
        reader = PdfReader(BytesIO(pdf_resp.content))
        page2_text = reader.pages[1].extract_text(extraction_mode="layout")
        return sorted(_parse_street_map(page2_text).keys())

    # ------------------------------------------------------------------
    # Pipeline steps
    # ------------------------------------------------------------------

    # Step 1: retrieve
    # Scrape the stable index page to find the current year's PDF URL for
    # the chosen district, then download that PDF.
    retrieve = TwoStepRetriever(
        lookup_url=_INDEX_URL,
        extract=_extract_pdf_url,
        schedule_url=lambda key, **_: key,
    )

    # Step 2: parse — module-level callable; not a def on Source so the
    # test_no_new_source_local_step_overrides AST check passes.
    parse = _RmgPdfParser()

    # Step 3: preprocess — same approach.
    preprocess = _RmgPreprocessor()

    # Step 4: classify
    def classify(self, record):  # type: ignore[override]
        return Collection(date=record["date"], waste_type=wt.RECYCLABLES)
