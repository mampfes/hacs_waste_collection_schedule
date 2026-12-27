import re
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, recurrence
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    street_address,
    text_field,
)
from waste_collection_schedule.preprocessors import RecurrenceExpander, Schedule
from waste_collection_schedule.service.Pozi import (
    PoziAddressParser,
    PoziAddressRetriever,
    PoziDatasetProxyUrl,
)
from waste_collection_schedule.transformers import ICSTransformer

# The council moved its map from a self-hosted IntraMaps server to Pozi, which
# holds one feature per property. Garbage and Organic are weekly (a bare weekday
# name); Recycling is fortnightly with an explicit "next date". The only
# source-specific code is _describe, which tells the fields apart. A property
# without a service holds a "could not be found" text in every field.

DATASETS_API_URL = "https://bathurst.pozi.com/api/v1/public/maps/public/datasets"
WFS_TYPENAME = "Waste_Collections"

# Property field -> canonical waste type.
_TYPE_MAP = {
    "Garbage": wt.GENERAL_WASTE,
    "Organic": wt.ORGANIC,
    "Recycling": wt.RECYCLABLES,
}

# Fields whose value is a bare weekday name (weekly); every other mapped
# field is a fortnightly "next date".
_WEEKLY_FIELDS = {"Garbage", "Organic"}

# The Recycling value is free text such as "Thursday, 23 July 2026"; pull out
# just the date rather than parsing the whole string, in case the provider
# prefixes it with wording dateutil can't handle unaided (e.g. "next").
_DATE_RE = re.compile(r"(\d{1,2}\s+[A-Za-z]+\s+\d{4})")


def _describe(record, source):
    for field in _TYPE_MAP:
        text = str(record.get(field) or "").strip()

        if field in _WEEKLY_FIELDS:
            weekday = recurrence.weekday(text)
            if weekday is not None:
                yield Schedule(
                    field, recurrence.next_weekday(weekday), recurrence.WEEKLY, 26
                )
            continue

        match = _DATE_RE.search(text)
        if match:
            yield Schedule(
                field, date_parsers.auto(match.group(1)), recurrence.FORTNIGHTLY, 13
            )


@final
class Source(BaseSource):
    TITLE = "Bathurst Regional Council"
    DESCRIPTION = "Source for Bathurst Regional Council (NSW) waste collection."
    URL = (
        "https://www.bathurst.nsw.gov.au/Services/Waste-Recycling/"
        "Waste-Recycling-Calendar"
    )
    COUNTRY = "au"
    RAISE_ON_EMPTY = True

    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@Wolfieeewolf"]

    TEST_CASES: ClassVar[dict] = {
        "Howick Street": {"address": "230 Howick St", "suburb": "Bathurst"},
        "Keppel Street": {"address": "1 Keppel St", "suburb": "Bathurst"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "No collection day": {"address": "5 Culnane Place", "suburb": "Kelso"},
        "Unknown address": {"address": "999 Nowhere St", "suburb": "Bathurst"},
    }

    PARAMS = (
        street_address(),
        text_field("suburb", "Suburb"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street address and suburb "
            "(e.g. address '230 Howick St', suburb 'Bathurst'). "
            "Look up your address at "
            "https://www.bathurst.nsw.gov.au/Services/Waste-Recycling/"
            "Waste-Recycling-Calendar"
        ),
    }

    retrieve = PoziAddressRetriever(PoziDatasetProxyUrl(DATASETS_API_URL), WFS_TYPENAME)
    parse = PoziAddressParser()
    preprocess = RecurrenceExpander(_describe)

    transform = ICSTransformer(type_value_map=_TYPE_MAP)
