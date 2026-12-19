"""MPO Kraków, Poland.

The city's schedule site (https://harmonogram.mpo.krakow.pl/) answers an address
search with the matching properties and a property id with every pickup date,
one record per day carrying a flag for each collected round. The flags are
unfolded into one labelled row per round and mapped onto canonical WasteTypes.
"""

import re
from typing import ClassVar, final

from waste_collection_schedule import (
    config_params,
    parsers,
    preprocessors,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.transformers import JsonTransformer

_API = "https://harmonogram.mpo.krakow.pl/api.php"

# The pickup flag of a day record and the round it stands for.
_FLAG_LABELS = {
    "f_black": "Odpady zmieszane",
    "f_yellow": "Metale i tworzywa",
    "f_blue": "Papier",
    "f_green": "Szkło",
    "f_brown": "Bioodpady",
    "f_garden": "Odpady zielone",
    "f_barrel": "Odpady kuchenne",
}


def _split_number(building_number: str) -> tuple[str, str]:
    """``"40d DW"`` -> (``"40d"``, ``"DW"``): the number and the property type."""
    parts = building_number.strip().split()
    # A single trailing letter belongs to the number ("40 d"), not to the type.
    if len(parts) > 1 and parts[-1].isalpha() and len(parts[-1]) > 1:
        return "".join(parts[:-1]).lower(), parts[-1].upper()
    return "".join(parts).lower(), ""


def _search_query(street_name: str, building_number: str, **_) -> str:
    number, _type = _split_number(building_number)
    digits = re.match(r"\d+", number)
    return f"{street_name.strip()} {digits.group(0) if digits else number}"


def _property_id(response, street_name: str, building_number: str, **_) -> int:
    number, property_type = _split_number(building_number)
    street = street_name.strip().lower()
    candidates = [
        item
        for item in response.json()
        if street in item["full_address"].lower()
        and str(item["house_number"]).replace(" ", "").lower() == number
    ]
    typed = [
        item
        for item in candidates
        if not property_type or item["property_type"] == property_type
    ]
    if not typed:
        raise SourceArgumentNotFoundWithSuggestions(
            "building_number",
            building_number,
            [
                f"{item['house_number']} {item['property_type']}"
                for item in candidates or response.json()
            ],
        )
    if len({item["id"] for item in typed}) > 1:
        raise SourceArgAmbiguousWithSuggestions(
            "street_name", street_name, [item["full_address"] for item in typed]
        )
    return typed[0]["id"]


def _round_labels(record, source) -> list[str]:
    return [label for flag, label in _FLAG_LABELS.items() if record.get(flag)]


@final
class Source(BaseSource):
    TITLE = "MPO Kraków"
    DESCRIPTION = "Source script for MPO Kraków"
    URL = "https://harmonogram.mpo.krakow.pl/"
    COUNTRY = "pl"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Romanowicza 1 DM": {"street_name": "Romanowicza", "building_number": "1 DM"},
        "Na Wrzosach 43 DJ": {"street_name": "Na Wrzosach", "building_number": "43 DJ"},
        "Świtezianki 7 DB": {"street_name": "Świtezianki", "building_number": "7 DB"},
        "Przewóz 40d DW": {"street_name": "Przewóz", "building_number": "40d DW"},
    }

    PARAMS = (
        config_params.street(field="street_name"),
        config_params.house_number(field="building_number"),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.PAPER,
        wt.GLASS,
        wt.ORGANIC,
        wt.GARDEN_WASTE,
        wt.FOOD_WASTE,
    ]

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                _API,
                params=lambda street_name, building_number, **_: {
                    "action": "search",
                    "q": _search_query(street_name, building_number),
                },
                pick=_property_id,
            ),
        ),
        url=_API,
        params=lambda property_id, **_: {
            "action": "schedule",
            "property_id": property_id,
        },
    )
    parse = parsers.JsonParser("pickups")
    preprocess = preprocessors.ExplodeList(_round_labels, into="label")
    transform = JsonTransformer(
        date_key="pickup_date",
        type_key="label",
        type_value_map={
            "Odpady zmieszane": wt.GENERAL_WASTE,
            "Metale i tworzywa": wt.RECYCLABLES,
            "Papier": wt.PAPER,
            "Szkło": wt.GLASS,
            "Bioodpady": wt.ORGANIC,
            "Odpady zielone": wt.GARDEN_WASTE,
            "Odpady kuchenne": wt.FOOD_WASTE,
        },
    )
