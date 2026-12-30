"""AWV: Abfallwirtschaftszweckverband Ostthüringen.

Uses the official AWV REST API (``/v1/objects/collections``) with a personal
Bearer token (``api_key``) in a single GET request. Each returned fraction
holds its upcoming ISO dates in a ``dates`` list, which ``ExplodeList``
flattens into one record per collection for ``JsonTransformer``.
"""

from typing import Any, ClassVar, TypedDict, final

from waste_collection_schedule import (
    date_parsers,
    parsers,
    preprocessors,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import api_key, city, house_number, street
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.transformers import JsonTransformer

_API_URL = "https://prod.api.awv-ot.de/v1/objects/collections"

_REGISTRATION_URL = "https://awv-ot.de/api-zugang"
_CLIENT_HEADER = "homeassistant-waste-collection-schedule/1.0.0"


class _Fraction(TypedDict):
    """Fields read from each entry of the API's ``fractions`` array."""

    fraction: str
    dates: list[str]


def _normalize_api_key(raw_key: str) -> str:
    key = raw_key.strip()
    if key.lower() == "bearer":
        return ""
    if key.lower().startswith("bearer "):
        return key[7:].strip()
    return key


def _request_params(city: str, street: str, hnr: str, **_: Any) -> dict[str, str]:
    return {
        "place": city.strip(),
        "street": street.strip(),
        "houseNumber": str(hnr).strip(),
    }


def _request_headers(api_key: str, **_: Any) -> dict[str, str]:
    token = _normalize_api_key(api_key)
    if not token:
        raise SourceArgumentException(
            "api_key",
            f"Please provide a valid API key (request one at {_REGISTRATION_URL}).",
        )
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, application/problem+json",
        "X-AWV-Client": _CLIENT_HEADER,
    }


@final
class Source(BaseSource):
    TITLE = "AWV: Abfallwirtschaftszweckverband Ostthüringen"
    DESCRIPTION = "Source for AWV Ostthüringen via the official AWV API."
    URL = "https://awv-ot.de/"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@awv-ot"]
    RAISE_ON_EMPTY = True

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            f"Request your personal API key (Bearer token) at {_REGISTRATION_URL}. "
            "Enter city, street and house number as shown in the AWV collection calendar."
        ),
        "de": (
            f"Beantragen Sie Ihren persönlichen API-Key (Bearer-Token) unter {_REGISTRATION_URL}. "
            "Geben Sie Ort, Straße und Hausnummer wie in der AWV-Abfuhrterminauskunft an."
        ),
    }

    WASTE_TYPES: ClassVar[list[wt.WasteType]] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict[str, dict[str, str]]] = {
        "Gera, Ebelingstraße 10": {
            "city": "Gera",
            "street": "Ebelingstraße",
            "hnr": "10",
            "api_key": "!secret awv_ot_de_api_key",
        },
        "Gera, Ebelingstraße 10/1": {
            "city": "Gera",
            "street": "Ebelingstraße",
            "hnr": "10/1",
            "api_key": "!secret awv_ot_de_api_key",
        },
    }

    PARAMS = (city(), street(), house_number("hnr"), api_key())

    _TYPE_VALUE_MAP: ClassVar[dict[str, wt.WasteType]] = {
        "Hausmüll": wt.GENERAL_WASTE,
        "Bio": wt.ORGANIC,
        "Papier": wt.PAPER,
        "LVP": wt.RECYCLABLES,
    }

    retrieve = retrievers.HttpGetRetriever(
        url=_API_URL,
        params=_request_params,
        headers=_request_headers,
        timeout=15,
    )

    parse = parsers.JsonParser(
        "fractions",
        shape=list[_Fraction],
        raise_for_status=True,
    )

    preprocess = preprocessors.ExplodeList("dates", into="date")

    transform = JsonTransformer(
        date_key="date",
        type_key="fraction",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map=_TYPE_VALUE_MAP,
    )
