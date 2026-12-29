from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.preprocessors import DateFields
from waste_collection_schedule.service.ArcGis import (
    EPOCH_MS,
    HOUSE_ADDRESS_TYPES,
    ArcGisFeatureParser,
    ArcGisFeatureRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

# The layer behind the council's waste zone map: the waste zone polygons, each
# joined to the next date of every service in that zone.
_LAYER_URL = "https://mapservices.randwick.nsw.gov.au/arcgis/rest/services/extWaste/WasteZonesArcPro/MapServer/2"
_DATES = "dbo.vNextCollectionDate."


@final
class Source(BaseSource):
    TITLE = "Randwick City Council"
    DESCRIPTION = "Source for Randwick City Council waste collection."
    URL = "https://www.randwick.nsw.gov.au"
    COUNTRY = "au"
    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list] = ["@tcbutler"]
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.BULKY_WASTE,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Council Administration Centre": {
            "address": "30 Frances Street, Randwick NSW 2031"
        },
        "Lionel Bowen Library": {"address": "669 Anzac Parade, Maroubra NSW 2035"},
        "Malabar Community Library": {
            "address": "1203 Anzac Parade, Matraville NSW 2036"
        },
    }
    ERROR_TEST_CASES: ClassVar[dict] = {
        "Outside Randwick": {"address": "456 Kent Street, Sydney NSW 2000"},
    }

    PARAMS = (street_address(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street address with suburb, state and postcode, e.g. "
            "30 Frances Street, Randwick NSW 2031."
        ),
    }

    retrieve = ArcGisFeatureRetriever(_LAYER_URL, address_types=HOUSE_ADDRESS_TYPES)
    parse = ArcGisFeatureParser(argument="address")
    preprocess = DateFields(
        fields={
            _DATES + "Garbage": "Garbage",
            _DATES + "Recycling": "Recycling",
            _DATES + "GreenWaste": "FOGO",
            _DATES + "Cleanup": "Council clean-up",
            _DATES + "ChristmasTree": "Christmas tree",
        },
        parse_date=lambda value: EPOCH_MS(value) if value else None,
    )
    transform = ICSTransformer(
        type_value_map={
            "Garbage": wt.GENERAL_WASTE,
            "Recycling": wt.RECYCLABLES,
            "FOGO": wt.ORGANIC,
            "Council clean-up": wt.BULKY_WASTE,
            "Christmas tree": wt.GARDEN_WASTE,
        },
        carry_raw_label=True,
    )
