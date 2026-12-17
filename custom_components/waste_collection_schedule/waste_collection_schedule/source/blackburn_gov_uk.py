from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import uprn
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.transformers import ICSTransformer

# MyBins was retired in December 2026. The council now serves each property's
# calendar as an iCalendar download from the waste collection page, with one
# VEVENT series per bin, keyed by UPRN. The feed also carries a one-off
# "Download your bin collection calendar" reminder, which is not a collection
# and is dropped by the type map.

_ICS_URL = "https://blackburn.gov.uk/waste-collection-schedule/download"


def _has_events(response, source) -> bool:
    """True when the feed actually lists collections.

    An unknown UPRN answers 200 with a valid but empty VCALENDAR, so the status
    code cannot tell a typo from a property with no rounds scheduled.
    """
    return "BEGIN:VEVENT" in response.text


@final
class Source(BaseSource):
    TITLE = "Blackburn with Darwen Borough Council"
    DESCRIPTION = "Source for the waste collection calendar on blackburn.gov.uk, Blackburn with Darwen Borough Council, UK."
    URL = "https://blackburn.gov.uk/waste-collection-schedule"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Test_001": {"uprn": "10091617919"},
        "Test_002": {"uprn": "100010732130"},
        "Test_003": {"uprn": 100010729702},
        "Test_004": {"uprn": 100010751876},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown UPRN": {"uprn": "999999999999"},
    }

    PARAMS = (uprn(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Look up your UPRN at https://www.findmyaddress.co.uk/, or search "
            "your postcode on https://blackburn.gov.uk/waste-collection-schedule "
            "and copy the number from the 'Add to iCalendar' link."
        ),
    }

    retrieve = HttpGetRetriever(url=lambda uprn, **_: f"{_ICS_URL}/{uprn}")
    parse = parsers.ArgumentGuard(
        parsers.IcsParser(regex=r"^(\w+) bin\b", min_events=3),
        argument="uprn",
        matches=_has_events,
        hint="check the UPRN in the calendar download link matches the address.",
    )
    transform = ICSTransformer(
        type_value_map={
            "Burgundy": wt.GENERAL_WASTE,
            "Grey": wt.RECYCLABLES,
            "Blue": wt.PAPER,
            "Download your bin collection calendar": None,
        }
    )
