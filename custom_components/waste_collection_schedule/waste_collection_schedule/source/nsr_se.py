"""NSR - Nordvästra Skånes Renhållnings AB (nsr.se).

Demonstrates: an address-search lookup (optionally filtered by a trailing
", City") whose reply is kept beside the ICS download it points to
(``FanOutRetriever(include_prepared=True)``). Near year end the ICS feed only
holds next year, while the search reply still lists the remaining pickups of
this year, so both are read and de-duplicated.
"""

from typing import ClassVar, final
from urllib.parse import urlencode

from waste_collection_schedule import parsers, preprocessors, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.transformers import ICSTransformer

_API_URL = "https://nsr.se/api/wastecalendar"


def _split(full_address: str) -> tuple[str, str]:
    """Split "Street 1, City" into street and optional city filter."""
    if "," in full_address:
        street, city_filter = (p.strip() for p in full_address.split(",", maxsplit=1))
        return street, city_filter
    return full_address, ""


def _match_address(lookup, full_address: str) -> dict:
    """Pick the search result for the configured address."""
    street, city_filter = _split(full_address)

    results = lookup.json().get("fp", [])
    if not results:
        raise SourceArgumentNotFound("address", full_address)

    if city_filter:
        filtered = [
            e for e in results if e.get("Ort", "").lower() == city_filter.lower()
        ]
        if filtered:
            results = filtered

    match = next(
        # codespell:ignore-next-line adress
        (e for e in results if e.get("Adress", "").lower() == street.lower()),
        None,
    )
    if match is not None:
        return match
    if len(results) == 1:
        return results[0]

    # codespell:ignore-next-line adress
    suggestions = [f"{e['Adress']}, {e['Ort']}" for e in results if "Adress" in e]
    raise SourceArgumentNotFoundWithSuggestions("address", full_address, suggestions)


def _schedule_url(address_id: str, address: str, **_) -> str:
    street, _city_filter = _split(address)
    query = urlencode(
        {
            "query": street,
            "id": address_id,
            "calendar_type": "ical",
            "action": "fetchDataFromFetchPlannerCalendar",
            "level": "ajax",
            "type": "json",
        }
    )
    return f"{_API_URL}/calendar?{query}"


def _upcoming_pickups(response, source) -> dict:
    """The matched address's next pickups, as parallel date and type lists."""
    return _match_address(response, source.params["address"]).get("Exec") or {}


@final
class Source(BaseSource):
    TITLE = "NSR - Nordvästra Skånes Renhållnings AB"
    DESCRIPTION = "Source for NSR waste collection schedule in northwest Skåne, Sweden."
    URL = "https://nsr.se"
    COUNTRY = "se"

    TEST_CASES: ClassVar[dict] = {
        "Kattarp villa": {"address": "Signestorpsvägen 1"},
        "Helsingborg city": {"address": "Drottninggatan 100, Helsingborg"},
        "Kattarp with garden waste": {"address": "Signestorpsvägen 13"},
    }

    REGIONS = ()

    PARAMS = (street_address(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street address as shown on the NSR website (e.g. "
            "'Storgatan 1'). Do not include postal code. Search at "
            "https://nsr.se/privat/allt-om-din-sophamtning/nar-toms-mitt-karl/tomningskalender/"
        ),
    }

    RAISE_ON_EMPTY = True

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Request(
            lambda address, **_: (
                f"{_API_URL}/search?{urlencode({'query': _split(address)[0]})}"
            )
        ),
        targets=lambda source, search: [
            _schedule_url(
                _match_address(search, source.params["address"])["id"],
                **source.params,
            )
        ],
        include_prepared=True,
    )

    parse = parsers.RoutedResponses(
        route=lambda response: (
            "search" if response.text.lstrip().startswith("{") else "ics"
        ),
        parsers={
            "search": parsers.ParallelListsParser(
                _upcoming_pickups, dates="Datum", labels="AvfallsTyp"
            ),
            "ics": parsers.IcsParser(),
        },
    )

    # The two replies overlap, and the feed itself repeats every event.
    preprocess = preprocessors.Deduplicate()

    transform = ICSTransformer(
        type_value_map={
            "KÄRL 1": wt.GENERAL_WASTE,
            "KÄRL 2": wt.RECYCLABLES,
            "Trädgårdsavfall": wt.GARDEN_WASTE,
            "Restavfall": wt.GENERAL_WASTE,
            "Matavfall": wt.FOOD_WASTE,
            "Pappersförpackningar": wt.PAPER,
            "Tidningar": wt.PAPER,
            "Ofärgat glas": wt.GLASS,
            "Färgat glas": wt.GLASS,
            "Plastförpackningar": wt.RECYCLABLES,
            "Metallförpackningar": wt.RECYCLABLES,
            "Miljöfarligt avfall": wt.HAZARDOUS,
        }
    )
