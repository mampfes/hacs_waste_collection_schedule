"""AmbergCalendar calendar retrieval and record parsing.

HTTP uses the pipeline session; parsers emit dated records for a transformer.
"""

from datetime import date, timedelta
from typing import Any

from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
)
from waste_collection_schedule.parsers import Parser, XlsxParser
from waste_collection_schedule.retrievers import RetrieverFunc

VALID_ZONES = [
    f"{letter}{num}"
    for letter in ("A", "B", "C", "D", "E")
    for num in ("1", "2", "3", "4")
]
WASTE_COLUMNS = {
    5: "Rest- und Biomüll",
    7: "Papiertonne",
    8: "Gelber Sack",
    9: "Problemmüll",
    10: "Häckselgut",
    11: "Sperrmüll",
}
_EXCEL_EPOCH = date(1899, 12, 30)
# Columns A..N of the Dateneingabe sheet (date, ..., zone letter, waste columns).
_MAX_COLS = 14
# For 2027 the city dropped the year from its file names, so both known naming
# schemes are tried for the current and the next year.
_STREET_DIR_URLS = (
    "https://amberg.de/fileadmin/Abfallberatung/Abfuhrkalender/{year}/ICS/{year}_Strassenverzeichnis.json",
    "https://amberg.de/fileadmin/Abfallberatung/Abfuhrkalender/{year}/ICS/Strassenverzeichnis.json",
)
_XLSX_URLS = (
    "https://amberg.de/fileadmin/Abfallberatung/Abfuhrkalender/{year}/ICS/Abfuhrkalender_{year}_Online{zone}.xlsx",
    "https://amberg.de/fileadmin/Abfallberatung/Abfuhrkalender/{year}/ICS/Abfuhrkalender_Online{zone}.xlsx",
)


def _years() -> list[int]:
    today = date.today()
    return [today.year, today.year + 1]


def _get_published(session, urls: tuple[str, ...], timeout: int, **fmt) -> Any | None:
    """Return the first URL variant that exists, or None if all of them are 404.

    Only a 404 means "not published"; any other error is raised, so an outage
    cannot silently drop a year.
    """
    for template in urls:
        response = session.get(template.format(**fmt), timeout=timeout)
        if response.status_code == 404:
            continue
        response.raise_for_status()
        return response
    return None


def _parse_xlsx(
    response: Any, zone_letter: str, sub_number: str, source: BaseSource
) -> list[dict]:
    """Parse the Dateneingabe sheet from an xlsx file for the given zone."""
    collections: list[dict] = []
    # Raw serials (dates=False): column A holds the collection date as an
    # Excel serial number.
    grid = XlsxParser(sheet="Dateneingabe", dates=False)(response, source)
    for row in grid[1:]:
        vals = row + [None] * (_MAX_COLS - len(row))
        if not vals[0] or vals[2] != zone_letter:
            continue
        try:
            serial = int(float(vals[0]))
        except (ValueError, TypeError):
            continue
        event_date = _EXCEL_EPOCH + timedelta(days=serial)
        for col_idx, waste_name in WASTE_COLUMNS.items():
            col_val = vals[col_idx]
            if col_val and sub_number in str(col_val):
                collections.append({"date": event_date, "type": waste_name})
    return collections


def _retrieve(source: BaseSource) -> Any:
    if not source.params["street"] and (not source.params["zone"]):
        raise SourceArgumentRequired(
            "street or zone", "Either 'street' or 'zone' must be provided."
        )
    street_name = source.params["street"]
    zone_param = source.params["zone"]
    responses: list[tuple[Any, str, str]] = []
    for year in _years():
        zone: str
        if street_name is not None:
            resp = _get_published(source.session, _STREET_DIR_URLS, 30, year=year)
            if resp is None:
                continue
            directory = resp.json()
            street_key = (
                next((k for k in directory[0].keys() if k != "gebiet"), None)
                if directory
                else None
            )
            if street_key is None:
                raise ValueError("Unexpected street directory format")
            match = next(
                (entry for entry in directory if entry[street_key] == street_name),
                None,
            )
            if match is None:
                all_streets = sorted(
                    entry[street_key] for entry in directory if street_key in entry
                )
                raise SourceArgumentNotFoundWithSuggestions(
                    "street", street_name, all_streets
                )
            zone = match["gebiet"].upper()
        else:
            zone = str(zone_param).upper()
            if zone not in VALID_ZONES:
                raise SourceArgumentNotFoundWithSuggestions("zone", zone, VALID_ZONES)
        xlsx = _get_published(source.session, _XLSX_URLS, 60, year=year, zone=zone)
        if xlsx is not None:
            responses.append((xlsx, zone[0], zone[1]))
    if not responses:
        raise ValueError("No Amberg calendar published for the current or next year")
    return responses


def _parse(source: BaseSource, raw) -> list[dict[str, Any]]:
    collections: list[dict[str, Any]] = []
    for resp, zone_letter, sub_number in raw:
        collections.extend(_parse_xlsx(resp, zone_letter, sub_number, source))
    return collections


class CalendarRetriever(RetrieverFunc):
    """Retrieve the calendar and context needed to interpret it."""

    def __call__(self, source: BaseSource) -> Any:
        return _retrieve(source)


class CalendarParser(Parser[list[dict[str, Any]]]):
    """Read provider records without classifying their waste types."""

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        if source is None:
            raise ValueError("Calendar parser requires a source")
        return _parse(source, response)
