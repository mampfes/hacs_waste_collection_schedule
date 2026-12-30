from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.service.ReCollect import (
    API_HOSTS,
    TYPE_VALUE_MAP,
    ReCollectEventsParser,
    address_suggest_retriever,
)
from waste_collection_schedule.transformers import ICSTransformer


@final
class Source(BaseSource):
    TITLE = "Nottingham City Council"
    DESCRIPTION = (
        "Source for nottinghamcity.gov.uk services for the city of Nottingham, UK."
    )
    URL = "https://nottinghamcity.gov.uk"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Basford Cemetery Lodge": {"address": "The Lodge Basford Cemetery"},
        "Picked suggestion": {
            "address": "The Lodge Basford Cemetery, Nottingham Road, Nottingham, NG7 7FF"
        },
    }

    PARAMS = (street_address(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Visit https://www.nottinghamcity.gov.uk/information-for-residents/"
            "bin-and-rubbish-collections/check-my-bin-collection-day/ and type your "
            "address into the search to see the exact wording, then use the same "
            "here. House number and street (e.g. '12 Example Street') work; for a "
            "flat, include the flat (e.g. 'Flat 1, 12 Example Street'). A "
            "UPRN or a postcode on its own does not work. Garden waste dates are "
            "listed for every address, but are only collected if you subscribe. If "
            "you don't, hide that waste type in the options."
        ),
    }

    retrieve = address_suggest_retriever(
        area="NottinghamCityCoun", host=API_HOSTS[1], locale="en-GB"
    )
    parse = ReCollectEventsParser(place_id="address")
    transform = ICSTransformer(type_value_map=TYPE_VALUE_MAP)
