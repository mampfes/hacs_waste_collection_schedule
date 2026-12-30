from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import uprn
from waste_collection_schedule.service.uk_cloud9_apps import (
    Cloud9Parser,
    Cloud9Retriever,
)
from waste_collection_schedule.transformers import RowTransformer


@final
class Source(BaseSource):
    TITLE = "Milton Keynes council"
    DESCRIPTION = "Source for Milton Keynes council."
    URL = "milton-keynes.gov.uk"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.PAPER,
    ]

    TEST_CASES: ClassVar[dict] = {
        "North Row, Central": {"uprn": 25032037},
        "Adelphi Street, Campbell Park": {"uprn": 25044504},
    }

    PARAMS = (uprn(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Find your UPRN at https://www.findmyaddress.co.uk/ by searching for "
            "your address."
        ),
    }

    # The council's pilot app is built on Cloud9's Citizen Mobile platform.
    # Unlike the AchieveForms round checker this replaces, its API applies
    # holiday revisions: a shifted collection carries the revised date (with
    # dateChanged set) instead of the usual weekday. It returns the next
    # collection per container, keyed by UPRN.
    retrieve = Cloud9Retriever("milton-keynes", uprn_field="uprn")
    parse = Cloud9Parser()
    # Container descriptions vary by property type: houses have bins, some
    # properties have sacks, and flats have communal bins. Blue and red
    # recycling are separate collections in alternate weeks: red lid bins
    # and red sacks are for paper and cardboard; blue ones are for plastic,
    # metal and glass. Communal recycling bins contain mixed recyclables.
    transform = RowTransformer(
        type_value_map={
            "Refuse Bins": wt.GENERAL_WASTE,
            "Communal Refuse Bins": wt.GENERAL_WASTE,
            "Black Refuse Sacks": wt.GENERAL_WASTE,
            "Blue Lid Recycling Bins": wt.RECYCLABLES,
            "Red Lid Recycling Bins": wt.PAPER,
            "Communal Recycling Bins": wt.RECYCLABLES,
            "Blue Recycling Sacks": wt.RECYCLABLES,
            "Red Recycling Sacks": wt.PAPER,
            "Food and Garden Waste Bins": wt.ORGANIC,
        },
        carry_raw_label=True,
    )
