import datetime
from functools import lru_cache
from typing import ClassVar, final

from waste_collection_schedule import recurrence
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.preprocessors import (
    Compose,
    HolidayShift,
    RecurrenceExpander,
    Schedule,
)
from waste_collection_schedule.service.ArcGis import (
    HOUSE_ADDRESS_TYPES,
    ArcGisFeatureParser,
    ArcGisFeatureRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

# The City of Cedar Rapids publishes its collection day as an ArcGIS layer (the
# "Solid Waste Collections' Schedule" map embedded on the collection page). The
# city is divided into five sections, one per weekday, and a point-in-polygon
# query returns the section's "DayOfWeek". Garbage (GARBY), recycling (CURBY)
# and yard waste (YARDY) are all collected weekly on that day.
DAY_LAYER_URL = (
    "https://crgis.cedar-rapids.org/arcgisserver/rest/services/"
    "SolidWaste/Solid_Waste_Editing_Layers/MapServer/1"
)

GARBAGE = "Garbage"
RECYCLING = "Recycling"
YARD_WASTE = "Yard Waste"

WEEKS_AHEAD = 26

# Per the city's collection page there is no collection on these holidays when
# they fall on a weekday, and collection runs one day late from the holiday to
# the end of that week (Friday moves to Saturday). All other city-observed
# holidays (Martin Luther King Jr. Day, Presidents' Day, Good Friday,
# Independence Day, Veterans Day, ...) cause no delay.
_DELAYING_HOLIDAYS = (
    "New Year's Day",
    "Memorial Day",
    "Labor Day",
    "Thanksgiving",
    "Christmas Day",
)

# In winter, yard waste is collected on request only: routine YARDY collection
# stops in mid December and resumes the first Monday of March.
_WINTER_START = (12, 14)


def _describe(record, source):
    """The section's weekday -> one weekly schedule per cart."""
    weekday = recurrence.weekday(str(record.get("DayOfWeek") or ""))
    if weekday is None:
        return
    # Start from this week's occurrence, so a collection a holiday pushed to
    # later in the current week is still reported.
    start = recurrence.most_recent_weekday(weekday)
    for key in (GARBAGE, RECYCLING, YARD_WASTE):
        yield Schedule(key, start, recurrence.WEEKLY, WEEKS_AHEAD + 1)


@lru_cache(maxsize=8)
def _delaying_holidays(year: int) -> frozenset[datetime.date]:
    return frozenset(
        day
        for day, name in recurrence.us_federal_holidays(year, observed=False).items()
        if day.weekday() < 5 and any(holiday in name for holiday in _DELAYING_HOLIDAYS)
    )


def _adjust(collection_date: datetime.date, key: str, source) -> datetime.date | None:
    monday = collection_date - datetime.timedelta(days=collection_date.weekday())
    if key == YARD_WASTE and (
        monday.month < 3 or (monday.month, monday.day) >= _WINTER_START
    ):
        return None
    for offset in range(collection_date.weekday() + 1):
        day = monday + datetime.timedelta(days=offset)
        if day in _delaying_holidays(day.year):
            return collection_date + datetime.timedelta(days=1)
    return collection_date


@final
class Source(BaseSource):
    TITLE = "Cedar Rapids, IA"
    DESCRIPTION = (
        "Source for City of Cedar Rapids, Iowa garbage, recycling and yard waste "
        "collection."
    )
    URL = "https://www.cedar-rapids.org/residents/utilities/collection.php"
    COUNTRY = "us"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@jbone81"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "City Services Center (Monday)": {
            "address": "1201 6th St SW, Cedar Rapids, IA 52404"
        },
        "Ladd Library (Tuesday)": {
            "address": "3750 Williams Blvd SW, Cedar Rapids, IA 52404"
        },
        "Kennedy High School (Wednesday)": {
            "address": "4545 Wenig Rd NE, Cedar Rapids, IA 52402"
        },
        "Noelridge Park (Thursday)": {
            "address": "4900 Council St NE, Cedar Rapids, IA 52402"
        },
        "City Hall (Friday)": {"address": "101 1st St SE, Cedar Rapids, IA 52401"},
    }

    PARAMS = (street_address(),)

    WASTE_TYPES: ClassVar[list[wt.WasteType]] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your full street address including city and state (e.g. "
            "'101 1st St SE, Cedar Rapids, IA'). You can check your collection "
            "day on the map at "
            "https://www.cedar-rapids.org/residents/utilities/collection.php. "
            "Yard waste is collected on request only from mid December until "
            "the first Monday of March, so it is not listed for those weeks."
        ),
    }

    retrieve = ArcGisFeatureRetriever(
        DAY_LAYER_URL,
        address="address",
        out_fields="DayOfWeek",
        address_types=HOUSE_ADDRESS_TYPES,
    )
    parse = ArcGisFeatureParser()
    preprocess = Compose(
        RecurrenceExpander(_describe),
        HolidayShift(_adjust),
    )
    transform = ICSTransformer(
        type_value_map={
            GARBAGE: wt.GENERAL_WASTE,
            RECYCLING: wt.RECYCLABLES,
            YARD_WASTE: wt.GARDEN_WASTE,
        }
    )
