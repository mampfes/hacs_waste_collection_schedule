from typing import ClassVar, final

from waste_collection_schedule import date_parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import postcode, uprn
from waste_collection_schedule.service.BartecPublicDashboard import (
    BartecDashboardParser,
    BartecDashboardRetriever,
)
from waste_collection_schedule.transformers import JsonTransformer


@final
class Source(BaseSource):
    TITLE = "Portsmouth City Council"
    DESCRIPTION = "Source for waste collection services for Portsmouth City Council."
    URL = "https://www.portsmouth.gov.uk"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.FOOD_WASTE,
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Fawcett Road": {"postcode": "PO4 0LE", "uprn": 1775027540},
        "Westbourne Road": {"postcode": "PO2 7LB", "uprn": "1775084532"},
    }

    PARAMS = (postcode(), uprn())

    retrieve = BartecDashboardRetriever(
        "https://recyclingandrubbish.portsmouth.gov.uk/PublicDashboard"
    )
    parse = BartecDashboardParser()
    transform = JsonTransformer(
        date_key="date",
        type_key="type",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
    )
