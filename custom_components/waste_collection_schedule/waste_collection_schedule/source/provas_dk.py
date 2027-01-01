import datetime
import re
from typing import Any, ClassVar, final

from waste_collection_schedule import date_parsers, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.preprocessors import Deduplicate
from waste_collection_schedule.transformers import JsonTransformer

# Provas publishes its collection days through a WasteHero citizen portal that
# needs no account: the portal opens an anonymous session with an empty login
# and uses its token for the address search and the collection log.
_API = "https://platform-api.wastehero.io/api-crm-portal/v1"
_PORTAL = "provas-portal.wastehero.io"

_TYPE_MAP = {
    "Mad": wt.FOOD_WASTE,
    "Rest": wt.GENERAL_WASTE,
    "Mad/Rest": [wt.GENERAL_WASTE, wt.FOOD_WASTE],
    "Tilvalg Sommer Mad/Rest": [wt.GENERAL_WASTE, wt.FOOD_WASTE],
    "Pap": wt.PAPER,
    "Pap/papir": wt.PAPER,
    "Metal/glas": [wt.METAL, wt.GLASS],
    "Pap/papir + Metal/glas": [wt.PAPER, wt.METAL, wt.GLASS],
    "Plast": wt.PLASTIC,
    "Mad- og drikkekarton": wt.CARTONS,
    "Plast/mad- og drikkekarton": [wt.PLASTIC, wt.CARTONS],
    "Miljøkasse": wt.HAZARDOUS,
}


def _token(response: Any, **_: Any) -> str:
    return response.json()["token"]


def _search_text(address: str) -> str:
    # The search answers HTTP 500 to an apostrophe ("Christian X's Vej").
    return re.sub(r"[^\w,]+", " ", address).strip()


def _property_id(response: Any, _token: str, *, address: str, **_: Any) -> str:
    # A few addresses are registered twice with the same containers: the first
    # entry is kept.
    hits: dict[str, str] = {}
    for hit in response.json():
        hits.setdefault(hit["location"]["name"], hit["id"])

    wanted = lookups.normalize_loose(address)
    for name, property_id in hits.items():
        if lookups.normalize_loose(name) == wanted:
            return property_id

    # "Lembckesvej 10 A" for "Lembckesvej 10 A, 6100 Haderslev", if it is unique.
    street_only = [
        name for name in hits if lookups.normalize_loose(name.split(",")[0]) == wanted
    ]
    if len(street_only) == 1:
        return hits[street_only[0]]
    if street_only:
        raise SourceArgAmbiguousWithSuggestions("address", address, street_only)
    if hits:
        raise SourceArgumentNotFoundWithSuggestions("address", address, list(hits))
    raise SourceArgumentNotFound("address", address)


def _fraction(record: dict[str, Any]) -> str:
    container = record.get("container") or {}
    return ((container.get("waste_fraction") or {}).get("name") or "").strip()


@final
class Source(BaseSource):
    TITLE = "Provas"
    DESCRIPTION = "Source for Provas, the waste company of Haderslev Kommune, Denmark."
    URL = "https://www.provas.dk"
    COUNTRY = "dk"
    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Mathiesen"]

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.FOOD_WASTE,
        wt.PAPER,
        wt.METAL,
        wt.GLASS,
        wt.PLASTIC,
        wt.CARTONS,
        wt.HAZARDOUS,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Radhuscentret combined bins": {"address": "Rådhuscentret 6, 6500 Vojens"},
        "Lembckesvej without postcode": {"address": "Lembckesvej 10 A"},
        "Norregade registered twice": {"address": "Nørregade 16 A, 6100 Haderslev"},
    }

    PARAMS = (street_address(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your address the way https://provas-portal.wastehero.io writes "
            'it, e.g. "Rådhuscentret 6, 6500 Vojens".'
        ),
        "da": (
            "Indtast adressen, som https://provas-portal.wastehero.io skriver "  # codespell:ignore som
            'den, f.eks. "Rådhuscentret 6, 6500 Vojens".'
        ),
    }

    retrieve = retrievers.Request(
        lambda _token, property_id, **_: (
            f"{_API}/property/{property_id}/collection_log"
        ),
        params=lambda *_args, **_: {
            "from_date": datetime.date.today().isoformat(),
            "to_date": (
                datetime.date.today() + datetime.timedelta(days=365)
            ).isoformat(),
            "skip": 0,
            "limit": 1000,
        },
        headers=lambda token, _property_id, **_: {"X-API-Key": token},
        before=[
            retrievers.Lookup(
                f"{_API}/company/{_PORTAL}/login",
                method="POST",
                json={"username": "", "password": ""},
                pick=_token,
            ),
            retrievers.Lookup(
                f"{_API}/property/",
                params=lambda _token, address, **_: {"search": _search_text(address)},
                headers=lambda token, **_: {"X-API-Key": token},
                pick=_property_id,
            ),
        ],
    )

    parse = parsers.JsonParser()

    # An apartment block has several containers of the same fraction.
    preprocess = Deduplicate(key=lambda record: (record["date"], _fraction(record)))

    transform = JsonTransformer(
        date_key="date",
        type_key=_fraction,
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map=_TYPE_MAP,
    )
