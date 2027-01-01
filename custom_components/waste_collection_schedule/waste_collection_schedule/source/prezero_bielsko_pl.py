from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import EachResponse, eval_json
from waste_collection_schedule.retrievers import Lookup, Request, YearlyRetriever
from waste_collection_schedule.service.SitaSchedule import SitaScheduleParser
from waste_collection_schedule.transformers import JsonTransformer

_API_URL = "https://prezero-bielsko.pl/harmonogramy/index.php"
_CITY = "Bielsko-Biała"
_HEADERS = {
    "accept": "*/*",
    "content-type": "application/x-www-form-urlencoded; charset=UTF-8",
    "x-requested-with": "XMLHttpRequest",
}


def _form(year: int, view: str, q: str, **fields: str) -> dict[str, str]:
    return {
        "option": "com_sita",
        "view": view,
        "q": q,
        **fields,
        "rok": str(year),
    }


def _street(response, *keys, street, **_) -> str:
    """The provider's spelling of the street, matched case-insensitively."""
    streets = [row["ulica"] for row in eval_json(response)["dane"] if "ulica" in row]
    for candidate in streets:
        if candidate.lower() == street.lower():
            return candidate
    raise SourceArgumentNotFoundWithSuggestions("street", street, streets)


def _house_number(response, *keys, house_number, **_) -> str:
    numbers = [row["numer"] for row in eval_json(response)["dane"] if "numer" in row]
    if house_number not in numbers:
        raise SourceArgumentNotFoundWithSuggestions(
            "house_number", house_number, numbers
        )
    return house_number


def _symbol(response, *keys, house_number, **_) -> str:
    """The id the schedule request is keyed by."""
    rows = eval_json(response)["dane"]
    if not rows:
        raise SourceArgumentNotFound("house_number", house_number)
    return rows[0]["symbol"]


@final
class Source(BaseSource):
    TITLE = "PreZero Bielsko-Biała"
    DESCRIPTION = "Source for PreZero Bielsko-Biała waste collection schedule"
    URL = "https://prezero-bielsko.pl/harmonogram-odbioru-odpadow/"
    COUNTRY = "pl"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.FOOD_WASTE,
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.GLASS,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
        wt.OTHER,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Test_001": {"street": "Krakowska", "house_number": "12"},
        "Test_002": {"street": "1 Maja", "house_number": "10"},
        "Test_003": {"street": "Bajki", "house_number": "12A"},
        "Test_004": {"street": "Chabrowa", "house_number": "1B"},
    }

    PARAMS = (
        street("street"),
        house_number("house_number"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number in Bielsko-Biała as they appear on "
            "https://prezero-bielsko.pl/harmonogram-odbioru-odpadow/."
        ),
    }

    # The address is resolved per year: the provider renames streets and changes
    # its ids between two years' schedules.
    retrieve = YearlyRetriever(
        fetch=Request(
            _API_URL,
            params=lambda year, _context, matched_street, number, symbol, **_: _form(
                year,
                "daty",  # codespell:ignore daty
                symbol,
            ),
            before=(
                Lookup(
                    _API_URL,
                    method="POST",
                    headers=_HEADERS,
                    data=lambda year, _context, **_: _form(year, "ulice", _CITY),
                    pick=_street,
                ),
                Lookup(
                    _API_URL,
                    method="POST",
                    headers=_HEADERS,
                    data=lambda year, _context, matched_street, **_: _form(
                        year, "numery", _CITY, ulica=matched_street
                    ),
                    pick=_house_number,
                ),
                Lookup(
                    _API_URL,
                    method="POST",
                    headers=_HEADERS,
                    data=lambda year, _context, matched_street, number, **_: _form(
                        year, "typy", _CITY, ulica=matched_street, numer=number
                    ),
                    pick=_symbol,
                ),
            ),
        ),
    )
    parse = EachResponse(SitaScheduleParser(), skip_failures_from=1)
    transform = JsonTransformer(
        date_key="date",
        type_key="rodzaj",
        type_value_map={
            "kuchenne": wt.FOOD_WASTE,
            "resztkowe": wt.GENERAL_WASTE,
            "makulatura": wt.PAPER,
            "szklo": wt.GLASS,
            "mix": wt.RECYCLABLES,
            "zielone": wt.GARDEN_WASTE,
            "gabaryty": wt.BULKY_WASTE,
            # ash (popiół), a stream the legacy source reported as "unknown"
            "popiol": wt.OTHER,
        },
    )
