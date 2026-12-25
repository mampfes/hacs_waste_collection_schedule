import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from waste_collection_schedule import config_params, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service.PdfMarkerCalendar import (
    Marker,
    MarkerCalendarParser,
)
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://www.ca-pso.fr"
_INDEX_URL = f"{_URL}/quotidien/dechets/calendrier/"

# The index links the coming year's calendars on a page of their own.
_YEAR_PAGE = re.compile(r"/calendrier-(20\d\d)/?$")
# "/CAL_2027-ARQUES.pdf"; "/VE-CAL_..." are the garden-waste-only variants, and
# the calendars up to 2026 are drawn differently.
_CALENDAR_PDF = re.compile(r"/CAL_20\d\d-[^/]*\.pdf$", re.IGNORECASE)

RECYCLING = "Recyclage"
GENERAL_WASTE = "Ordures ménagères"
GARDEN_WASTE = "Déchets verts"


def _links(response: Any) -> list[tuple[str, str]]:
    """Every link of a page as (text, absolute URL)."""
    return [
        (tag.get_text(" ", strip=True), urljoin(str(response.url), str(tag["href"])))
        for tag in BeautifulSoup(response.text, "html.parser").select("a[href]")
    ]


def _calendars(links: list[tuple[str, str]]) -> dict[str, str]:
    return {name: url for name, url in links if name and _CALENDAR_PDF.search(url)}


def _index(response: Any, **_: Any) -> tuple[str | None, dict[str, str]]:
    """The newest year's page, if linked, and the calendars on the index itself."""
    links = _links(response)
    years = {m[1]: url for _, url in links if (m := _YEAR_PAGE.search(url))}
    return (years[max(years)] if years else None), _calendars(links)


def _pdf_urls(source: BaseSource, context: Any) -> list[str]:
    """The commune's calendar of each year on offer."""
    (_, current), newest = context
    city = source.params["city"]
    wanted = lookups.normalize_loose(city)
    offered = [*current.items(), *(newest or {}).items()]
    urls = [url for name, url in offered if lookups.normalize_loose(name) == wanted]
    if not urls:
        raise SourceArgumentNotFoundWithSuggestions(
            "city", city, sorted({name for name, _ in offered})
        )
    return list(dict.fromkeys(urls))


@final
class Source(BaseSource):
    TITLE = "Communauté d'Agglomération du Pays de Saint-Omer"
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
        "Ecques": {"city": "Ecques"},
        "Moulle": {"city": "Moulle"},
        "Nort-Leulinghem": {"city": "Nort-Leulinghem"},
    }

    PARAMS = (config_params.municipality("city"),)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter the name of your commune as it appears in the list of "
            "calendars on https://www.ca-pso.fr/quotidien/dechets/calendrier/."
        ),
        "fr": (
            "Indiquez le nom de votre commune tel qu'il apparaît dans la liste des "
            "calendriers sur https://www.ca-pso.fr/quotidien/dechets/calendrier/."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(
                _INDEX_URL, pick=_index, raise_for_status=True, timeout=60
            ),
            retrievers.Lookup(
                lambda index, **_: index[0],
                pick=lambda response, *_, **__: _calendars(_links(response)),
                when=lambda index, **_: index[0] is not None,
                raise_for_status=True,
                timeout=60,
            ),
        ),
        targets=_pdf_urls,
        fetch=retrievers.Request(
            lambda url, *_, **__: url, raise_for_status=True, timeout=60
        ),
    )

    parse = parsers.EachResponse(
        MarkerCalendarParser(
            [
                Marker(label, color, width=(1.0, 300.0), height=(1.0, 300.0))
                for label, color in (
                    (RECYCLING, (1.0, 0.918, 0.122)),
                    # Another yellow in a few calendars (Moulle, Saint-Martin).
                    (RECYCLING, (0.0, 0.0, 1.0, 0.0)),
                    (GENERAL_WASTE, (0.58, 0.0, 0.87, 0.0)),
                    (GARDEN_WASTE, (0.14, 0.48, 0.89, 0.19)),
                )
            ],
            placement="cell",
            year_pattern=r"CALENDRIER\s+DE\s+COLLECTE\s+(20\d{2})",
            weekdays="LMMJVSD",
        )
    )

    transform = ICSTransformer(
        type_value_map={
            RECYCLING: wt.RECYCLABLES,
            GENERAL_WASTE: wt.GENERAL_WASTE,
            GARDEN_WASTE: wt.GARDEN_WASTE,
        }
    )
