"""Gmina Dobrcz, Poland.

https://gminadobrcz.pl/harmonogram-wywozu-odpadow/ has a search form whose
drop-down lists every address area as one entry, "<village> ul. <street>" or
the village alone. Picking one reloads the page with ``?street=<id>`` and a card
per waste type listing the next collection dates. The form also asks for a house
number, which the server does not use.
"""

import re
from typing import Any, ClassVar, final

from waste_collection_schedule import field_terms, lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentRequired,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.service import MieszkaniecInfo
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://gminadobrcz.pl/harmonogram-wywozu-odpadow/"

# "Stronno ul. Łabędzia", plus the typos "Dobrcz, ul. ..." and "Sienno u.. ...".
_STREET_SEPARATOR = re.compile(r",?\s+u(?:l\.|\.\.)\s*")

_PAGE = MieszkaniecInfo.page(_URL)

_TYPES = {
    "Zmieszane": wt.GENERAL_WASTE,
    "BIO": wt.ORGANIC,
    "Tworzywo sztuczne, Metale, Opakowania wielomateriałowe": wt.RECYCLABLES,
    "Papier": wt.PAPER,
    "Szkło": wt.GLASS,
    "Wielkogabarytowe": wt.BULKY_WASTE,
    "Odzież i Tekstylia": wt.TEXTILES,
}


def _areas(response: Any) -> dict[str, dict[str, str]]:
    """Village -> street ("" for a village without streets) -> option id."""
    areas: dict[str, dict[str, str]] = {}
    for name, value in MieszkaniecInfo.address_options(response).items():
        village, *street = _STREET_SEPARATOR.split(name, 1)
        areas.setdefault(village, {})["".join(street)] = value
    return areas


def _option_id(
    response: Any, city: str | None = None, street: str | None = None, **_: Any
) -> str:
    if not city:
        raise SourceArgumentRequired("city", "Enter the name of your village.")
    streets = lookups.resolve(
        _areas(response), city, argument="city", normalize=lookups.normalize_loose
    )
    names = sorted(name for name in streets if name)
    if not street:
        if "" in streets:
            return streets[""]
        raise SourceArgumentRequiredWithSuggestions(
            "street", "This village is listed street by street.", names
        )
    if not names:
        raise SourceArgumentNotFound(
            "street", street, "this village has no streets, leave the field empty."
        )
    return lookups.resolve(
        streets, street, argument="street", normalize=lookups.normalize_loose
    )


@final
class Source(BaseSource):
    TITLE = "Gmina Dobrcz"
    DESCRIPTION = "Source for Gmina Dobrcz, Poland."
    URL = "https://gminadobrcz.pl"
    COUNTRY = "pl"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = list(_TYPES.values())

    TEST_CASES: ClassVar[dict] = {
        "Stronno, Łabędzia": {"city": "Stronno", "street": "Łabędzia"},
        "Aleksandrowiec": {"city": "Aleksandrowiec"},
        "Dobrcz, Łęgowa": {"city": "Dobrcz", "street": "Łęgowa"},
    }

    PARAMS = (
        cascading_select(("city", field_terms.CITY), ("street", field_terms.STREET)),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Select your village and street as listed on "
            "https://gminadobrcz.pl/harmonogram-wywozu-odpadow/. Leave the street "
            "empty for a village listed without streets. No house number is needed."
        ),
        "pl": (
            "Wybierz miejscowość i ulicę tak, jak na stronie "
            "https://gminadobrcz.pl/harmonogram-wywozu-odpadow/. Dla miejscowości "
            "bez ulic zostaw pole ulicy puste. Numer domu nie jest potrzebny."
        ),
    }

    retrieve = MieszkaniecInfo.schedule(_PAGE, pick=_option_id)
    parse = MieszkaniecInfo.schedule_parser()
    transform = ICSTransformer(type_value_map=_TYPES, carry_raw_label=True)

    @classmethod
    def get_choices(cls, field: str, selections: dict[str, str]) -> list[str]:
        areas = _areas(_PAGE(retrievers.detached_source()))
        if field == "city":
            return sorted(areas)
        return sorted(
            name for name in areas.get(selections.get("city", ""), {}) if name
        )
