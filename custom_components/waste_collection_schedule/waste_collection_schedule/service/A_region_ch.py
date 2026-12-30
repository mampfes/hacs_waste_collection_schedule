import datetime
import logging
import re
from typing import TYPE_CHECKING, Any, NamedTuple

from bs4 import BeautifulSoup

from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc
from waste_collection_schedule.waste_types import (
    GARDEN_WASTE,
    GENERAL_WASTE,
    HAZARDOUS,
    ORGANIC,
    OTHER,
    PAPER,
    PLASTIC,
    RECYCLABLES,
    TEXTILES,
)

# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
# a-region.ch / citymobile.ch is a Swiss municipal waste-widget platform that
# powers several unrelated providers (A-Region, Köniz, ZAB Bazenheid,
# Winterthur, GAF Fricktal) from the same "apid"/"apparentid" HTML structure:
#
#   region page -> one link per waste-type/tour -> (optionally) one link per
#   district within that tour -> a single "webcal://...ical.php" calendar.
#
# Resolving a region is provider-specific (a static municipality -> href table
# for A-Region/Köniz/ZAB, a street-name search for Winterthur), but the walk
# from a resolved region down to each tour's ICS calendar is identical across
# all four, so it lives once in ARegionRetriever. The label on each returned
# Collection comes from the ICS feed's own SUMMARY, not from the tour/waste
# type name used only for site navigation, so ARegionRetriever returns the raw
# ICS text of every calendar it finds and ARegionIcsParser (no I/O) decodes
# them into (date, label) rows for ICSTransformer.
# --------------------------------------------------------------------------- #

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

SERVICES = {
    "winterthur": "https://m.winterthur.ch",
    "a_region": "https://www.a-region.ch",
    "koeniz": "https://koeniz.citymobile.ch",
    "zab": "https://zab.citymobile.ch",
    "gaf": "https://m.abfall-gaf.ch",
}

# The raw ICS SUMMARY labels the shared multilingual vocabulary
# (waste_types.resolve) does not already recognise verbatim (Swiss German
# spellings, or a canonical bucket the catalogue has no dedicated type for).
_LOGGER = logging.getLogger(__name__)

# Anything not listed here and not resolved falls back to
# waste_types.preserved(), so an unrecognised label is still shown (never
# silently dropped to OTHER). Consistent with the mapping already used for the
# same Swiss German labels in muttenz_ch.py.
TYPE_VALUE_MAP = {
    "Kehricht": GENERAL_WASTE,
    "Grünabfuhr": GARDEN_WASTE,
    "Grüngut": GARDEN_WASTE,
    "Papier/Karton": PAPER,
    "Metall": RECYCLABLES,
    "Altmetall": RECYCLABLES,
    "Schredderdienst": GARDEN_WASTE,
    "Häckseldienst": GARDEN_WASTE,
    "Christbaum": GARDEN_WASTE,
    "Christbäume": GARDEN_WASTE,
    "Sperrgut": RECYCLABLES,
    # Tour titles (ZAB, Köniz): a multi-district tour's events are labelled by
    # their tour, see _tour_label().
    "Kehrichtsammlung": GENERAL_WASTE,
    "Papier und Karton": PAPER,
    "Bioabfuhr": ORGANIC,
    # The KUH-Bag: mixed household plastics.
    "Kunststoffsammlung": PLASTIC,
    # A swap day for reusable items at the collection point, not a pickup.
    "Bring- und Holtag": OTHER,
    # A-Region and Winterthur tour titles.
    "Hauskehricht, Sperrgut": GENERAL_WASTE,
    "Hauskehricht / Sperrgut": GENERAL_WASTE,
    "Kehricht und Sperrgut": GENERAL_WASTE,
    "Papier, Karton": PAPER,
    "Altpapier und Karton": PAPER,
    "Grünabfälle": GARDEN_WASTE,
    "Grüntour": GARDEN_WASTE,
    "Eisen-und Metallware": RECYCLABLES,
    "Grobmetall": RECYCLABLES,
    # A-Region (Andwil, Speicher) and ZAB (Wängi) collection points.
    "Medikamente, Chemikalien, Gifte": HAZARDOUS,
    "Sonderabfälle, Giftsammlung": HAZARDOUS,
    # "Texilien" is the feed's own spelling.
    "Texilien, Schuhe": TEXTILES,
    "Textilien, Schuhe": TEXTILES,
    "Textilien": TEXTILES,
    # EPS is taken back separately for recycling; no source in the repo
    # classifies it, so it joins the other separately recycled materials.
    "Styropor": RECYCLABLES,
    # Green-waste drop-off ("Kompostplatz Schönenberg").
    "Kompostplatz": GARDEN_WASTE,
}


class ARegionRetriever(RetrieverFunc):
    """Resolve a region, then walk its tour/district links down to raw ICS text.

    Region resolution is one of two shapes, selected by which arguments are
    set:

    * ``municipalities``: a static municipality-name -> href table (A-Region,
      Köniz, ZAB). ``municipality`` names the ``source.params`` field holding
      the chosen municipality.
    * ``search_url``: a live street-name search endpoint (Winterthur, which has
      no municipality table). ``street`` names the ``source.params`` field
      holding the street name.

    Once the region page is resolved, every tour link on it is followed; a
    tour whose page lists several districts is followed further using the
    ``district`` field in ``source.params`` (required only when more than one
    district is found and there is no single-district shortcut). Returns the
    raw ICS text of every calendar found (one per tour).

    A municipality whose tours are split by collection sector rather than by
    district pages (GAF Fricktal: "Kehrichtsammlung Sektor A" / "Sektor B" /
    "Sektor C" are separate tours of Rheinfelden) is declared with
    ``sectors``: municipality -> {sector name: regex matching the tour titles
    of that sector}. The household picks its sector with the ``district``
    field; a tour that names another sector, and not the chosen one, is left
    out, while a tour naming no sector (or all of them) is kept.
    """

    def __init__(
        self,
        service: str,
        municipalities: "dict[str, str] | None" = None,
        municipality: str = "municipality",
        search_url: "str | None" = None,
        street: str = "street",
        district: str = "district",
        sectors: "dict[str, dict[str, str]] | None" = None,
    ):
        self.service = service
        self.municipalities = municipalities
        self.municipality_field = municipality
        self.search_url = search_url
        self.street_field = street
        self.district_field = district
        self.sectors = sectors or {}

    def __call__(self, source: "BaseSource") -> "list[TourCalendar]":
        base_url = SERVICES[self.service]
        session = source.session
        params = source.params

        if self.search_url is not None:
            region_url = self._region_url_by_street(session, params[self.street_field])
        else:
            municipalities = self.municipalities or {}
            municipality_value = params[self.municipality_field]
            if municipality_value not in municipalities:
                raise SourceArgumentNotFoundWithSuggestions(
                    self.municipality_field,
                    municipality_value,
                    municipalities.keys(),
                )
            region_url = municipalities[municipality_value]

        requested = _requested_districts(params.get(self.district_field))
        waste_type_links = self._get_waste_types(session, base_url, region_url)
        if self.search_url is None:
            waste_type_links, requested = self._select_sector(
                waste_type_links, params[self.municipality_field], requested
            )

        # Walk every tour first and only then download calendars, so a wrong or
        # missing district is reported with the districts of *all* tours (a
        # household picks one per tour, e.g. Wil: "Kehrichtsammlung Wil Nord;
        # Papier und Karton Wil Nord-West") before any ICS is fetched.
        all_districts: list[str] = []
        matched: set[str] = set()
        needs_district = False
        calendar_pages: list[tuple[str, str]] = []
        tour_pages: list[tuple[str, Any]] = []
        for tour, link in waste_type_links.items():
            soup = self._get_page(session, base_url, link)
            districts = _districts(soup)
            if not districts:
                tour_pages.append((tour, soup))
                continue
            if len(districts) == 1:
                # only one district found -> use it
                calendar_pages.append((tour, next(iter(districts.values()))))
                continue
            all_districts += [d for d in districts if d not in all_districts]
            if requested is None:
                needs_district = True
                continue
            # A tour none of whose districts was requested is left out: the
            # household chose districts for the tours it uses. Say so, since a
            # typo'd district would otherwise drop a tour unnoticed.
            hits = [name for name in requested if name in districts]
            if not hits:
                _LOGGER.warning(
                    "Tour %r skipped: none of its districts was requested "
                    "(available: %s)",
                    tour,
                    "; ".join(districts),
                )
            for name in hits:
                matched.add(name)
                calendar_pages.append((tour, districts[name]))

        if needs_district:
            raise SourceArgumentRequiredWithSuggestions(
                self.district_field,
                "Multiple districts found; specify which one to use.",
                all_districts,
            )
        unmatched = [name for name in requested or () if name not in matched]
        if unmatched and all_districts:
            raise SourceArgumentNotFoundWithSuggestions(
                self.district_field,
                "; ".join(unmatched),
                all_districts,
            )

        calendars: list[TourCalendar] = []
        for tour, soup in tour_pages:
            calendars += [
                TourCalendar(tour, text, cancelled)
                for text, cancelled in self._calendar_texts(
                    session, base_url, soup, requested
                )
            ]
        for tour, link in calendar_pages:
            calendars += [
                TourCalendar(tour, text, cancelled)
                for text, cancelled in self._get_ics_texts(
                    session, base_url, link, requested
                )
            ]
        return calendars

    def _select_sector(
        self,
        tours: "dict[str, str]",
        municipality: str,
        requested: "list[str] | None",
    ) -> "tuple[dict[str, str], list[str] | None]":
        """Drop the tours of the sectors the household did not choose.

        Only a municipality declared in ``sectors`` is affected. The sector is
        required there, since the tours of all sectors would otherwise be mixed.
        The sector names are used up here: only the other requested names go on
        to the per-tour district matching, so a sector tour that gains district
        pages later does not treat "Sektor A" as an unknown district.
        """
        sectors = self.sectors.get(municipality)
        if not sectors:
            return tours, requested
        if requested is None:
            raise SourceArgumentRequiredWithSuggestions(
                self.district_field,
                "Multiple sectors found; specify which one to use.",
                list(sectors),
            )
        picked = [name for name in requested if name in sectors]
        if not picked:
            raise SourceArgumentNotFoundWithSuggestions(
                self.district_field, "; ".join(requested), list(sectors)
            )
        chosen = [re.compile(sectors[name]) for name in picked]
        others = [re.compile(p) for name, p in sectors.items() if name not in picked]
        kept = {
            tour: link
            for tour, link in tours.items()
            if any(p.search(tour) for p in chosen)
            or not any(p.search(tour) for p in others)
        }
        rest = [name for name in requested if name not in sectors]
        return kept, rest or None

    def _region_url_by_street(self, session: Any, street: str) -> str:
        r = session.get(self.search_url, params={"q": street})
        r.raise_for_status()

        soup = BeautifulSoup(r.text, features="html.parser")
        anchors = soup.select("a")
        if not anchors:
            raise SourceArgumentException(self.street_field, "No streets found")

        streets = []
        for a in anchors:
            href = a.get("href")
            if not isinstance(href, str):
                continue
            text = a.get_text(strip=True)
            streets.append(text)
            if text.lower().replace(" ", "") == street.lower().replace(" ", ""):
                return href

        raise SourceArgumentNotFoundWithSuggestions(self.street_field, street, streets)

    def _get_waste_types(
        self, session: Any, base_url: str, link: str
    ) -> "dict[str, str]":
        if not link.startswith("http"):
            link = f"{base_url}{link}"
        r = session.get(link)
        r.raise_for_status()

        waste_types: dict[str, str] = {}
        soup = BeautifulSoup(r.text, features="html.parser")
        for download in soup.find_all("a", href=True):
            href = download.get("href")
            if href and "download.php" in href:
                # Skip PDF/attachment downloads (e.g. "Abfall-Info" leaflets)
                # outright: they are not calendar pages, can be several MB in
                # size, and the title-text PDF check below doesn't catch every
                # leaflet (some don't say "PDF" in their visible title).
                # Repeatedly fetching a several-MB PDF on every poll can also
                # trip the provider's own anti-bot rate limiting (#7310).
                continue
            if (
                download.find("div", class_="badgeIcon")
                or download.find("img", class_="rowImg")
                or download.find("img", class_="svgIconImg")
            ):
                titles = download.find_all("div", class_="title")
                title_strings = [title.string for title in titles]
                # Skip PDF download tiles: they are not ICS-backed waste types,
                # and following one feeds a PDF's bytes into the HTML parser
                # (crashing on some municipalities, e.g. Wolfhalden). The legacy
                # check `if "PDF" in titles` compared the string against a list
                # of Tag objects, so it never matched.
                if any(s and "PDF" in s for s in title_strings):
                    continue
                if not title_strings:
                    title_strings = [download.get_text(strip=True)]
                for title in title_strings:
                    if title:
                        waste_types[title] = href
        return waste_types

    def _get_page(self, session: Any, base_url: str, link: str) -> Any:
        if not link.startswith("http"):
            link = f"{base_url}{link}"
        r = session.get(link)
        r.raise_for_status()
        return BeautifulSoup(r.text, features="html.parser")

    def _get_ics_texts(
        self,
        session: Any,
        base_url: str,
        link: str,
        requested: "list[str] | None",
    ) -> "list[tuple[str, frozenset[datetime.date]]]":
        """The calendar of one tour or district page.

        A district page may list districts itself; one is followed directly,
        several by the requested names (ignored when none of them is there).
        """
        soup = self._get_page(session, base_url, link)
        return self._calendar_texts(session, base_url, soup, requested)

    def _calendar_texts(
        self,
        session: Any,
        base_url: str,
        soup: Any,
        requested: "list[str] | None",
    ) -> "list[tuple[str, frozenset[datetime.date]]]":
        districts = _districts(soup)
        if len(districts) == 1:
            return self._get_ics_texts(
                session, base_url, next(iter(districts.values())), requested
            )
        if districts:
            texts: list[tuple[str, frozenset[datetime.date]]] = []
            for name in requested or ():
                if name in districts:
                    texts += self._get_ics_texts(
                        session, base_url, districts[name], requested
                    )
            return texts

        for download in soup.find_all("a", href=True):
            # href ::= "webcal://.../appl/ics.php?apid=12731252&from=..."
            href = download.get("href")
            if href.startswith("webcal") and "ical.php" in href:
                ics_url = re.sub("^webcal", "https", href)
                ics_response = session.get(ics_url)
                ics_response.raise_for_status()
                return [(ics_response.text, _cancelled_dates(soup))]

        return []


def _districts(soup: Any) -> "dict[str, str]":
    """District name -> link of the districts a tour page lists, if any."""
    districts: dict[str, str] = {}
    for download in soup.find_all("a", href=True):
        href = download.get("href")
        if "apparentid" in href:
            title = download.find("div", class_="title")
            if title is not None and title.string:
                district_name_split = title.string.split(": ")
                districts[
                    district_name_split[1 if len(district_name_split) > 1 else 0]
                ] = href
    return districts


def _requested_districts(value: Any) -> "list[str] | None":
    """The configured district(s): one name, "A; B", or a YAML list.

    Semicolons separate names because district names contain commas
    ("Papier und Karton Bronschhofen, Maugwil").
    """
    if value is None:
        return None
    items = value if isinstance(value, (list, tuple)) else str(value).split(";")
    names = [str(item).strip() for item in items]
    return [name for name in names if name] or None


_GERMAN_MONTHS = {
    "jan": 1,
    "januar": 1,
    "feb": 2,
    "februar": 2,  # codespell:ignore februar
    "mär": 3,
    "maer": 3,
    "mar": 3,
    "märz": 3,
    "apr": 4,
    "april": 4,
    "mai": 5,
    "may": 5,
    "jun": 6,
    "juni": 6,
    "jul": 7,
    "juli": 7,  # codespell:ignore juli
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "okt": 10,
    "oct": 10,
    "oktober": 10,
    "nov": 11,
    "november": 11,
    "dez": 12,
    "dec": 12,
    "dezember": 12,
}

_ROW_DATE_RE = re.compile(r"\b(\d{1,2})\.\s*([A-Za-zÄÖÜäöü]+)\.?\s+(\d{4})\b")
# Also tolerates a duplicated month token from provider typos (e.g. "25.12.12.2026").
_DMY_DATE_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(?:(\d{1,2})\.)?(\d{4})\b")
_FINDET_AM_RE = re.compile(r"\bfindet\s+am\b", re.IGNORECASE)
_CANCELLED_NOTE_RE = re.compile(r"\b(?:entfällt|fällt\s+aus)\b", re.IGNORECASE)


def _parse_row_date(text: str) -> "datetime.date | None":
    m = _ROW_DATE_RE.search(text)
    if m:
        month = _GERMAN_MONTHS.get(m.group(2).casefold())
        if month is not None:
            try:
                return datetime.date(int(m.group(3)), month, int(m.group(1)))
            except ValueError:
                return None
    dates = _extract_dmy_dates(text)
    return dates[0] if dates else None


def _extract_dmy_dates(text: str) -> "list[datetime.date]":
    dates: list[datetime.date] = []
    for day_s, month_s, dup_month_s, year_s in _DMY_DATE_RE.findall(text):
        if dup_month_s and dup_month_s != month_s:
            continue
        try:
            dates.append(datetime.date(int(year_s), int(month_s), int(day_s)))
        except ValueError:
            continue
    return dates


def _is_cancelled_row(row_date: datetime.date, note: str) -> bool:
    """True when a citymobile exception note marks ``row_date`` as cancelled.

    Citymobile keeps cancelled holiday dates in its ``ical.php`` feed and only
    flags them on the HTML tour page in ``.exceptionNoteText``:

    * Replacement ("Ersatzsammlung für Ostermontag, 29.03.2027 findet am
      Samstag, 27.03.2027 statt."): both the original and replacement rows carry
      the note; only the original date before "findet am" is cancelled.
    * Outright cancellation ("die Sammlung vom 01.11.2027 entfällt." /
      "Die Grüngutsammlung für den Weihnachtstag entfällt."): cancelled when no
      other date is named or ``row_date`` matches the named date.
    """
    split = _FINDET_AM_RE.search(note)
    if split:
        replacement_dates = _extract_dmy_dates(note[split.end() :])
        if row_date in replacement_dates:
            return False
        original_dates = _extract_dmy_dates(note[: split.start()])
        return row_date in original_dates
    if _CANCELLED_NOTE_RE.search(note):
        note_dates = _extract_dmy_dates(note)
        return not note_dates or row_date in note_dates
    return False


def _cancelled_dates(soup: Any) -> "frozenset[datetime.date]":
    """Dates that the tour page's exception notes mark as cancelled/replaced."""
    cancelled: set[datetime.date] = set()
    for row in soup.select(".elementEventDates .theRow"):
        note_el = row.select_one(".exceptionNoteText")
        if note_el is None:
            continue
        date_el = row.select_one(".theDate")
        if date_el is None:
            continue
        row_date = _parse_row_date(date_el.get_text(" ", strip=True))
        if row_date is None:
            continue
        note = note_el.get_text(" ", strip=True)
        if _is_cancelled_row(row_date, note):
            cancelled.add(row_date)
    return frozenset(cancelled)


class TourCalendar(NamedTuple):
    """The raw ICS text of one calendar and the title of the tour it belongs to."""

    tour: str
    ics: str
    cancelled_dates: "frozenset[datetime.date]" = frozenset()


def _tour_label(label: str, tour: str) -> str:
    """Classify an event by its tour when its SUMMARY is the tour plus an area.

    Applied before the type map, so the tour title is what gets mapped.

    Tours with several districts title each calendar's events after the
    district: "Kehrichtsammlung Wil Nord", "Papier und Karton Bronschhofen,
    Maugwil" in the tour "Kehrichtsammlung" / "Papier und Karton". The tour
    title is the waste type; the rest only names the area.
    """
    tour = " ".join(tour.split())
    if not tour or label == tour:
        return label
    if label.startswith(tour):
        return tour
    # A-Region names the district after a colon, shortening the tour:
    # "Hauskehricht: Unteres Stadtgebiet" in the tour "Hauskehricht, Sperrgut".
    head, colon, _ = label.partition(": ")
    if colon and head.strip() and tour.startswith(head.strip()):
        return tour
    return label


def _known_label(label: str) -> str:
    """Map "<known tour name> <place>" to the known name, if not known itself.

    Single-district tours title their events after the tour and its place
    ("Metall Wil Nord", "Schredderdienst Liebefeld"). The longest
    TYPE_VALUE_MAP name followed by a word boundary wins; plain substrings
    never match.
    """
    folded = label.casefold()
    if folded in _KNOWN:
        return label
    best = ""
    for key in _KNOWN:
        if len(key) > len(best) and re.match(
            re.escape(key) + r"(?=[\s(,:/-]|$)", folded
        ):
            best = key
    return _KNOWN[best] if best else label


_KNOWN = {key.casefold(): key for key in TYPE_VALUE_MAP}


class ARegionIcsParser(Parser["list[tuple[Any, str]]"]):
    """Decode every raw ICS calendar returned by ARegionRetriever.

    Does no I/O: it only runs the (pure text) ICS conversion over each raw
    calendar and concatenates the resulting (date, label) rows, so it can be
    exercised standalone against cached ICS fixtures.
    """

    def __init__(self, regex: "str | None" = None, min_events: "int | None" = None):
        self.regex = regex
        self.min_events = min_events

    def __call__(
        self, raw: "list[TourCalendar | str]", source: "BaseSource | None" = None
    ) -> "list[tuple[Any, str]]":
        from waste_collection_schedule import response_shape
        from waste_collection_schedule.service.ICS import ICS

        ics = ICS(regex=self.regex)
        rows: list[tuple[Any, str]] = []
        for calendar in raw:
            if isinstance(calendar, TourCalendar):
                cancelled = calendar.cancelled_dates
                rows += [
                    (date, _known_label(_tour_label(label, calendar.tour)))
                    for date, label in ics.convert(calendar.ics)
                    if date not in cancelled
                ]
            else:
                rows += [(d, _known_label(lbl)) for d, lbl in ics.convert(calendar)]

        if self.min_events is not None:
            response_shape.expect(
                len(rows) >= self.min_events,
                source_name=response_shape.source_name(source),
                detail=f"expected at least {self.min_events} ICS events across "
                f"{len(raw)} calendar(s), got {len(rows)}",
                raw="\n---\n".join(
                    c.ics if isinstance(c, TourCalendar) else c for c in raw
                )[:2000],
            )
        return rows
