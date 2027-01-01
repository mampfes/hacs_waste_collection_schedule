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
    TITLE = "Stavanger Kommune"
    DESCRIPTION = "Source for Stavanger Kommune, Norway"
    URL = "https://www.stavanger.kommune.no/"
    COUNTRY = "no"
    RAISE_ON_EMPTY = True
    # "Hage" and "Juletre" are both garden waste and can share a day in January.
    IGNORE_DUPLICATES_DEFAULT = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.GARDEN_WASTE,
        wt.FOOD_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GLASS,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Kannikgata 26 A": {"address": "Kannikgata 26 A"},
    }

    PARAMS = (street_address(optional=True),)
    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number, for example `Hafrsfjordgata 40`. "
            "Existing configurations with `gnumber`, `bnumber` and `snumber` still work."
        ),
        "nb": (
            "Skriv inn gateadressen din, for eksempel `Hafrsfjordgata 40`. "
            "Eksisterende oppsett med `gnumber`, `bnumber` og `snumber` virker fortsatt."
        ),
    }

    retrieve = TommekalenderRetriever(
        calendar_url=(
            "https://www.stavanger.kommune.no/renovasjon-og-miljo/tommekalender/"
            "finn-kalender/show"
        ),
        search_url=(
            "https://www.stavanger.kommune.no/api/renovasjonservice/"
            "GroupedAddressSearch"
        ),
        municipality_number="1103",
        # The page ignores the id, which older configurations also have.
        property_params=("gnumber", "bnumber", "snumber"),
    )
    parse = TommekalenderParser()
    transform = RowTransformer(
        type_value_map={
            "Restavfall": wt.GENERAL_WASTE,
            "Hage": wt.GARDEN_WASTE,
            "Mat": wt.FOOD_WASTE,
            "Papp og papir": wt.PAPER,
            "Papp/papir": wt.PAPER,
            "Plastemballasje": wt.RECYCLABLES,
            "Glass og metallemballasje": wt.GLASS,
        },
        carry_raw_label=True,
    )
