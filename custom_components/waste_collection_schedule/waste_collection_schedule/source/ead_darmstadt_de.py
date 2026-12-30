import datetime
import re
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street
from waste_collection_schedule.exceptions import (
    SourceArgumentExceptionMultiple,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.lookups import normalize_loose
from waste_collection_schedule.preprocessors import FlattenGroups
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever
from waste_collection_schedule.transformers import RowTransformer

# The JSON API behind the calendar on ead.darmstadt.de. Schedules are per
# address, so the address is first resolved to a waste disposal object id.
API_URL = "https://ead-elog-planung.clickbar.app/api/v1/waste-calendar"


def _compact(value: object) -> str:
    """Drop spaces: the search finds "11a" but nothing for "11 a"."""
    return "".join(str(value).split())


def _base_code(label: str) -> str:
    """Drop the interval the provider may append to a code ("PPK_2" -> "PPK")."""
    return re.sub(r"_\d+$", "", label.strip())


def _pick_object_id(response, *, street, house_number, **_) -> str:
    """Return the id of the configured address among the fuzzy search results."""
    found = response.json()["data"]
    if not found:
        # An unknown street and an unknown house number look the same here.
        raise SourceArgumentExceptionMultiple(
            ("street", "house_number"),
            f"No address found for '{street} {house_number}'.",
        )
    in_street = [
        item
        for item in found
        if normalize_loose(item["street"]) == normalize_loose(street)
    ]
    for item in in_street:
        if item["house_number"].casefold() == _compact(house_number).casefold():
            return item["id"]
    if in_street:
        raise SourceArgumentNotFoundWithSuggestions(
            "house_number", house_number, [item["house_number"] for item in in_street]
        )
    raise SourceArgumentNotFoundWithSuggestions(
        "street", street, sorted({item["street"] for item in found})
    )


def _date_range(*_, **__) -> dict[str, str]:
    """This year and the next, the range the provider's own page requests."""
    year = datetime.date.today().year
    return {"from": f"{year}-01-01", "to": f"{year + 1}-12-31"}


@final
class Source(BaseSource):
    TITLE = "EAD Darmstadt"
    DESCRIPTION = "Source script for waste collection in Darmstadt ead.darmstadt.de"
    URL = "https://ead.darmstadt.de/"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    # One date can list the same kind twice, with different intervals.
    IGNORE_DUPLICATES_DEFAULT = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.ORGANIC,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Achatweg 1": {"street": "Achatweg", "house_number": "1"},
        "Stresemannstraße 11A": {"street": "Stresemannstraße", "house_number": "11 a"},
        "Kleyerstraße 20": {"street": "Kleyerstraße", "house_number": 20},
        "Untere Mühlstraße 2": {"street": "Untere Mühlstraße", "house_number": "2"},
    }

    PARAMS = (street(), house_number())

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number as they are suggested by the "
            "address search on "
            "https://ead.darmstadt.de/unser-angebot/privathaushalte/abfallkalender/."
        ),
        "de": (
            "Geben Sie Straße und Hausnummer so ein, wie sie die Adresssuche auf "
            "https://ead.darmstadt.de/unser-angebot/privathaushalte/abfallkalender/ "
            "vorschlägt."
        ),
    }

    retrieve = LookupChainRetriever(
        steps=(
            Lookup(
                f"{API_URL}/search",
                params=lambda *, street, house_number, **_: {
                    "q": f"{street} {_compact(house_number)}",
                    "limit": 50,
                },
                raise_for_status=True,
                pick=_pick_object_id,
            ),
        ),
        url=lambda object_id, **_: (
            f"{API_URL}/waste-disposal-objects/{object_id}/emptyings"
        ),
        params=_date_range,
        raise_for_status=True,
    )
    # {"2027-01-06": ["BIO"], "2027-01-07": ["RM"], ...}
    parse = parsers.JsonParser()
    preprocess = FlattenGroups(with_key=True)
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        clean=_base_code,
        type_value_map={
            "RM": wt.GENERAL_WASTE,
            "PPK": wt.PAPER,
            "WET": wt.RECYCLABLES,
            "BIO": wt.ORGANIC,
        },
    )
