"""Landkreis Helmstedt (landkreis-helmstedt.de), Gelbe Tonne from PreZero.

The county's calendar page lists one ICS feed per municipality and year; each
feed covers every collection area at once, tagged by a trailing area number
("Restabfall 1", "Altpapier 5"), which ``RoundAreaSelector`` reads per waste
stream. The feed names changed for 2027 ("Helmstedt + OT 2027.ics" instead of
"Helmstedt und Ortsteile"), so names are compared in a normalized form that
accepts both spellings and existing configurations keep working.

Since 2027 the Gelbe Tonne replaces the Gelber Sack and is emptied by PreZero,
whose dates are not in the county feeds. PreZero publishes one PDF calendar per
municipality (six months side by side per page, a collection marked with a
yellow circle and the area number), read with ``PdfMonthColumns`` and only
fetched when the optional ``gelbe_tonne`` area is set.

The former ``gelber_sack`` argument is gone: the county no longer publishes
Gelber Sack dates, and PreZero numbers its areas differently, so an old value
cannot be carried over. A configuration that still stores it keeps loading
(``BaseSource`` ignores arguments it does not declare); the household sets its
``gelbe_tonne`` area once instead.
"""

import re
from typing import ClassVar, final
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.preprocessors import PdfMonthColumns, RoundAreaSelector
from waste_collection_schedule.transformers import ICSTransformer

API_URL = "https://www.landkreis-helmstedt.de/portal/seiten/abfuhrkalender-900000002-34150.html"
PREZERO_URL = "https://prezero.com/de/landkreis-helmstedt"
HEADERS = {"user-agent": "Mozilla"}

COLLECTION_TYPE_RESTABFALL = "Restabfall"
COLLECTION_TYPE_ALTPAPIER = "Altpapier"
COLLECTION_TYPE_GELBE_TONNE = "Gelbe Tonne"
COLLECTION_TYPE_BIOABFALL = "Bioabfall"

# Maps each waste-stream PARAMS field to its collection-type label.
_FIELD_TO_TYPE = {
    "restabfall": COLLECTION_TYPE_RESTABFALL,
    "altpapier": COLLECTION_TYPE_ALTPAPIER,
    "bioabfall": COLLECTION_TYPE_BIOABFALL,
    "gelbe_tonne": COLLECTION_TYPE_GELBE_TONNE,
}

# "Type 12". The (\w*) after the round tolerates typos seen in the published
# feeds ("Altpapiert 3").
_ENTRY_PATTERN = (
    r"^(?P<round>Restabfall|Bioabfall|Altpapier|Gelbe Tonne)\w*\s+(?P<area>\d+)$"
)

# Normalized county calendar name -> a keyword of the matching PreZero link.
_PREZERO_KEYWORDS = {
    "grasleben": "grasleben",
    "helmstedt": "helmstedt",
    "königslutter stadtgebiet": "ohne ortsteile",
    "lehre": "lehre",
    "nord-elm": "nord-elm",
    "schöningen": "schöningen",
}

# A PreZero collection: yellow circle emoji, then the area number.
_PREZERO_MARKER = re.compile("\U0001f7e1" + r"\s*(\d+)")


def _normalize(name: str) -> str:
    """Compare old and new calendar names alike.

    "Helmstedt und Ortsteile 2025" and "Helmstedt + OT 2027.ics" both become
    "helmstedt und ortsteile".
    """
    name = re.sub(r"\.ics$", "", name.strip(), flags=re.IGNORECASE)
    name = re.sub(r"[\s_-]*\d{4}$", "", name)
    name = re.sub(r"\s*[+&]\s*", " und ", name)
    name = re.sub(r"\bOT\b", "Ortsteile", name)
    return re.sub(r"\s+", " ", name).strip().casefold()


def _display(name: str) -> str:
    name = re.sub(r"\.ics$", "", name.strip(), flags=re.IGNORECASE)
    return re.sub(r"[\s_-]*\d{4}$", "", name).strip()


def _county_calendars(response, *, municipal, **_) -> list[str]:
    """Every listed ICS feed (one per year) of the configured municipality."""
    soup = BeautifulSoup(response.text, "html.parser")
    wanted = _normalize(str(municipal))
    urls: list[str] = []
    names: list[str] = []
    for link in soup.select('.abfrage2 .manager_titel [title="herunterladen/öffnen"]'):
        href = link.get("href")
        if not isinstance(href, str):
            continue
        name = link.get_text(strip=True)
        if _display(name) not in names:
            names.append(_display(name))
        normalized = _normalize(name)
        if wanted and (normalized == wanted or normalized.startswith(wanted)):
            if href not in urls:
                urls.append(href)
    if not urls:
        raise SourceArgumentNotFoundWithSuggestions("municipal", municipal, names)
    return urls


def _prezero_calendars(response, _county_urls, *, municipal, **_) -> list[str]:
    """The PreZero Gelbe Tonne PDF(s) of the configured municipality."""
    wanted = _normalize(str(municipal))
    keyword = next(
        (kw for key, kw in _PREZERO_KEYWORDS.items() if wanted.startswith(key)),
        None,
    )
    if keyword is None:
        raise SourceArgumentNotFound(
            "municipal",
            municipal,
            "no Gelbe Tonne calendar from PreZero is known for this municipality",
        )
    soup = BeautifulSoup(response.text, "html.parser")
    urls = [
        urljoin(PREZERO_URL, str(link["href"]))
        for link in soup.select('a[href*="/asset/download/"]')
        if keyword in link.get_text(" ", strip=True).casefold()
    ]
    if not urls:
        raise SourceArgumentNotFound(
            "municipal", municipal, f"no Gelbe Tonne calendar found on {PREZERO_URL}"
        )
    return list(dict.fromkeys(urls))


def _wants_gelbe_tonne(*_keys, gelbe_tonne=None, **_) -> bool:
    return gelbe_tonne not in (None, "")


def _prezero_cell(cell: str, _source) -> list[str]:
    return [
        f"{COLLECTION_TYPE_GELBE_TONNE} {area}"
        for area in _PREZERO_MARKER.findall(cell)
    ]


@final
class Source(BaseSource):
    TITLE = "Landkreis Helmstedt"
    DESCRIPTION = (
        "Source for Landkreis Helmstedt, including Gelbe Tonne dates from PreZero."
    )
    URL = "https://www.landkreis-helmstedt.de"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@shaguarger"]
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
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

    HOWTO: ClassVar[dict] = {
        "en": (
            f"Visit {API_URL} and get the name of the ICS calendar for your "
            "municipality (without year and file extension), then open the "
            "related PDF calendar and find the collection areas. For the Gelbe "
            f"Tonne, open your municipality's calendar on {PREZERO_URL} and look "
            "up your area (Gebiet) in the street list on its last page. Its "
            "area numbers differ from the former Gelber Sack areas."
        ),
        "de": (
            f"Öffne {API_URL} und finde den Namen des ICS-Kalenders deiner "
            "Gemeinde heraus (ohne Jahr und Dateiendung). Öffne danach den "
            "PDF-Kalender und suche die passenden Abfuhrgebiete. Für die Gelbe "
            f"Tonne öffne den Kalender deiner Gemeinde auf {PREZERO_URL} und "
            "suche dein Gebiet in der Straßenliste auf der letzten Seite. Die "
            "Gebietsnummern weichen von den früheren Gelber-Sack-Gebieten ab."
        ),
    }

    PARAMS = (
        text_field("municipal", label="Municipal"),
        text_field("restabfall", label="Domestic (area number)"),
        text_field("altpapier", label="Paper (area number)"),
        text_field("bioabfall", label="Organic (area number)"),
        text_field(
            "gelbe_tonne", label="Gelbe Tonne, PreZero (area number)", optional=True
        ),
    )
    RAISE_ON_EMPTY = True

    # "?vs=1" skips the council's splash/consent interstitial, which the
    # lookup page otherwise serves instead of the real listing.
    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(
                f"{API_URL}?vs=1", pick=_county_calendars, headers=HEADERS
            ),
            retrievers.Lookup(
                PREZERO_URL,
                pick=_prezero_calendars,
                when=_wants_gelbe_tonne,
                headers=HEADERS,
            ),
        ),
        targets=lambda source, urls: [*urls[0], *(urls[1] or ())],
    )
    parse = parsers.RoutedResponses(
        route=lambda response: "pdf" if parsers.is_pdf(response) else "ics",
        parsers={
            "ics": parsers.IcsParser(),
            "pdf": parsers.EachResponse(
                parsers.PdfTableParser(min_words=50),
                then=PdfMonthColumns(
                    read_cell=_prezero_cell,
                    day_pattern=r"\b(?:mo|di|mi|do|fr|sa|so)\s+(\d{1,2})\b",
                    year_pattern=r"Gelbe Tonne (\d{4})",
                ),
            ),
        },
    )
    # Every stream the user set up must appear; the optional Gelbe Tonne is
    # only checked when its area is set.
    preprocess = RoundAreaSelector(
        rounds=_FIELD_TO_TYPE,
        pattern=_ENTRY_PATTERN,
        require=("altpapier", "bioabfall", "restabfall", "gelbe_tonne"),
        hint="check the PDF calendar for valid collection areas",
    )
    transform = ICSTransformer()
