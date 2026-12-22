"""COGESA S.p.A. eco-calendars, Abruzzo, Italy.

COGESA publishes one dated PDF calendar per municipality (a few small
municipalities share one, e.g. the seven Valle Subequana towns), split
into domestic (``UD``) and non-domestic (``UND``) users, or a single
combined ``UD-E-UND`` file. The files live in the WordPress uploads
tree of cogesambiente.it under a predictable name::

    /wp-content/uploads/<upload year>/<upload month>/<STEM>-<UD|UND>-<year>.pdf

The upload month is not stable: most calendars for a year appear the
previous December, a few only the following January, so each year is
looked up in December, January, November and February in that order.
The HTML pages of the site answer 403 to automated clients; the PDF
files themselves are served normally.

Every calendar is a printed month grid: two pages, six month columns
per page, one row per day, the waste type printed in the day's cell.
Public holidays are already reflected in the printed dates (a holiday
cell is empty or the collection is moved to another printed day).
Sulmona's calendar splits each month into Zona A and Zona B columns.
The layout is not identical everywhere (a standard COGESA template,
plus municipality-made variants for Pettorano sul Gizio, Corfinio and
Raiano), so the grid reader below works from the month headings and
day numbers it finds rather than from fixed coordinates.

Verified on 2026-12-22: 51 municipalities publish a readable 2026 calendar this
way (see ``doc/regions/cogesa_it.yaml``); the 2027 rollout had started
(14 of the 45 calendar files already online, the rest expected in
January as in previous years). COGESA shareholder municipalities
served by other operators (Pratola Peligna, Bussi sul Tirino, Fagnano
Alto, Villa Sant'Angelo, ...) and municipalities without a readable
calendar file on the site (Cocullo, Scontrone, Pescocostanzo, and
Anversa degli Abruzzi, whose PDFs are scanned images) are not listed.
Corfinio's non-domestic PDF is likewise a scanned image, so only its
domestic calendar is offered.
"""

import datetime
import re
import unicodedata
from typing import TYPE_CHECKING, Any

from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import PdfRow
from waste_collection_schedule.preprocessors import Preprocessor
from waste_collection_schedule.retrievers import YearlyRetriever

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

BASE_URL = "https://cogesambiente.it"

# Municipality slug -> (PDF file stem, published user-type files).
# "UD" = utenze domestiche, "UND" = utenze non domestiche,
# "UD-E-UND" = one combined calendar for both. The seven Valle
# Subequana municipalities share a single calendar file.
CALENDARS: dict[str, tuple[str, tuple[str, ...]]] = {
    "acciano": ("VALLE-SUBEQUANA", ("UD", "UND")),
    "ateleta": ("ATELETA", ("UD", "UND")),
    "barete": ("BARETE", ("UD", "UND")),
    "barisciano": ("BARISCIANO", ("UD", "UND")),
    "barrea": ("BARREA", ("UD", "UND")),
    "bugnara": ("BUGNARA", ("UD", "UND")),
    "calascio": ("CALASCIO", ("UD", "UND")),
    "campo-di-giove": ("CAMPO-DI-GIOVE", ("UD", "UND")),
    "cansano": ("CANSANO", ("UD", "UND")),
    "capestrano": ("CAPESTRANO", ("UD", "UND")),
    "caporciano": ("CAPORCIANO", ("UD", "UND")),
    "carapelle-calvisio": ("CARAPELLE-CALVISIO", ("UD", "UND")),
    "castel-del-monte": ("CASTEL-DEL-MONTE", ("UD", "UND")),
    "castel-di-ieri": ("VALLE-SUBEQUANA", ("UD", "UND")),
    "castel-di-sangro": ("CASTEL-DI-SANGRO", ("UD", "UND")),
    "castelvecchio-calvisio": ("CASTELVECCHIO-CALVISIO", ("UD", "UND")),
    "castelvecchio-subequo": ("VALLE-SUBEQUANA", ("UD", "UND")),
    "castiglione-a-casauria": ("CASTIGLIONE_CASAURIA", ("UD-E-UND",)),
    "civitella-alfedena": ("CIVITELLA-ALFEDENA", ("UD", "UND")),
    "collepietro": ("COLLEPIETRO", ("UD", "UND")),
    "corfinio": ("CORFINIO", ("UD",)),
    "fontecchio": ("FONTECCHIO", ("UD", "UND")),
    "fossa": ("FOSSA", ("UD", "UND")),
    "gagliano-aterno": ("VALLE-SUBEQUANA", ("UD", "UND")),
    "goriano-sicoli": ("VALLE-SUBEQUANA", ("UD", "UND")),
    "introdacqua": ("INTRODACQUA", ("UD", "UND")),
    "molina-aterno": ("VALLE-SUBEQUANA", ("UD", "UND")),
    "navelli": ("NAVELLI", ("UD", "UND")),
    "ocre": ("OCRE", ("UD", "UND")),
    "ofena": ("OFENA", ("UD", "UND")),
    "opi": ("OPI", ("UD", "UND")),
    "pacentro": ("PACENTRO", ("UD", "UND")),
    "pettorano-sul-gizio": ("PETTORANO", ("UD", "UND")),
    "poggio-picenze": ("POGGIO-PICENZE", ("UD", "UND")),
    "prata-dansidonia": ("PRATA-DANSIDONIA", ("UD",)),
    "prezza": ("PREZZA", ("UD-E-UND",)),
    "raiano": ("RAIANO", ("UD-E-UND",)),
    "roccacasale": ("ROCCACASALE", ("UD", "UND")),
    "san-benedetto-in-perillis": ("SAN-BENEDETTO-IN-PERILLIS", ("UD", "UND")),
    "san-demetrio-ne-vestini": ("SAN-DEMETRIO-NE-VESTINI", ("UD", "UND")),
    "santeusanio-forconese": ("SANTEUSANIO-FORCONESE", ("UD", "UND")),
    "santo-stefano-di-sessanio": ("SANTO-STEFANO-DI-SESSANIO", ("UD", "UND")),
    "scanno": ("SCANNO", ("UD", "UND")),
    "secinaro": ("VALLE-SUBEQUANA", ("UD", "UND")),
    "sulmona": ("SULMONA", ("UD", "UND")),
    "tione-degli-abruzzi": ("TIONE-DEGLI-ABRUZZI", ("UD", "UND")),
    "tornimparte": ("TORNIMPARTE", ("UD", "UND")),
    "villa-santa-lucia-degli-abruzzi": ("VILLA-SANTA-LUCIA", ("UD", "UND")),
    "villalago": ("VILLALAGO", ("UD", "UND")),
    "villetta-barrea": ("VILLETTA-BARREA", ("UD", "UND")),
    "vittorito": ("VITTORITO", ("UD", "UND")),
}

_USER_TYPES = {"domestica": "UD", "non-domestica": "UND"}

# Upload folders to try for a calendar year, in order: the previous
# December is the norm, January the common exception.
_UPLOAD_MONTHS = ((-1, 12), (0, 1), (-1, 11), (0, 2))


def slugify(name: str) -> str:
    """Municipality slug ("Prata d'Ansidonia" -> "prata-dansidonia")."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("'", "")).strip("-")


def resolve_municipality(source: "BaseSource") -> str:
    """The configured municipality's slug, or an argument error."""
    name = str(source.params.get("municipality") or "")
    slug = slugify(name)
    if slug in CALENDARS:
        return slug
    raise SourceArgumentNotFoundWithSuggestions(
        "municipality",
        name,
        sorted(CALENDARS),
    )


def calendar_urls(slug: str, user_type: str, year: int) -> list[str]:
    """Candidate PDF URLs for one municipality, user type and year."""
    stem, kinds = CALENDARS[slug]
    if "UD-E-UND" in kinds:
        kind = "UD-E-UND"
    else:
        kind = _USER_TYPES.get(user_type, "UD")
        if kind not in kinds:
            raise SourceArgumentNotFound(
                "user_type",
                user_type,
                "COGESA publishes no calendar for this user type in this municipality.",
            )
    return [
        f"{BASE_URL}/wp-content/uploads/{year + dy}/{month:02d}/"
        f"{stem}-{kind}-{year}.pdf"
        for dy, month in _UPLOAD_MONTHS
    ]


class CogesaRetriever(YearlyRetriever):
    """One PDF per year, trying the upload folders COGESA uses.

    The current year must answer (a 404 there surfaces as an error);
    from December the following year is attempted too and silently
    skipped while COGESA has not uploaded it yet, which for some
    municipalities only happens in January.
    """

    def __init__(self) -> None:
        super().__init__(prepare=resolve_municipality, fetch=self._fetch_year)

    @staticmethod
    def _fetch_year(source: "BaseSource", year: int, slug: Any):
        user_type = str(source.params.get("user_type") or "domestica")
        last = None
        for url in calendar_urls(slug, user_type, year):
            response = source.session.get(url, timeout=30)
            if response.status_code == 200 and response.content[:4] == b"%PDF":
                return response
            last = response
        # No candidate answered: surface the last status (a 404 while
        # next year's calendar is not up yet is skipped by the yearly
        # rollover; for the current year it is a real error).
        if last is not None:
            last.raise_for_status()
        return last


_MONTHS = {
    "GENNAIO": 1,
    "FEBBRAIO": 2,
    "MARZO": 3,
    "APRILE": 4,
    "MAGGIO": 5,
    "GIUGNO": 6,
    "LUGLIO": 7,
    "AGOSTO": 8,
    "SETTEMBRE": 9,
    "OTTOBRE": 10,
    "NOVEMBRE": 11,
    "DICEMBRE": 12,
}

# Waste-type labels as printed in the day cells, mapped to the key the
# source's transformer resolves. Combined labels ("ORG/VETRO",
# "PLAST/SECCO") yield one entry per fraction. Pettorano's non-domestic
# calendar prints two-letter codes instead of full labels.
_TYPE_RE = re.compile(r"ORGANICO|SECCO|VETRO|CARTA|PLAST(?:ICA)?|ORG(?![A-Z])")
_CODE_RE = re.compile(r"^(OR|VE|CA|SE|PL)$")
_CODES = {
    "OR": "ORGANICO",
    "VE": "VETRO",
    "CA": "CARTA",
    "SE": "SECCO",
    "PL": "PLASTICA",
}
_DAY_RE = re.compile(r"^(\d{1,2})(?!\d)")
_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_ZONE_RE = re.compile(r"^ZONA\s+([A-Z](?:\+[A-Z])?)$")

# A type label belongs to the day number nearest it vertically in its
# month column; the municipality-made layouts offset labels by a few
# points from their day row, the standard template prints them level.
_MAX_LABEL_OFFSET = 10.0


def _types_in(text: str) -> list[str]:
    upper = text.upper()
    found = []
    for match in _TYPE_RE.finditer(upper):
        token = match.group()
        found.append("PLASTICA" if token.startswith("PLAST") else token)
        if token == "ORG":
            found[-1] = "ORGANICO"
    if not found:
        for word in upper.replace("/", " ").split():
            if _CODE_RE.match(word):
                found.append(_CODES[word])
    return found


class CogesaGrid(Preprocessor[list[PdfRow], "tuple[datetime.date, str]"]):
    """Read one COGESA month-grid PDF into ``(date, waste type)`` rows.

    Works per page from the printed month headings: their centres
    define the month columns, the day numbers below anchor the rows,
    and every waste-type label is assigned to its month column and
    nearest day. Where a month is split into zones (Sulmona), the
    configured ``area`` selects its sub-column; a zoned calendar
    without an area is an argument error rather than a merged guess.
    """

    def __call__(self, records: list[PdfRow], source: "BaseSource | None" = None):
        area = ""
        if source is not None:
            area = str(source.params.get("area") or "").strip().upper()
            area = area.removeprefix("ZONA").strip()
        year = self._year(records)
        seen_months: set[int] = set()
        results: set[tuple[datetime.date, str]] = set()
        for page in sorted({row.page for row in records}):
            rows = [row for row in records if row.page == page]
            heading = self._month_heading(rows)
            if heading is None:
                continue
            heading_y, columns = heading
            seen_months.update(month for month, _ in columns)
            bounds = self._bounds(columns)
            zones = self._zones(rows, heading_y, bounds)
            if zones and not area:
                raise SourceArgumentNotFound(
                    "area",
                    "",
                    "this calendar is split into zones; set area to "
                    + " or ".join(f"'Zona {z}'" for z in sorted(zones))
                    + ".",
                )
            anchors, labels = self._cells(rows, heading_y, bounds)
            for column, day, y, text, centre in labels:
                month = columns[column][0]
                if zones and not self._zone_matches(zones, column, centre, area):
                    continue
                if day is None:
                    day = self._nearest_day(anchors.get(column, []), y)
                if day is None:
                    continue
                try:
                    date = datetime.date(year, month, day)
                except ValueError:
                    continue
                for waste_type in _types_in(text):
                    results.add((date, waste_type))
        if seen_months != set(range(1, 13)) or not results:
            raise ValueError(
                "COGESA calendar must contain twelve month columns with "
                f"collections, found months {sorted(seen_months)}"
            )
        return sorted(results)

    @staticmethod
    def _year(records: list[PdfRow]) -> int:
        years = [
            int(match.group(1))
            for row in records
            for word in row.words
            for match in _YEAR_RE.finditer(word.text)
        ]
        if not years:
            raise ValueError("COGESA calendar does not print its year")
        return max(set(years), key=years.count)

    @staticmethod
    def _month_heading(rows: list[PdfRow]):
        for row in rows:
            columns = sorted(
                (_MONTHS[word.text.upper()], (word.x0 + word.x1) / 2)
                for word in row.words
                if word.text.upper() in _MONTHS
            )
            if len(columns) >= 4:
                return row.y, columns
        return None

    @staticmethod
    def _bounds(columns: list[tuple[int, float]]) -> list[tuple[float, float]]:
        centres = [centre for _, centre in columns]
        bounds = []
        for index, centre in enumerate(centres):
            left = (
                (centres[index - 1] + centre) / 2
                if index
                else centre - (centres[1] - centre) / 2
            )
            right = (
                (centre + centres[index + 1]) / 2
                if index + 1 < len(centres)
                else centre + (centre - centres[index - 1]) / 2
            )
            bounds.append((left, right))
        return bounds

    @staticmethod
    def _column(bounds: list[tuple[float, float]], centre: float) -> int | None:
        for index, (left, right) in enumerate(bounds):
            if left <= centre < right:
                return index
        return None

    def _zones(self, rows, heading_y, bounds) -> dict[str, list[tuple[int, float]]]:
        """``{zone letter: [(column, centre)]}`` from the ZONA heading row."""
        zones: dict[str, list[tuple[int, float]]] = {}
        for row in rows:
            if not heading_y - 30 < row.y < heading_y:
                continue
            for word in row.words:
                match = _ZONE_RE.match(word.text.upper())
                if not match:
                    continue
                centre = (word.x0 + word.x1) / 2
                column = self._column(bounds, centre)
                if column is None:
                    continue
                for letter in match.group(1).split("+"):
                    zones.setdefault(letter, []).append((column, centre))
        return zones

    @staticmethod
    def _zone_matches(zones, column: int, centre: float, area: str) -> bool:
        # The label belongs to the zone sub-column nearest it in its
        # month; a combined "ZONA A+B" heading registers under both
        # letters at the same centre, so it matches either area.
        candidates = [
            (abs(centre - zone_centre), letter)
            for letter, spots in zones.items()
            for spot_column, zone_centre in spots
            if spot_column == column
        ]
        if not candidates:
            return True
        nearest = min(distance for distance, _ in candidates)
        return any(
            letter == area for distance, letter in candidates if distance == nearest
        )

    def _cells(self, rows, heading_y, bounds):
        """Day anchors per column and the labelled runs below the heading."""
        anchors: dict[int, list[tuple[float, int]]] = {}
        labels = []
        for row in rows:
            if row.y >= heading_y:
                continue
            for word in row.words:
                centre = (word.x0 + word.x1) / 2
                column = self._column(bounds, centre)
                if column is None:
                    continue
                day_match = _DAY_RE.match(word.text)
                day = int(day_match.group(1)) if day_match else None
                if day is not None and not 1 <= day <= 31:
                    day = None
                if day is not None:
                    anchors.setdefault(column, []).append((row.y, day))
                if _types_in(word.text):
                    labels.append((column, day, row.y, word.text, centre))
        return anchors, labels

    @staticmethod
    def _nearest_day(anchors: list[tuple[float, int]], y: float) -> int | None:
        if not anchors:
            return None
        offset, day = min((abs(anchor_y - y), day) for anchor_y, day in anchors)
        return day if offset <= _MAX_LABEL_OFFSET else None
