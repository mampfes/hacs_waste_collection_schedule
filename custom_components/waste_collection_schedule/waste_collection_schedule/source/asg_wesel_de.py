"""ASG Wesel, served by the backend of the city's "Stadt Wesel" app.

ASG Wesel dropped its hausmüll.info calendar (and the app built on it) at the
end of 2026 and moved the collection dates into the city app. That app's API is
public: one request searches the addresses of a street, a second one downloads
the calendar of the matching address as iCal.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.transformers import ICSTransformer

API_URL = "https://app-api.wesel.de/v1/waste-collections"


def _normalise(address: str) -> str:
    return "".join(address.split()).casefold()


def _address_id(response, *_, street: str, house_number: str = "", **__) -> str:
    """Pick the id of the configured address from a street search.

    The provider knows each address as one string, "<street> <house number>",
    and the search also returns other streets containing the search word.
    """
    addresses = {entry["street"]: entry["id"] for entry in response.json()["content"]}
    wanted = _normalise(f"{street} {house_number or ''}")
    for address, address_id in addresses.items():
        if _normalise(address) == wanted:
            return address_id

    if not addresses:
        raise SourceArgumentNotFound("street", street)

    prefix = f"{street.casefold()} "
    numbers = [a[len(prefix) :] for a in addresses if a.casefold().startswith(prefix)]
    if numbers:
        raise SourceArgumentNotFoundWithSuggestions(
            "house_number", house_number, numbers
        )
    raise SourceArgumentNotFoundWithSuggestions(
        "street", street, sorted({a.rsplit(" ", 1)[0] for a in addresses})
    )


@final
class Source(BaseSource):
    TITLE = "ASG Wesel"
    DESCRIPTION = "Source for ASG Wesel waste collection."
    URL = "https://www.asg-wesel.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "In der Flürener Heide 6": {
            "street": "In der Flürener Heide",
            "house_number": "6",
        },
        "Am Ehrenmal 1": {"street": "Am Ehrenmal", "house_number": 1},
    }

    PARAMS = (street(), house_number(optional=True))

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number as listed in the Stadt Wesel "
            "app (https://app.wesel.de)."
        ),
        "de": (
            "Geben Sie Straße und Hausnummer so ein, wie sie in der Stadt-App "
            "Wesel (https://app.wesel.de) aufgeführt sind."
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                API_URL,
                params=lambda *_, street, **__: {"searchKeyword": street, "size": 2000},
                pick=_address_id,
            ),
        ),
        url=lambda address_id, **_: f"{API_URL}/{address_id}/ical",
        raise_for_status=True,
    )
    parse = parsers.IcsParser()
    transform = ICSTransformer(
        type_value_map={
            "Restmüll": wt.GENERAL_WASTE,
            "Biomüll": wt.ORGANIC,
            "Altpapier": wt.PAPER,
            "Gelber Sack": wt.RECYCLABLES,
        },
    )
