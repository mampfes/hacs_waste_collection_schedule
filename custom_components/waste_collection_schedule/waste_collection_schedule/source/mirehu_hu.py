"""MiReHu Miskolci Regionális Hulladékgazdálkodási Nonprofit Kft. (Miskolc, Hungary).

MiReHu serves Miskolc and 60 more settlements in Borsod-Abaúj-Zemplén and
Hajdú-Bihar county. Its waste calendar ("Hulladéknaptár" on
https://www.mirehu.hu/ugyfelszolgalat) is the page
https://mirehu.bluespot.hu/waste_calendar, which reads an open JSON API: the
settlement list, the streets of a settlement, the house numbers of a street
(each with the provider's collection-point code) and the schedule of one code.

The schedule is a rolling window of ISO dates (about thirteen months ahead)
per waste stream, so there is no year to select. The settlement and the street
may be typed without accents; the house number must be one the provider lists
for the street. The API allows 60 requests per minute; one fetch issues four.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final

from waste_collection_schedule import (
    date_parsers,
    field_terms,
    lookups,
    parsers,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import RowTransformer

_API = "https://mirehu.bluespot.hu/api"

# bio_dates is part of every answer but was empty for every address checked.
_TYPE_MAP = {
    "mixed_dates": wt.GENERAL_WASTE,
    "recycle_dates": wt.RECYCLABLES,
    "green_dates": wt.GARDEN_WASTE,
    "bio_dates": wt.ORGANIC,
}


def _named(names: list[str], value: Any, argument: str) -> str:
    """The provider's spelling of ``value``: exact first, then accent-less."""
    listed = {name: name for name in names}
    for name in names:
        if lookups.normalize_text(name) == lookups.normalize_text(value):
            return name
    return lookups.resolve(
        listed, value, argument=argument, normalize=lookups.normalize_loose
    )


def _settlement(response: Any, *_keys: Any, municipality: str, **_params: Any) -> str:
    return _named(response.json()["data"], municipality, "municipality")


def _street(response: Any, *_keys: Any, street: str, **_params: Any) -> str:
    return _named(response.json()["data"], street, "street")


def _house_key(value: Any) -> str:
    """'12 / a.' and '12/A' are the same house number."""
    return re.sub(r"[\s.]+", "", str(value)).casefold()


def _place_code(response: Any, *_keys: Any, house_number: Any, **_params: Any) -> int:
    """The collection-point code of the house number.

    A number listed twice on a street is told apart by its address type, as
    on the provider's page: "12 - <address type>".
    """
    houses = response.json()["data"]
    numbers = [str(house["house_number"]) for house in houses]
    codes: dict[str, int] = {}
    repeated: dict[str, list[str]] = {}
    for house, number in zip(houses, numbers, strict=True):
        label = number
        if numbers.count(number) > 1:
            label = f"{number} - {house['address_type']['hu']}"
            repeated.setdefault(_house_key(number), []).append(label)
        codes.setdefault(label, house["local_account_place_code"])
    wanted = _house_key(house_number)
    for label, code in codes.items():
        if _house_key(label) == wanted:
            return code
    if wanted in repeated:
        raise SourceArgAmbiguousWithSuggestions(
            "house_number", house_number, repeated[wanted]
        )
    raise SourceArgumentNotFoundWithSuggestions("house_number", house_number, codes)


@final
class Source(BaseSource):
    TITLE = "MiReHu Miskolci Regionális Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = (
        "Source for the MiReHu waste calendar: Miskolc and 60 more settlements "
        "in Borsod-Abaúj-Zemplén and Hajdú-Bihar county, Hungary."
    )
    URL = "https://www.mirehu.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.ORGANIC,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Miskolc Győri kapu 12": {
            "municipality": "Miskolc",
            "street": "Győri kapu",
            "house_number": 12,
        },
        "Bogács Akác utca 1": {
            "municipality": "Bogács",
            "street": "Akác utca",
            "house_number": "1",
        },
        "Tiszagyulaháza Kossuth utca 1": {
            "municipality": "Tiszagyulaháza",
            "street": "Kossuth utca",
            "house_number": "1",
        },
        "Mezőkövesd without accents": {
            "municipality": "mezokovesd",
            "street": "Kisjanko Bori utca",
            "house_number": "11",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Miskolc unknown street": {
            "municipality": "Miskolc",
            "street": "Nincsilyen utca",
            "house_number": "1",
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
            ("house_number", field_terms.HOUSE_NUMBER),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints()

    HOWTO: ClassVar[dict] = {
        "en": (
            "Look up your address on https://mirehu.bluespot.hu/waste_calendar and "
            "enter the settlement, the street (with its type, e.g. 'Akác utca') "
            "and the house number as offered there. Accents are optional for the "
            "settlement and the street; the house number must be one of the listed "
            "values (e.g. '12', '104-108', '135/1')."
        ),
        "hu": (
            "Keresd meg a címedet a https://mirehu.bluespot.hu/waste_calendar "
            "oldalon, és írd be a települést, az utcát (a típusával együtt, például "
            "„Akác utca”) és a házszámot úgy, ahogy ott felkínálja. A településnél és "
            "az utcánál az ékezetek elhagyhatók. A házszám csak a listában szereplő "
            "értékek egyike lehet, például „12”, „104-108” vagy „135/1”."
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(f"{_API}/cities", pick=_settlement),
            retrievers.Lookup(
                f"{_API}/streets",
                method="POST",
                json=lambda city_name, **_: {"city_name": city_name},
                pick=_street,
            ),
            retrievers.Lookup(
                f"{_API}/house_numbers_with_codes",
                method="POST",
                json=lambda city_name, street_name, **_: {
                    "city_name": city_name,
                    "street": street_name,
                },
                pick=_place_code,
            ),
        ),
        url=f"{_API}/get_schedule_from_code",
        params=lambda city_name, street_name, place_code, **_: {
            "local_account_place_code": place_code
        },
        raise_for_status=True,
    )
    parse = parsers.KeyedDateListsParser("data", fields=_TYPE_MAP)
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map=_TYPE_MAP,
    )
