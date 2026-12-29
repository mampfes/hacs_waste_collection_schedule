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
    TITLE = "East Herts Council"
    DESCRIPTION = "Source for www.eastherts.gov.uk services for East Herts Council."
    URL = "https://www.eastherts.gov.uk"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.FOOD_WASTE,
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "UPRN only": {"uprn": "100080738904"},
        "UPRN 10033104539": {"uprn": "10033104539"},
    }

    PARAMS = (uprn(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "You can find your UPRN by visiting https://www.findmyaddress.co.uk/ "
            "and entering in your address details."
        ),
    }

    # Cloud9 citizen-mobile API, which appears to serve the council's app.
    # Test responses gave only the next collection date of each bin.
    retrieve = Cloud9Retriever("eastherts", uprn_field="uprn")
    parse = Cloud9Parser()
    transform = RowTransformer(
        type_value_map={
            "Non-recyclable refuse bin": wt.GENERAL_WASTE,
            "Mixed recycling bin": wt.RECYCLABLES,
            "Cardboard & paper bin": wt.PAPER,
            "Food Caddy": wt.FOOD_WASTE,
            "Garden waste bin": wt.GARDEN_WASTE,
        },
    )
