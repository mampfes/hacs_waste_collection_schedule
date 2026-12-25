"""BohdanecXlsxCalendar retrieval and parsing, using the pipeline HTTP session."""

import datetime as dt
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit
from zipfile import BadZipFile

from bs4 import BeautifulSoup
from curl_cffi import requests
from lxml.etree import XMLSyntaxError

from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.parsers import Parser, XlsxParser
from waste_collection_schedule.response_shape import ResponseShapeError
from waste_collection_schedule.retrievers import RetrieverFunc

OFFICIAL_PAGE_URL = "https://lazne.bohdanec.cz/svozovy%2Dkalendar/ms-2523"

HEADERS = {"user-agent": "Mozilla/5.0"}
MAX_FILE_BYTES = 1 * 1024 * 1024
_LOGGER = logging.getLogger(__name__)
_INTERSTITIAL_TEXT = "Pro zobrazení požadované stránky"
_HOST = "lazne.bohdanec.cz"
_EXPIRY_WARNING_DAYS = 30


@dataclass(frozen=True)
class _CalendarLink:
    url: str
    year: int | None = None


@dataclass(frozen=True)
class _CalendarDocument:
    content: bytes
    link: _CalendarLink | None = None


@dataclass
class _CalendarState:
    links: list[_CalendarLink] = field(default_factory=list)
    last_dates: dict[int, dt.date] = field(default_factory=dict)
    records: list[dict[str, Any]] = field(default_factory=list)
    fallback_active: bool = False
    warned_end: dt.date | None = None


def _state(source: BaseSource) -> _CalendarState:
    # Pipeline components are shared by all instances; remember data on the
    # individual source so configurations cannot share fallback URLs.
    state = getattr(source, "_bohdanec_state", None)
    if state is None:
        state = _CalendarState()
        setattr(source, "_bohdanec_state", state)  # noqa: B010
    return state


MONTHS = {
    "Leden": 1,
    "Únor": 2,
    "Březen": 3,
    "Duben": 4,
    "Květen": 5,
    "Červen": 6,
    "Červenec": 7,
    "Srpen": 8,
    "Září": 9,
    "Říjen": 10,
    "Listopad": 11,
    "Prosinec": 12,
}


def _collect_rows(grid: list[list[Any]]) -> dict[int, dict[int, str]]:
    """Non-empty, stripped cell texts by row and zero-based column (A = 0)."""
    rows: dict[int, dict[int, str]] = {}
    for row_idx, row in enumerate(grid, start=1):
        for col_idx, value in enumerate(row):
            if value is None:
                continue
            text = str(value).strip()
            if text:
                rows.setdefault(row_idx, {})[col_idx] = text
    return rows


def _collect_month_rows(rows: dict[int, dict[int, str]]) -> list[tuple[int, int]]:
    month_rows: list[tuple[int, int]] = []
    for row_idx, row in rows.items():
        text = row.get(0)
        if text in MONTHS:
            month_rows.append((row_idx, MONTHS[text]))
    return month_rows


def _extract_year(rows: dict[int, dict[int, str]]) -> int:
    for row in rows.values():
        for text in row.values():
            m = re.search("\\b(20\\d{2})\\b", text)
            if m:
                return int(m.group(1))
    raise ValueError("Year not found in XLSX.")


def _official_url(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.netloc.lower() == _HOST


def _get_official(url: str, session: requests.Session, headers: dict[str, str]):
    # Validate the target before each hop, including HTTP redirects.
    for _ in range(4):
        if not _official_url(url):
            raise ValueError("Calendar link is outside the official city website")
        response = session.get(url, timeout=30, headers=headers, allow_redirects=False)
        if response.status_code not in (301, 302, 303, 307, 308):
            response.raise_for_status()
            return response
        location = response.headers.get("Location")
        if not location:
            raise ValueError("City website returned a redirect without a location")
        url = urljoin(url, location)
    raise ValueError("Too many redirects on the city website")


def _download_xlsx(
    url: str, session: requests.Session, *, official: bool = False
) -> bytes:
    r = (
        _get_official(url, session, HEADERS)
        if official
        else session.get(url, timeout=30, headers=HEADERS)
    )
    r.raise_for_status()
    content_length = r.headers.get("Content-Length")
    if content_length and int(content_length) > MAX_FILE_BYTES:
        raise ValueError(f"XLSX file is too large (> {MAX_FILE_BYTES} bytes): {url}")
    if len(r.content) > MAX_FILE_BYTES:
        raise ValueError(f"XLSX file is too large (> {MAX_FILE_BYTES} bytes): {url}")
    if not r.content.startswith(b"PK\x03\x04"):
        raise ValueError(f"URL does not point to an XLSX file: {url}")
    return r.content


def _discover_xlsx_urls(
    page_url: str, session: requests.Session
) -> list[_CalendarLink]:
    page = _get_official(page_url, session, HEADERS)
    soup = BeautifulSoup(page.text, "html.parser")
    if _INTERSTITIAL_TEXT in soup.get_text(" "):
        targets = []
        for anchor in soup.find_all("a", href=True):
            target = urljoin(str(page.url), str(anchor["href"]))
            parsed = urlsplit(target)
            if (
                _official_url(target)
                and parsed.path.lower() == "/vismo/osnova.asp"
                and parse_qs(parsed.query).get("id_osnovy") == ["2523"]
                and parse_qs(parsed.query).get("xpr") == ["1"]
            ):
                targets.append(target)
        if len(set(targets)) != 1:
            raise ValueError("City website returned an invalid confirmation link")
        page = _get_official(targets[0], session, {**HEADERS, "Referer": str(page.url)})
        soup = BeautifulSoup(page.text, "html.parser")
        if _INTERSTITIAL_TEXT in soup.get_text(" "):
            raise ValueError("City website still requires confirmation")

    links: dict[str, _CalendarLink] = {}
    for anchor in soup.find_all("a", href=True):
        label = " ".join(anchor.get_text(" ", strip=True).split())
        target = urljoin(str(page.url), str(anchor["href"]))
        path = urlsplit(target).path.lower()
        if not _official_url(target) or not re.search(
            r"svozový\s+kalendář", label, re.I
        ):
            continue
        if not (
            path.endswith(".xlsx")
            or (path.endswith("/file.ashx") and "xlsx" in label.lower())
        ):
            continue
        match = re.search(r"\b(20\d{2})\b", label)
        links[target] = _CalendarLink(target, int(match.group(1)) if match else None)
    if not links:
        raise ValueError("No XLSX waste collection calendar found on the city page")
    # The city may retain archived annual documents. Do not fetch a growing
    # archive on each refresh; keep undated links for validation by the parser.
    relevant = [
        link
        for link in links.values()
        if link.year is None or link.year >= dt.date.today().year
    ]
    if not relevant:
        raise ValueError("Published waste collection calendars have expired")
    return relevant


class _CalendarClient:
    _session: Any

    def __init__(self, url: str | None = None, file: str | None = None):
        self._url = url
        self._file = file
        self._official_url = OFFICIAL_PAGE_URL

    def retrieve(self, state: _CalendarState) -> list[_CalendarDocument]:
        session = self._session
        try:
            if self._url:
                return [_CalendarDocument(_download_xlsx(self._url, session))]
            if self._file:
                path = Path(self._file)
                if not path.exists():
                    raise FileNotFoundError(f"File '{path.resolve()}' not found")
                if path.stat().st_size > MAX_FILE_BYTES:
                    raise ValueError(
                        f"XLSX file is too large (> {MAX_FILE_BYTES} bytes): {path.resolve()}"
                    )
                return [_CalendarDocument(path.read_bytes())]
            try:
                links = _discover_xlsx_urls(self._official_url, session)
            except (requests.RequestsError, ValueError) as exc:
                if not state.links:
                    raise
                if not state.fallback_active:
                    _LOGGER.warning(
                        "Calendar discovery failed; using last verified URLs: %s", exc
                    )
                state.fallback_active = True
                links = [
                    link
                    for link in state.links
                    if link.year is None
                    or state.last_dates.get(link.year, dt.date.min) >= dt.date.today()
                ]
                if not links:
                    raise ValueError(
                        "Last verified waste collection calendars have expired"
                    ) from exc
            else:
                state.fallback_active = False
                today = dt.date.today()
                years = {link.year for link in links}
                urls = {link.url for link in links}
                links.extend(
                    link
                    for link in state.links
                    if link.year is not None
                    and link.year not in years
                    and link.url not in urls
                    and state.last_dates[link.year] >= today
                )
            documents = []
            for link in links:
                try:
                    content = _download_xlsx(link.url, session, official=True)
                    documents.append(_CalendarDocument(content, link))
                except (requests.RequestsError, ValueError) as exc:
                    _LOGGER.warning(
                        "Skipping unavailable calendar %s: %s", link.url, exc
                    )
            if not documents:
                raise ValueError("No waste collection calendar could be downloaded")
            return documents
        except requests.RequestsError as exc:
            raise ValueError(
                "Failed to download XLSX. Please check if the city webpage or XLSX link is still available."
            ) from exc

    def parse(self, content: bytes, source: BaseSource | None = None):
        # Raw numbers (dates=False): the day cells are text such as "2. PLAST".
        grid = XlsxParser(dates=False, max_bytes=MAX_FILE_BYTES).read(content, source)
        rows = _collect_rows(grid.rows)
        year = _extract_year(rows)
        month_rows = _collect_month_rows(rows)
        if not month_rows:
            raise ValueError(
                "No month rows found in XLSX. The file format may have changed."
            )
        entries: list[dict] = []
        last_month = None
        month_index = 0
        sorted_month_rows = sorted(month_rows)
        for row_idx in sorted(rows.keys()):
            while (
                month_index < len(sorted_month_rows)
                and sorted_month_rows[month_index][0] <= row_idx
            ):
                last_month = sorted_month_rows[month_index][1]
                month_index += 1
            if not last_month:
                continue
            row = rows[row_idx]
            text_e = row.get(4)
            text_f = row.get(5)
            if not text_e and (not text_f):
                continue
            day = None
            if text_e:
                m = re.match("^\\s*(\\d{1,2})\\.", text_e)
                if m:
                    day = int(m.group(1))
            if day is None:
                continue
            kinds = []
            if text_e:
                kinds.extend(re.findall("\\b(KO|PLAST|PAP[ÍI]R)\\b", text_e))
            if text_f:
                kinds.extend(re.findall("\\b(KO|PLAST|PAP[ÍI]R)\\b", text_f))
            if not kinds:
                continue
            collection_date = dt.date(year, last_month, day)
            for kind in kinds:
                if kind == "KO":
                    entries.append({"date": collection_date, "type": "Komunální odpad"})
                elif kind == "PLAST":
                    entries.append({"date": collection_date, "type": "Plast"})
                elif kind in ("PAPÍR", "PAPIR"):
                    entries.append({"date": collection_date, "type": "Papír"})
        return entries


class CalendarRetriever(RetrieverFunc):
    def __call__(self, source: BaseSource) -> Any:
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.retrieve(_state(source))


class CalendarParser(Parser[list[dict[str, Any]]]):
    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        if source is None:
            raise ValueError("Calendar parser requires a source")
        client = _CalendarClient(**source.params)
        client._session = source.session
        state = _state(source)
        entries = []
        links = []
        last_dates: dict[int, dt.date] = {}
        for document in response:
            link = document.link
            try:
                records = client.parse(document.content, source)
                if not records:
                    raise ValueError("XLSX contains no waste collection dates")
                year = records[0]["date"].year
                if link is not None and link.year not in (None, year):
                    raise ValueError("Calendar year does not match the advertised year")
            except (
                ResponseShapeError,
                ValueError,
                BadZipFile,
                XMLSyntaxError,
                KeyError,
                IndexError,
                AttributeError,
            ) as exc:
                if link is None:
                    raise
                _LOGGER.warning("Skipping invalid calendar %s: %s", link.url, exc)
                continue
            if link is not None:
                links.append(_CalendarLink(link.url, year))
            last_dates[year] = max(
                last_dates.get(year, dt.date.min), max(row["date"] for row in records)
            )
            entries.extend(records)
        if not entries:
            raise ValueError("No valid waste collection calendar found")
        today = dt.date.today()
        end = max(last_dates.values(), default=dt.date.min)
        if end < today and links:
            raise ValueError(f"Published waste collection calendar expired on {end}")
        if links:
            for year, last in state.last_dates.items():
                if last >= today and year not in last_dates:
                    _LOGGER.warning(
                        "Keeping previously verified collections for unavailable year %s",
                        year,
                    )
                    entries.extend(
                        row for row in state.records if row["date"].year == year
                    )
                    last_dates[year] = last
                    links.extend(link for link in state.links if link.year == year)
            end = max(last_dates.values())
        if (
            end <= today + dt.timedelta(days=_EXPIRY_WARNING_DAYS)
            and state.warned_end != end
        ):
            _LOGGER.warning(
                "Waste collection calendar ends on %s; check for a new calendar", end
            )
            state.warned_end = end
        if links:
            state.links = links
            state.last_dates = last_dates
            state.records = entries
        return entries
