from dataclasses import replace
from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import postcode, street_address, uprn
from waste_collection_schedule.preprocessors import ExplodeList
from waste_collection_schedule.service.MspoBinsPortal import (
    bins_portal_retriever,
    upcoming_dates,
)
from waste_collection_schedule.transformers import JsonTransformer


@final
class Source(BaseSource):
    TITLE = "Shropshire Council"
    DESCRIPTION = "Source for Shropshire Council."
    URL = "https://shropshire.gov.uk"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "SY8 1AA, Flat 1, 19 Bull Ring": {
            "postcode": "SY8 1AA",
            "address": "FLAT 1, 19 BULL RING",
        },
        "TF9 1AA, 7 St Marys Street": {
            "postcode": "TF9 1AA",
            "address": "7 ST MARYS STREET",
        },
        "TF9 1AA, by UPRN": {"postcode": "TF9 1AA", "uprn": "100070017973"},
        "SY1 2BY, single address": {"postcode": "SY1 2BY"},
    }

    PARAMS = (
        postcode(),
        street_address("address", optional=True),
        replace(uprn(), required=False),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your postcode and, if it has several properties, part of "
            "your address as listed at "
            "https://bins.shropshire.gov.uk/recycling-rubbish/property-search "
            "(e.g. '7 ST MARYS STREET'), or your UPRN. A wrong or ambiguous "
            "address lists the matching ones."
        ),
    }

    retrieve = bins_portal_retriever(
        "https://bins.shropshire.gov.uk/api", council_id="32"
    )
    parse = parsers.JsonParser("activeServices")
    preprocess = ExplodeList(upcoming_dates, into="date")
    transform = JsonTransformer(
        date_key="date",
        type_key="serviceName",
        type_value_map={
            "General Waste Collection": wt.GENERAL_WASTE,
            "Recycling Collection": wt.RECYCLABLES,
            "Garden Waste Collection": wt.GARDEN_WASTE,
        },
    )
