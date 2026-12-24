"""Alpine Shire Council (Victoria, Australia).

Two-step Drupal Views lookup:
1. ``GET`` the Views Autocomplete Filters endpoint to resolve free-text input
   to the council's canonical address string.
2. ``GET`` ``/views/ajax`` for the ``address_lookup`` view (``block_1``), which
   returns Drupal AJAX commands containing the rendered collection HTML inside
   an ``insert`` command.
"""

import datetime
import re
from collections.abc import Iterable
from typing import Any, ClassVar, TypedDict, final

from bs4 import BeautifulSoup
from waste_collection_schedule import date_parsers, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.preprocessors import Compose
from waste_collection_schedule.transformers import RowTransformer

_BASE_URL = "https://www.alpineshire.vic.gov.au"
_AUTOCOMPLETE_URL = (
    f"{_BASE_URL}/views-autocomplete-filters/address_lookup/block_1/ezi_address/0"
)
_VIEWS_AJAX_URL = f"{_BASE_URL}/views/ajax"
_AJAX_HEADERS = {
    "Accept": "application/json",
    "X-Requested-With": "XMLHttpRequest",
}

_BIN_FIELDS = (
    ("div.views-field-waste-day p.field-content", "waste"),
    ("div.views-field-recycling-day p.field-content", "recycling"),
    ("div.views-field-fogo-day p.field-content", "fogo"),
)

_DATE_RE = re.compile(
    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+"
    r"(\d{1,2})(?:st|nd|rd|th)\s+([A-Za-z]+)\s+(\d{4})\b",
    re.IGNORECASE,
)
_IN_DAYS_RE = re.compile(r"\bin\s+(\d+)\s+days?\b", re.IGNORECASE)
_PARSE_DATE = date_parsers.for_format("%d %B %Y")


class _AjaxCommand(TypedDict):
    """A single command object in a Drupal Views AJAX response."""

    command: str


def _pick_address(response: Any, *_keys: Any, address: str, **_: Any) -> str:
    """Resolve user input against Alpine Shire's address autocomplete."""
    results = response.json()
    if not isinstance(results, list) or not results:
        raise SourceArgumentNotFound("address", address)

    values = [
        str(item["value"])
        for item in results
        if isinstance(item, dict) and item.get("value")
    ]
    if not values:
        raise SourceArgumentNotFound("address", address)
    # The autocomplete matches substrings ("8 HICKS LANE" also finds "48 HICKS
    # LANE"), so even a single hit may be a neighbour's address.
    wanted = " ".join(address.split()).casefold()
    normalised = {value: " ".join(value.split()).casefold() for value in values}
    for value, candidate in normalised.items():
        if candidate == wanted:
            return value
    # Accept an address typed without its town or postcode if it is unique.
    prefixed = [v for v, c in normalised.items() if c.startswith(f"{wanted} ")]
    if len(prefixed) == 1:
        return prefixed[0]
    raise SourceArgumentNotFoundWithSuggestions("address", address, values)


def _extract_rows(
    records: Iterable[dict[str, Any]], source: BaseSource | None = None
) -> Iterable[tuple[datetime.date, str]]:
    """Extract ``(date, bin_key)`` rows from Drupal ``insert`` HTML commands."""
    seen: set[tuple[datetime.date, str]] = set()
    for command in records:
        if command.get("command") != "insert":
            continue
        html = command.get("data")
        if not isinstance(html, str) or not html.strip():
            continue

        soup = BeautifulSoup(html, "html.parser")
        for selector, bin_key in _BIN_FIELDS:
            elem = soup.select_one(selector)
            if elem is None:
                continue
            text = elem.get_text(" ", strip=True)
            if not text or "no service" in text.casefold():
                continue

            parsed_dates = [
                _PARSE_DATE(f"{match.group(1)} {match.group(2)} {match.group(3)}")
                for match in _DATE_RE.finditer(text)
            ]

            if "is today" in text.casefold():
                days_match = _IN_DAYS_RE.search(text)
                if parsed_dates and days_match:
                    today = parsed_dates[0] - datetime.timedelta(
                        days=int(days_match.group(1))
                    )
                else:
                    today = datetime.date.today()
                row = (today, bin_key)
                if row not in seen:
                    seen.add(row)
                    yield row

            for collection_date in parsed_dates:
                row = (collection_date, bin_key)
                if row not in seen:
                    seen.add(row)
                    yield row


@final
class Source(BaseSource):
    TITLE = "Alpine Shire Council"
    DESCRIPTION = "Source for Alpine Shire Council."
    URL = _BASE_URL
    COUNTRY = "au"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@yuriireal"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Bright (standard)": {"address": "12 CHURCHILL AVENUE BRIGHT 3741"},
        "Harrietville (tomorrow)": {
            "address": "158 GREAT ALPINE ROAD HARRIETVILLE 3741"
        },
        "Tawonga South (today and next)": {
            "address": "106 SIMMONDS CREEK ROAD TAWONGA SOUTH 3698"
        },
        "Dederang (rural, no FOGO)": {"address": "8 HICKS LANE DEDERANG 3691"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown address": {"address": "99999 NONEXISTENT ROAD BRIGHT 3741"},
        "Ambiguous address": {"address": "CHURCHILL AVENUE BRIGHT"},
    }

    PARAMS = (street_address("address"),)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter your address as listed in the "
            "[Alpine Shire Council address lookup]"
            "(https://www.alpineshire.vic.gov.au/address-lookup), "
            "e.g. '12 CHURCHILL AVENUE BRIGHT 3741'."
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                _AUTOCOMPLETE_URL,
                params=lambda address, **_: {"q": address},
                headers=_AJAX_HEADERS,
                pick=_pick_address,
                raise_for_status=True,
            ),
        ),
        url=_VIEWS_AJAX_URL,
        params=lambda resolved_address, **_: {
            "view_name": "address_lookup",
            "view_display_id": "block_1",
            "address": resolved_address,
        },
        headers=_AJAX_HEADERS,
        raise_for_status=True,
    )

    parse = parsers.JsonParser(shape=list[_AjaxCommand])

    preprocess = Compose(_extract_rows)

    transform = RowTransformer(
        type_value_map={
            "waste": wt.GENERAL_WASTE,
            "recycling": wt.RECYCLABLES,
            "fogo": wt.ORGANIC,
        },
    )
