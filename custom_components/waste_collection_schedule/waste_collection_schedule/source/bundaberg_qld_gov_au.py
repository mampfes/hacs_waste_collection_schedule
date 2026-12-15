import calendar
import datetime
from typing import ClassVar, final

from waste_collection_schedule import parsers, recurrence, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, house_number, street
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.preprocessors import (
    Compose,
    RecurrenceExpander,
    Schedule,
)
from waste_collection_schedule.transformers import ICSTransformer

# The council's "Bin day finder" (linked from bundaberg.qld.gov.au) loads this
# CSV of every property with its waste weekday and recycling weekday + week.
DATA_URL = "https://d1lov8w2oe4z3m.cloudfront.net/bin-dates/data.csv"

_ADDRESS = "joined_property_address"
_WASTE_DAY = "Waste_Day"
_RECYCLING_DAY = "Recycling_Day"

# Guide date (Sunday) used to determine Week A vs B for fortnightly recycling;
# the same REFERENCE_DATE the council's bin day finder uses (js/config.js).
GUIDE_DATE = datetime.date(2020, 10, 18)

_WEEKDAYS = {name.upper(): index for index, name in enumerate(calendar.day_name)}


def _week_code(d: datetime.date) -> str:
    return "A" if ((d - GUIDE_DATE).days // 7) % 2 == 0 else "B"


def _norm(value: str) -> str:
    return " ".join(str(value).upper().split())


def _weekday(value: str) -> int:
    """``Thursday``, ``Monday (Gin Gin only)`` or ``Thursday Week B`` -> 3."""
    words = value.split()
    if not words or words[0].upper() not in _WEEKDAYS:
        raise ValueError(f"Unexpected collection day: {value!r}")
    return _WEEKDAYS[words[0].upper()]


def _pick_address(rows, source):
    """The CSV row of the address (the first match when no suburb is given).

    Addresses read ``10 Maynard ST AVENELL HEIGHTS``: number, street name,
    abbreviated street type, suburb.
    """
    params = source.params
    query = _norm(f"{params['street_number']} {params['street_name']}")
    matches = [row for row in rows if _norm(row[_ADDRESS]).startswith(query + " ")]
    if not matches:
        street_name = f" {_norm(params['street_name'])} "
        raise SourceArgumentNotFoundWithSuggestions(
            "street_name",
            query,
            sorted(
                {row[_ADDRESS] for row in rows if street_name in _norm(row[_ADDRESS])}
            )[:50],
        )
    suburb = _norm(params.get("suburb") or "")
    if suburb:
        in_suburb = [
            row for row in matches if _norm(row[_ADDRESS]).endswith(" " + suburb)
        ]
        if not in_suburb:
            raise SourceArgumentNotFoundWithSuggestions(
                "suburb", suburb, [row[_ADDRESS] for row in matches]
            )
        matches = in_suburb
    yield matches[0]


def _describe(row, source):
    recycling = row[_RECYCLING_DAY].strip()
    rec_week = recycling[-1:].upper()
    if rec_week not in ("A", "B"):
        raise ValueError(f"Unexpected recycling day: {recycling!r}")

    yield Schedule(
        "General Waste",
        recurrence.next_weekday(_weekday(row[_WASTE_DAY])),
        recurrence.WEEKLY,
        52,
    )

    start = recurrence.next_weekday(_weekday(recycling))
    if _week_code(start) != rec_week:
        start += recurrence.WEEKLY
    yield Schedule("Recycling", start, recurrence.FORTNIGHTLY, 26)


@final
class Source(BaseSource):
    TITLE = "Bundaberg Regional Council"
    DESCRIPTION = "Source for Bundaberg Regional Council, QLD, Australia."
    URL = "https://www.bundaberg.qld.gov.au"
    COUNTRY = "au"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]

    TEST_CASES: ClassVar[dict] = {
        "10 Maynard Street Avenell Heights": {
            "street_number": "10",
            "street_name": "Maynard",
            "suburb": "AVENELL HEIGHTS",
        },
        "1 Bourbong Street Bundaberg East": {
            "street_number": "1",
            "street_name": "Bourbong",
            "suburb": "BUNDABERG EAST",
        },
    }

    PARAMS = (
        house_number("street_number"),
        street("street_name"),
        city("suburb", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the street number and street name (without the street type, "
            "e.g. 'Maynard' for Maynard Street), and the suburb, e.g. "
            "'AVENELL HEIGHTS'. Without a suburb the first matching address is "
            "used. General waste is collected weekly and recycling fortnightly."
        ),
    }

    retrieve = retrievers.Request(DATA_URL)

    parse = parsers.CsvParser(require=[_ADDRESS, _WASTE_DAY, _RECYCLING_DAY])

    preprocess = Compose(_pick_address, RecurrenceExpander(_describe))

    transform = ICSTransformer(
        type_value_map={
            "General Waste": wt.GENERAL_WASTE,
            "Recycling": wt.RECYCLABLES,
        },
    )
