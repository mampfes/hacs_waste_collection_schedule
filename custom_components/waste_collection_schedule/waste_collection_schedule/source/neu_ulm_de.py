"""Neu-Ulm (neu-ulm.de).

The calendar page links one ICS file per district and year ("Abfuhrtermine
2027_Bezirk 5"), and next year's files appear while this year's are still
linked. ``yearly_links`` picks every file of the district from the current year
on and ``FanOutRetriever`` reads them all, so the remaining dates of December
and the new year's dates are both returned.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district
from waste_collection_schedule.transformers import ICSTransformer

_CALENDAR_PAGE = (
    "https://nu.neu-ulm.de/buerger-service/leben-in-neu-ulm/"
    "abfall-sauberkeit/abfallkalender"
)


def _district_name(link_text: str) -> str:
    """Read the district off a link: "Abfuhrtermine 2027_Bezirk 5" -> "Bezirk 5"."""
    return link_text.split("_", 1)[-1]


@final
class Source(BaseSource):
    TITLE = "Neu-Ulm"
    DESCRIPTION = "Source for Neu-Ulm."
    URL = _CALENDAR_PAGE
    COUNTRY = "de"
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Bezirk 1": {"region": "Bezirk 1"},
        "Bezirk 8": {"region": "Bezirk 8"},
    }

    PARAMS = (district("region", optional=False),)

    RAISE_ON_EMPTY = True

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _CALENDAR_PAGE,
            pick=retrievers.yearly_links(
                r"(20\d\d)_Bezirk-\d+\.ics",
                argument="region",
                link_name=_district_name,
            ),
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = parsers.EachResponse(parsers.IcsParser())
    transform = ICSTransformer(
        type_value_map={
            "Gelber Sack": wt.RECYCLABLES,
            # Named like this from the 2027 calendars on.
            "Gelbe Tonne": wt.RECYCLABLES,
            "Grüngut": wt.ORGANIC,
            "Rest- und Biomüll": [wt.GENERAL_WASTE, wt.ORGANIC],
            "Wertstoffhof geschlossen": None,
            # Typo in the 2027 calendar of Bezirk 2.
            "Werstoffhof geschlossen": None,
        },
        clean=lambda label: label.replace("Abfuhr ", "").strip(),
    )
