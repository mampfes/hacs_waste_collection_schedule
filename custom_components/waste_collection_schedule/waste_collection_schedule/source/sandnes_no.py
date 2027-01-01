from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.service.Tommekalender import (
    TommekalenderParser,
    TommekalenderRetriever,
)
from waste_collection_schedule.transformers import RowTransformer


@final
class Source(BaseSource):
    TITLE = "Sandnes Kommune"
    DESCRIPTION = "Source for Sandnes Kommune, Norway"
    URL = "https://www.sandnes.kommune.no/"
    COUNTRY = "no"
    RAISE_ON_EMPTY = True
    # "Hageavfall" and "Juletre" are both garden waste and can share a day in January.
    IGNORE_DUPLICATES_DEFAULT = True
    WASTE_TYPES: ClassVar[list] = [
        wt.RECYCLABLES,
        wt.GENERAL_WASTE,
        wt.GARDEN_WASTE,
        wt.FOOD_WASTE,
        wt.PAPER,
        wt.GLASS,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Langgata 102D": {"address": "Langgata 102D"},
    }

    PARAMS = (street_address(optional=True),)
    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number, for example `Langgata 102 D`. "
            "Existing configurations with `id` still work."
        ),
        "nb": (
            "Skriv inn gateadressen din, for eksempel `Langgata 102 D`. "
            "Eksisterende oppsett med `id` virker fortsatt."
        ),
    }

    retrieve = TommekalenderRetriever(
        calendar_url="https://www.hentavfall.no/rogaland/sandnes/tommekalender/show",
        search_url="https://www.hentavfall.no/api/renovasjonservice/AddressSearch",
        municipality_number="1108",
        # The page ignores the numbers, which older configurations also have.
        property_params=("id",),
    )
    parse = TommekalenderParser()
    transform = RowTransformer(
        type_value_map={
            "Restavfall": wt.GENERAL_WASTE,
            "Plastemballasje": wt.RECYCLABLES,
            "Matavfall": wt.FOOD_WASTE,
            "Hageavfall": wt.GARDEN_WASTE,
            "Papp og papir": wt.PAPER,
            "Glass og metallemballasje": wt.GLASS,
        },
        carry_raw_label=True,
    )
