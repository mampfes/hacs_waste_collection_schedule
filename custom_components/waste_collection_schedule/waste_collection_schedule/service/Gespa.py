"""GESPA S.p.A. (ex SERIT) calendars, Verona Nord, Italy.

GESPA publishes one dated yearly PDF calendar per municipality / zone
(76 files, 82 municipality-zone listings) linked from
gespaspa.it/it/page/calendari. The link text there is generic
("Calendario", "Calendario zona A", ...), so a calendar is identified
by its PDF file-name stem, which is stable across years apart from the
year suffix; the source resolves the current link from the index page
at every fetch, so it follows the index when next year's calendars
replace this year's.

Most calendars are a 28-page booklet: twelve months over two pages
each (days 1-16, then the rest), the weekday name printed for every
day and the collection type aligned with its day row, plus a final
page with the following January. Six booklets (Bosco Chiesanuova,
Fumane, Mozzecane, Sant'Ambrogio di Valpolicella, San Bonifacio and
Valeggio sul Mincio) print two zones side by side as separate
columns under "ZONA ..." headings; each zone is its own listing on
the same PDF. Valeggio sul Mincio uses a different one-page-per-month
layout with numbered weekdays, read by the same row alignment; its
December page also carries a next-January mini-calendar whose types
are not split by zone, so that month is left to next year's booklet.
Public holidays are already reflected in the printed dates (a
holiday row is empty, or the collection is moved to another printed
day, sometimes flagged "ATT.NE POSTICIPO/ANTICIPO").

Verified on 2026-12-22 against the live index: all 76 PDFs download
and parse into a full dated schedule. The 2027 booklets were being
distributed on paper in December 2026 but the online index still
listed the 2026 files, whose final page already carries January
2027.
"""

import calendar as _calendar
import datetime
import re
from typing import TYPE_CHECKING

from waste_collection_schedule.parsers import PdfDocumentLayout, PdfTextFragment
from waste_collection_schedule.preprocessors import Preprocessor

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

BASE_URL = "https://www.gespaspa.it"
INDEX_URL = f"{BASE_URL}/it/page/calendari"

# (listing name, PDF file-name stem before "-<year>", printed zone
# heading or None). The six two-zone booklets appear twice, once per
# zone column.
CALENDARS: tuple[tuple[str, str, str | None], ...] = (
    ("Affi", "AFFI", None),
    ("Arcole Zona Blu", "ARCOLE-Z.-BLU", None),
    ("Arcole Zona Gialla", "ARCOLE-Z.-GIALLA", None),
    ("Badia Calavena", "BADIA", None),
    ("Bosco Chiesanuova Zona A", "BOSCO-CHIESANUOVA-A-e-B", "ZONA A"),
    ("Bosco Chiesanuova Zona B", "BOSCO-CHIESANUOVA-A-e-B", "ZONA B"),
    ("Brentino Belluno", "BRENTINO", None),
    ("Brenzone sul Garda (Prada, Fasse)", "BRENZONE-FASSE", None),
    ("Brenzone sul Garda (Capoluogo, Zona Costiera)", "BRENZONE-CAPOLUOGO", None),
    ("Bussolengo Zona A", "Bussolengo-Zona-A", None),
    ("Bussolengo Zona B", "Bussolengo-Zona-B", None),
    ("Bussolengo (grandi utenze)", "Bussolengo-UT-Non-Domestiche", None),
    ("Buttapietra", "Buttapietra", None),
    ("Caldiero", "Caldiero", None),
    ("Caprino Veronese Zona Blu", "Caprino-Zona-Blu", None),
    ("Caprino Veronese Zona Verde", "Caprino-Zona-Verde", None),
    ("Castel D'Azzano", "CASTEL-DAZZANO", None),
    ("Castelnuovo del Garda", "Castelnuovo", None),
    ("Cavaion Veronese Zona A", "Cavaion-Zona-A", None),
    ("Cavaion Veronese Zona B", "Cavaion-Zona-B", None),
    ("Cazzano di Tramigna (Contrade)", "Cazzano-Contrade", None),
    ("Cazzano di Tramigna (Capoluogo)", "Cazzano-Capoluogo", None),
    ("Cerro Veronese", "Cerro", None),
    ("Colognola ai Colli", "Colognola-ai-Colli", None),
    ("Costermano sul Garda (utenze commerciali)", "Costermano-UT-Commerciali", None),
    ("Costermano sul Garda (utenze domestiche)", "Costermano-UT-Domestiche", None),
    ("Dolcè", "Dolce", None),
    ("Fumane Zona A", "Fumane-Zona-A-e-B", "ZONA A"),
    ("Fumane Zona B", "Fumane-Zona-A-e-B", "ZONA B"),
    ("Garda", "Garda", None),
    ("Grezzana Zona A", "Grezzana-Zona-A", None),
    ("Grezzana Zona B", "Grezzana-Zona-B", None),
    ("Illasi", "Illasi", None),
    ("Lavagno", "Lavagno", None),
    ("Lazise (utenze domestiche)", "Lazise-Domestiche", None),
    ("Lazise (utenze commerciali Colà)", "Lazise-Comm-Cola", None),
    ("Lazise (utenze commerciali Lazise, Pacengo)", "Lazise-Comm-Pacengo", None),
    ("Marano di Valpolicella", "Marano", None),
    ("Mezzane di Sotto", "Mezzane", None),
    ("Montecchia di Crosara", "Montecchia", None),
    ("Monteforte d'Alpone", "Monteforte-dAlpone", None),
    ("Mozzecane Zona A", "Mozzecane-Zona-A-e-B", "ZONA A"),
    ("Mozzecane Zona B", "Mozzecane-Zona-A-e-B", "ZONA B"),
    ("Negrar di Valpolicella Zona A", "Negrar-Zona-A", None),
    ("Negrar di Valpolicella Zona B", "Negrar-Zona-B", None),
    ("Pastrengo", "Pastrengo", None),
    ("Pescantina Zona A1", "Pescantina-A1", None),
    ("Pescantina Zona A2", "Pescantina-A2", None),
    ("Pescantina Zona B1", "Pescantina-B1", None),
    ("Pescantina Zona B2", "Pescantina-B2", None),
    ("Peschiera del Garda", "Peschiera", None),
    ("Povegliano Veronese Zona Blu", "Povegliano-Zona-Blu", None),
    ("Povegliano Veronese Zona Gialla", "Povegliano-Zona-Gialla", None),
    ("Rivoli Veronese", "Rivoli", None),
    ("Roncà", "Ronca", None),
    ("Roverè Veronese (San Vitale, San Rocco)", "Rovere-S.-Rocco-S.-Vitale", None),
    ("San Bonifacio Zona Blu", "San-Bonifacio-Blu-e-Rossa", "ZONA BLU"),
    ("San Bonifacio Zona Rossa", "San-Bonifacio-Blu-e-Rossa", "ZONA ROSSA"),
    ("San Giovanni Ilarione", "S.-Giovanni-Ilarione", None),
    ("San Martino Buon Albergo", "San-Martino", None),
    ("San Mauro di Saline (Velo, San Francesco)", "S-Mauro-Velo-S-Francesco", None),
    ("San Pietro in Cariano Zona A", "San-Pietro-Zona-A", None),
    ("San Pietro in Cariano Zona B", "San-Pietro-Zona-B", None),
    ("San Zeno di Montagna (utenze commerciali)", "San-Zeno-GU", None),
    ("San Zeno di Montagna (utenze domestiche)", "San-Zeno-Domestiche", None),
    ("Sant'Ambrogio di Valpolicella Zona A", "Sant-Ambrogio-A-B", "ZONA A"),
    ("Sant'Ambrogio di Valpolicella Zona B", "Sant-Ambrogio-A-B", "ZONA B"),
    ("Selva di Progno", "Selva-di-Progno", None),
    ("Soave", "Soave", None),
    ("Sona Zona Gialla", "Sona-Gialla", None),
    ("Sona Zona Rossa", "Sona-Rossa", None),
    ("Sona Zona Verde", "Sona-Verde", None),
    ("Tregnago", "Tregnago", None),
    ("Valeggio sul Mincio Zona A", "Calendario-Rifiuti-Valeggio", "ZONA A"),
    ("Valeggio sul Mincio Zona B", "Calendario-Rifiuti-Valeggio", "ZONA B"),
    ("Vestenanova", "Vestenanova", None),
    ("Villafranca di Verona Zona Arancio", "Villafranca-Arancio", None),
    ("Villafranca di Verona Zona Gialla A", "Villafranca-Giallo-A", None),
    ("Villafranca di Verona Zona Gialla B", "Villafranca-Giallo-B", None),
    ("Villafranca di Verona Zona Viola A", "Villafranca-Viola-A", None),
    ("Villafranca di Verona Zona Viola B", "Villafranca-Viola-B", None),
    ("Villafranca di Verona Zona ZAI", "Villafranca-ZAI", None),
)

CALENDAR_NAMES = [name for name, _stem, _zone in CALENDARS]
_BY_NAME = {name: (stem, zone) for name, stem, zone in CALENDARS}


def calendar_pattern(calendar: str, **_: object) -> str:
    """Index-link regex for one listing, capturing the calendar year."""
    stem, _zone = _BY_NAME[calendar]
    return rf"/{re.escape(stem)}[^/]*?-(20\d\d)(?![0-9])"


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
_WEEKDAYS = {
    "lunedì": 0,
    "martedì": 1,
    "mercoledì": 2,
    "giovedì": 3,
    "venerdì": 4,
    "sabato": 5,
    "domenica": 6,
}
# Printed collection labels, longest first so combined labels split
# greedily ("PLASTICA E LATTINE - UMIDO", "UMIDO SECCO").
_LABELS = (
    "PLASTICA E LATTINE",
    "PLASTICA LATTINE",
    "GR. UT. CARTA",
    "INGOMBRANTI",
    "UMIDO",
    "SECCO",
    "CARTA",
    "PLASTICA",
    "LATTINE",
    "VETRO",
    "VERDE",
)
_MONTH_RE = re.compile(r"(" + "|".join(_MONTHS) + r")(?:\s+(20\d\d))?")
_WEEKDAY_RE = re.compile(
    r"(lunedì|martedì|mercoledì|giovedì|venerdì|sabato|domenica)"
    r"(?:\s+(\d{1,2}))?",
    re.IGNORECASE,
)
_ZONE_RE = re.compile(r"ZONA\s+([A-ZÀ-Þ0-9]+)")


def _labels(text: str) -> list[str] | None:
    """Split a printed type cell into known labels, or None if not one.

    Accepts combined cells ("CARTA - UMIDO", "UMIDO SECCO") and a
    trailing "!!" holiday flag; rejects information-page text that
    merely mentions a type.
    """
    cleaned = text.upper().strip().rstrip("!").strip()
    if cleaned in ("NO SERVIZIO",) or cleaned.startswith("ATT"):
        return []
    parts = [part.strip() for part in cleaned.split(" - ")]
    labels: list[str] = []
    for part in parts:
        rest = part
        while rest:
            for label in _LABELS:
                if rest == label or rest.startswith(label + " "):
                    labels.append(label)
                    rest = rest[len(label) :].strip()
                    break
            else:
                return None
    return labels or None


class GespaBooklet(Preprocessor[PdfDocumentLayout, "tuple[datetime.date, str]"]):
    """Read a GESPA booklet layout into (date, printed label) rows.

    Month headings (next to their year) anchor each month; the
    weekday name printed for every day dates the rows in sequence
    and is validated against the real calendar, so a layout change
    fails loudly instead of shifting dates. A type cell belongs to
    the nearest day row on its page. In a two-zone booklet the type
    columns are split at the midpoint between the printed zone
    headings and only the configured zone is kept.
    """

    def __call__(
        self,
        layout: PdfDocumentLayout,
        source: "BaseSource | None" = None,
    ):
        zone = None
        if source is not None:
            _stem, zone = _BY_NAME[source.params["calendar"]]
        pages: dict[int, list[PdfTextFragment]] = {}
        for fragment in layout.fragments:
            pages.setdefault(fragment.page, []).append(fragment)

        # (year, month) -> next day number to assign, across the two
        # pages a booklet month spans.
        next_day: dict[tuple[int, int], int] = {}
        seen: set[tuple[datetime.date, str]] = set()
        for page in sorted(pages):
            fragments = pages[page]
            weekdays = []
            for fragment in fragments:
                match = _WEEKDAY_RE.fullmatch(fragment.text.strip())
                if match:
                    weekdays.append(
                        (
                            fragment,
                            _WEEKDAYS[match.group(1).lower()],
                            int(match.group(2)) if match.group(2) else None,
                        )
                    )
            if len(weekdays) < 10:
                continue
            # One weekday column per month block; a second, narrower
            # column is next January's mini-calendar (Valeggio), whose
            # types are not split by zone, so it is left to next
            # year's booklet.
            columns: list[list] = []
            for entry in sorted(weekdays, key=lambda e: e[0].x):
                if columns and entry[0].x - columns[-1][-1][0].x < 60:
                    columns[-1].append(entry)
                else:
                    columns.append([entry])
            column = columns[0]
            column.sort(key=lambda e: -e[0].y)
            month = self._month(fragments, column[0][0].x)
            if month is None:
                continue
            year, month_no = month

            days_in_month = _calendar.monthrange(year, month_no)[1]
            start = next_day.get((year, month_no), 1)
            rows: list[tuple[float, datetime.date]] = []
            for offset, (fragment, weekday, numbered) in enumerate(column):
                day = numbered if numbered is not None else start + offset
                if day > days_in_month:
                    raise ValueError(
                        f"GESPA calendar: day {day} in "
                        f"{year}-{month_no:02d} (page {page})"
                    )
                date = datetime.date(year, month_no, day)
                if date.weekday() != weekday:
                    raise ValueError(
                        f"GESPA calendar: {date} is not weekday "
                        f"{weekday} as printed (page {page})"
                    )
                rows.append((fragment.y, date))
            next_day[(year, month_no)] = rows[-1][1].day + 1
            if len(rows) < 10:
                continue
            spacing = abs(rows[0][0] - rows[1][0])
            tolerance = spacing * 0.45

            # Zone headings repeat in the information text on the
            # January page; the column heading is the highest one.
            heading_by_name: dict[str, tuple[float, float]] = {}
            for fragment in fragments:
                name = fragment.text.strip().upper()
                if _ZONE_RE.fullmatch(name) and (
                    name not in heading_by_name or fragment.y > heading_by_name[name][1]
                ):
                    heading_by_name[name] = (fragment.x, fragment.y)
            headings = sorted((x, name) for name, (x, _y) in heading_by_name.items())
            boundary: tuple[float | None, float | None] | None = None
            if zone is not None and len(headings) >= 2:
                xs = [x for x, _name in headings]
                index = [name for _x, name in headings].index(zone)
                if index == 0:
                    boundary = (None, (xs[0] + xs[1]) / 2)
                elif index == len(xs) - 1:
                    boundary = ((xs[-2] + xs[-1]) / 2, None)
                else:
                    boundary = (
                        (xs[index - 1] + xs[index]) / 2,
                        (xs[index] + xs[index + 1]) / 2,
                    )

            for fragment in fragments:
                labels = _labels(fragment.text)
                if not labels:
                    continue
                # Information boxes beside the grid ("INGOMBRANTI"
                # service notes) sit far right of the type columns.
                if fragment.x > 420 and column[0][0].x < 100:
                    continue
                if len(columns) > 1 and fragment.x > column[0][0].x + 340:
                    # Next January's mini-calendar beside the main
                    # month (Valeggio): its types are not split by
                    # zone, so they are left to next year's booklet.
                    continue
                if boundary is not None:
                    low, high = boundary
                    if low is not None and fragment.x < low:
                        continue
                    if high is not None and fragment.x >= high:
                        continue
                nearest_y, date = min(rows, key=lambda row: abs(row[0] - fragment.y))
                if abs(nearest_y - fragment.y) > tolerance:
                    continue
                for label in labels:
                    if (date, label) not in seen:
                        seen.add((date, label))
                        yield date, label

    @staticmethod
    def _month(
        fragments: list[PdfTextFragment], near_x: float
    ) -> tuple[int, int] | None:
        """The (year, month) heading printed on a page, if any.

        A month name counts only next to a year (the booklet prints
        "GENNAIO" beside "2026", Valeggio the same, and the final
        page "GENNAIO 2027"), which keeps information-page mentions
        of months out.
        """
        years = [
            fragment
            for fragment in fragments
            if re.fullmatch(r"20\d\d", fragment.text.strip())
        ]
        best: tuple[float, int, int] | None = None
        for fragment in fragments:
            match = _MONTH_RE.fullmatch(fragment.text.strip().upper())
            if not match:
                continue
            if match.group(2):
                distance = abs(fragment.x - near_x)
                if best is None or distance < best[0]:
                    best = (distance, int(match.group(2)), _MONTHS[match.group(1)])
                continue
            for year_fragment in years:
                if (
                    abs(fragment.x - year_fragment.x)
                    + abs(fragment.y - year_fragment.y)
                    < 120
                ):
                    distance = abs(fragment.x - near_x)
                    if best is None or distance < best[0]:
                        best = (
                            distance,
                            int(year_fragment.text.strip()),
                            _MONTHS[match.group(1)],
                        )
        return (best[1], best[2]) if best else None
