from typing import ClassVar, final

from waste_collection_schedule import (
    date_parsers,
    parsers,
    preprocessors,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, street_address
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.transformers import JsonTransformer

_API = "https://ulricehamn.avfallsapp.se/api/widget/nova/v1/next-pickup"

# Public client token of the address search on ueab.se, set as a static
# Authorization header in the widget's sok-adress/bundle.js. Not a user secret:
# every visitor's browser sends it. The API answers 401 without it.
_HEADERS = {"Authorization": "Bearer 8fIQiejwpY7p3o8qHOe63jX2QSRK8RpAFt8Nq4QH9514cf2f"}


def _normalise(value: str) -> str:
    return " ".join(value.split()).casefold()


def _plant_ids(response, *_, address: str, city: str | None = None, **__) -> list[str]:
    """Every plant registered for the one address configured.

    The search answers ``{"<Town>": [{address, zip_city, plant_number}, ...]}``,
    or ``[]`` without a hit, and matches by prefix ("Storgatan 1" also finds
    "Storgatan 12"). One address can have several plants with different bins (a
    household and a business), so all of them are fetched. ``plant_number`` is
    an encrypted token, so it is resolved on each fetch rather than stored.
    """
    data = response.json()
    entries = [entry for group in data.values() for entry in group] if data else []
    if not entries:
        raise SourceArgumentNotFound("address", address)

    street, _sep, town = address.partition(",")
    town = city or town
    matches = [
        entry
        for entry in entries
        if _normalise(entry["address"]) == _normalise(street)
        and (not town.strip() or _normalise(entry["zip_city"]) == _normalise(town))
    ]
    labels = sorted(
        {
            f"{entry['address'].strip()}, {entry['zip_city'].strip()}"
            for entry in matches or entries
        }
    )
    if not matches:
        raise SourceArgumentNotFoundWithSuggestions("address", address, labels)
    if len(labels) > 1:  # the same street and number in several towns
        raise SourceArgAmbiguousWithSuggestions("address", address, labels)
    return [entry["plant_number"] for entry in matches]


@final
class Source(BaseSource):
    TITLE = "Ulricehamns Energi (UEAB)"
    DESCRIPTION = "Waste collection schedule for Ulricehamn Municipality, Sweden."
    URL = "https://ueab.se"
    COUNTRY = "se"
    RAISE_ON_EMPTY = True
    # Both four-compartment bins hold glass and can be emptied on the same day.
    IGNORE_DUPLICATES_DEFAULT = True
    SOURCE_CODEOWNERS: ClassVar[list] = ["@cmragnar"]

    WASTE_TYPES: ClassVar[list] = [
        wt.FOOD_WASTE,
        wt.PAPER,
        wt.GLASS,
        wt.GENERAL_WASTE,
        wt.PLASTIC,
        wt.METAL,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Storgatan 12, several plants": {"address": "Storgatan 12, Ulricehamn"},
        "Skolgatan 1, Dalum": {"address": "Skolgatan 1", "city": "Dalum"},
        "Järnvägstorget 1": {"address": "Järnvägstorget 1"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown street": {"address": "Finnsintegatan 1"},
        "Unknown house number": {"address": "Järnvägstorget 999"},
        "Street in several towns": {"address": "Skolgatan 1"},
    }

    PARAMS = (street_address("address"), city("city", optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number as shown by the address search on "
            "https://ueab.se, e.g. `Storgatan 12`. If the same address exists in "
            "several towns, also enter the town (e.g. `Dalum`). The service only "
            "publishes the next collection date of each bin."
        ),
        "sv": (
            "Ange gata och husnummer så som de visas i adressökningen på "  # codespell:ignore som
            "https://ueab.se, t.ex. `Storgatan 12`. Finns samma adress på flera "  # codespell:ignore adress
            "orter anger du även orten (t.ex. `Dalum`). Tjänsten visar bara nästa "
            "hämtningsdatum för varje kärl."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            f"{_API}/search",
            params=lambda address, **_: {"address": address.split(",")[0].strip()},
            headers=_HEADERS,
            pick=_plant_ids,
        ),
        targets=lambda source, plant_ids: plant_ids,
        fetch=retrievers.Request(
            f"{_API}/address",
            method="POST",
            data=lambda plant_id, plant_ids, **_: {"plant_id": plant_id},
            headers=_HEADERS,
        ),
    )

    parse = parsers.EachResponse(parsers.JsonParser("bins"))

    # Plants of one address often repeat the same bin and date.
    preprocess = preprocessors.Deduplicate(
        key=lambda record: (record["type"], record["pickup_date"])
    )

    # The contents of the four-compartment bins are listed on
    # https://ueab.se/avfall/villa/.
    transform = JsonTransformer(
        date_key="pickup_date",
        type_key="type",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        carry_raw_label=True,
        type_value_map={
            "Kärl 1": [wt.FOOD_WASTE, wt.PAPER, wt.GLASS],
            "Kärl 2": [wt.GENERAL_WASTE, wt.PLASTIC, wt.METAL, wt.GLASS],
            "Restavfall": wt.GENERAL_WASTE,
            "Matavfall": wt.FOOD_WASTE,
        },
    )
