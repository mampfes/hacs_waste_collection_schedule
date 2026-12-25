from typing import Any, ClassVar, final
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from waste_collection_schedule import config_params, lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service.PdfMarkerCalendar import (
    Marker,
    MarkerCalendarParser,
)
from waste_collection_schedule.transformers import ICSTransformer

_TITLE = "Communauté d'Agglomération du Pays de Saint-Omer"
_URL = "https://www.ca-pso.fr"
_CALENDAR_URLS = (
    f"{_URL}/quotidien/dechets/calendrier-2027/",
    f"{_URL}/quotidien/dechets/calendrier/",
)

RECYCLING = "Recyclage"
GENERAL_WASTE = "Ordures ménagères"
GARDEN_WASTE = "Déchets verts"


def _calendar_link(response: Any, *_keys: Any, city: str = "", **_params: Any):
    """Find one commune's /CAL_ PDF, never the VE-CAL variant."""
    soup = BeautifulSoup(response.text, "html.parser")
    links: dict[str, str] = {}

    for tag in soup.select("a[href]"):
        href = tag.get("href")
        if not isinstance(href, str):
            continue

        path = href.lower().split("?", 1)[0].split("#", 1)[0]
        filename = path.rsplit("/", 1)[-1]
        if "/cal_" not in path or "ve-cal_" in filename:
            continue
        if not filename.endswith(".pdf"):
            continue

        name = tag.get_text(" ", strip=True)
        if name:
            links[name] = urljoin(str(response.url), href)

    wanted = lookups.normalize_loose(city)
    names = tuple(links)
    for name, href in links.items():
        if lookups.normalize_loose(name) == wanted:
            return href, names
    return None, names


def _pdf_url(
    pdf_2027: tuple[str | None, tuple[str, ...]] | None,
    pdf_2026: tuple[str | None, tuple[str, ...]] | None,
    city: str,
) -> str:
    for result in (pdf_2027, pdf_2026):
        if result and result[0]:
            return result[0]

    names: list[str] = []
    for result in (pdf_2027, pdf_2026):
        if result:
            names.extend(result[1])
    raise SourceArgumentNotFoundWithSuggestions(
        "city", city, tuple(dict.fromkeys(names))
    )


@final
class Source(BaseSource):
    TITLE = _TITLE
    DESCRIPTION = "Source for CAPSO waste collection calendars, France."
    URL = _URL
    COUNTRY = "fr"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.RECYCLABLES,
        wt.GENERAL_WASTE,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Arques": {"city": "Arques"},
        "Houlle": {"city": "Houlle"},
        "Campagne-lez-Wardrecques": {"city": "Campagne-lez-Wardrecques"},
        "Mentque-Nortbécourt": {"city": "Mentque-Nortbécourt"},
    }

    PARAMS = (config_params.municipality("city"),)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter the commune name exactly as it appears in the calendars at "
            "https://www.ca-pso.fr/quotidien/dechets/calendrier/ or "
            "https://www.ca-pso.fr/quotidien/dechets/calendrier-2027/."
        ),
        "fr": (
            "Indiquez le nom de votre commune tel qu'il apparaît dans les "
            "calendriers sur https://www.ca-pso.fr/quotidien/dechets/calendrier/ "
            "ou https://www.ca-pso.fr/quotidien/dechets/calendrier-2027/."
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(_CALENDAR_URLS[0], pick=_calendar_link, timeout=60),
            retrievers.Lookup(_CALENDAR_URLS[1], pick=_calendar_link, timeout=60),
        ),
        url=lambda pdf_2027, pdf_2026, city, **_: _pdf_url(pdf_2027, pdf_2026, city),
        timeout=60,
    )

    parse = MarkerCalendarParser(
        [
            Marker(
                RECYCLING,
                (1.0, 0.918, 0.122),
                width=(1.0, 300.0),
                height=(1.0, 300.0),
            ),
            Marker(
                GENERAL_WASTE,
                (0.58, 0.0, 0.87, 0.0),
                width=(1.0, 300.0),
                height=(1.0, 300.0),
            ),
            Marker(
                GARDEN_WASTE,
                (0.14, 0.48, 0.89, 0.19),
                width=(1.0, 300.0),
                height=(1.0, 300.0),
            ),
        ],
        placement="cell",
        year_pattern=r"CALENDRIER\s+DE\s+COLLECTE\s+(20\d{2})",
        weekdays="LMMJVSD",
    )

    transform = ICSTransformer(
        type_value_map={
            RECYCLING: wt.RECYCLABLES,
            GENERAL_WASTE: wt.GENERAL_WASTE,
            GARDEN_WASTE: wt.GARDEN_WASTE,
        }
    )
