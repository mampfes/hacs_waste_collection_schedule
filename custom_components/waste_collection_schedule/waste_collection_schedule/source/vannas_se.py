"""Source for Vännäs kommun (Sweden).

The municipality's "Sök på gatuadress och husnummer" search on the
en- och tvåfamiljshus page is an Optimizely (Episerver) app resource:

    /appresource/<page id>/<component id>/search?address=<street and number>

Both path segments are CMS content ids. They change only if the municipality
rebuilds that page, not between requests.

The endpoint matches the address exactly and case-sensitively, and answers
``{"body": {"error": "ADDRESS_NOT_FOUND"}}`` for anything else, so the source
resolves the configured address against the register the page embeds before
asking for the schedule. The same search serves every address the municipality
registers, apartments included; the flerbostadshus and fritidshus pages carry
no schedule of their own.

The reply holds only the next collections per address
(``collectionSchedules``), each with one or more ``fraction`` entries.
"""

import difflib
import json
import re
from typing import ClassVar, TypedDict, final

from waste_collection_schedule import (
    date_parsers,
    lookups,
    parsers,
    preprocessors,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever
from waste_collection_schedule.transformers import JsonTransformer

_PAGE_URL = (
    "https://vannas.se/bygga-miljo-och-infrastruktur/avfall-och-atervinning"
    "/hemsortering/en--och-tvafamiljshus"
)
_API_URL = (
    "https://vannas.se/appresource/4.7b0b1b7219cfccb61f5435/"
    "12.6642acd21a0adb42d59a1031/search"
)

# Every ``AppRegistry.registerInitialState('<component id>', {...})`` call on
# the page. The search component's state is the one carrying ``addressList``.
_STATE_START = re.compile(r"registerInitialState\('12\.[0-9a-f]+',\s*")


class _Schedule(TypedDict):
    """One collection day, with the fractions emptied on it."""

    isoDate: str
    fraction: list[str]


def _address_register(html: str) -> list[str]:
    """The addresses the page's own search offers, in the provider's order."""
    decoder = json.JSONDecoder()
    for match in _STATE_START.finditer(html):
        try:
            state, _ = decoder.raw_decode(html, match.end())
        except ValueError:
            continue
        if isinstance(state, dict) and isinstance(state.get("addressList"), dict):
            return list(state["addressList"].get("body") or [])
    raise ValueError("the Vännäs page no longer carries its address register")


def _canonical_address(response, address: str, **_) -> str:
    """The register's spelling of ``address``, or a not-found error."""
    addresses = _address_register(response.text)
    wanted = lookups.normalize_loose(address)
    for candidate in addresses:
        if lookups.normalize_loose(candidate) == wanted:
            return candidate
    raise SourceArgumentNotFoundWithSuggestions(
        "address",
        address,
        difflib.get_close_matches(address, addresses, n=5, cutoff=0.5),
    )


@final
class Source(BaseSource):
    TITLE = "Vännäs"
    DESCRIPTION = "Waste collections for Vännäs kommun."
    URL = _PAGE_URL
    COUNTRY = "se"
    RAISE_ON_EMPTY = True

    SOURCE_CODEOWNERS: ClassVar[list] = ["@synogen"]

    TEST_CASES: ClassVar[dict] = {
        "Storgatan 11": {"address": "Storgatan 11"},
        "Strandgatan 17 A": {"address": "Strandgatan 17 A"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown address": {"address": "Storgatan 99"},
    }

    PARAMS = (street_address(),)

    WASTE_TYPES: ClassVar[list] = [
        wt.FOOD_WASTE,
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.PLASTIC,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Type the street and house number as the municipality's address "
            "search lists it, including any letter suffix ('Strandgatan 17 A')."
        ),
        "sv": (
            "Ange gatuadress och husnummer som "  # codespell:ignore som
            "kommunens adressökning visar den, "
            "inklusive eventuell bokstav ('Strandgatan 17 A')."
        ),
    }

    retrieve = LookupChainRetriever(
        # Both requests check their status: a 429/503 here is an upstream
        # failure, not an unknown address, so it must not reach the guard below.
        steps=(Lookup(_PAGE_URL, pick=_canonical_address, raise_for_status=True),),
        url=_API_URL,
        params=lambda canonical, **_: {"address": canonical},
        raise_for_status=True,
    )

    parse = parsers.ArgumentGuard(
        parsers.JsonParser("body", "collectionSchedules", shape=list[_Schedule]),
        argument="address",
        contains="collectionSchedules",
        hint="the address is not served by Vännäs' collection search.",
    )

    preprocess = preprocessors.ExplodeList("fraction", into="type")

    transform = JsonTransformer(
        date_key="isoDate",
        type_key="type",
        parse_date=date_parsers.in_timezone("Europe/Stockholm"),
        type_value_map={
            "Matavfall": wt.FOOD_WASTE,
            "Restavfall": wt.GENERAL_WASTE,
            "Pappersförpackningar": wt.PAPER,
            "Plastförpackningar": wt.PLASTIC,
        },
    )
