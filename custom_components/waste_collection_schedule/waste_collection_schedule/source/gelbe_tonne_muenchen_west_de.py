"""Gelbe Tonne München-West (RMG Rohstoffmanagement GmbH).

RMG empties the Gelbe Tonne in twelve Munich-West Stadtbezirke from January
2027 and publishes one calendar PDF per Stadtbezirk on a stable index page.
The file names carry the year and the Stadtbezirk number
(``Abfuhrkalender_2027_Gelbe_Tonne_06_Sendling.pdf``), so ``yearly_links``
picks every calendar of the configured Stadtbezirk from this year on and
``FanOutRetriever`` downloads each: when next year's PDF is linked beside this
year's, neither is lost.

Each PDF prints the dates per Abfuhrbezirk on page 1 and the streets per
Abfuhrbezirk on page 2; ``service.RmgAbfuhrkalender`` reads and validates both.
The street dropdown reads the same index page and PDF at config-flow time.
"""

from typing import ClassVar, final

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service.RmgAbfuhrkalender import (
    PARSER,
    RmgStreetCalendar,
    street_names,
)
from waste_collection_schedule.transformers import RowTransformer

_INDEX_URL = "https://www.rmg-gmbh.de/gelber-sack/stadt-muenchen-west"
_LABEL = "Gelbe Tonne"

# Stadtbezirk -> its number in the calendar file name.
_DISTRICTS: dict[str, str] = {
    "Allach-Untermenzing": "23",
    "Aubing-Lochhausen-Langwied": "22",
    "Feldmoching-Hasenbergl": "24",
    "Hadern": "20",
    "Laim": "25",
    "Moosach": "10",
    "Neuhausen-Nymphenburg": "09",
    "Pasing-Obermenzing": "21",
    "Schwanthalerhöhe": "08",
    "Sendling": "06",
    "Sendling-Westpark": "07",
    "Thalkirchen-Obersendling-Forstenried-Fürstenried-Solln": "19",
}


def _calendar_pattern(district=None, **_) -> str:
    number = lookups.resolve(_DISTRICTS, district or "", argument="district")
    return rf"/Abfuhrkalender_(20\d\d)_Gelbe_Tonne_{number}_[^/]*\.pdf$"


# The configured Stadtbezirk's calendars, from this year on (oldest first).
_CALENDARS = retrievers.Lookup(
    _INDEX_URL, pick=retrievers.yearly_links(_calendar_pattern)
)
_CALENDAR_PDF = retrievers.Request(lambda url, *_, **__: url)


@final
class Source(BaseSource):
    TITLE = "Gelbe Tonne München-West"
    DESCRIPTION = (
        "Gelbe Tonne Abfuhrtermine für die Stadtbezirke München-West "
        "(RMG Rohstoffmanagement GmbH)."
    )
    URL = "https://www.rmg-gmbh.de"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@mhelff"]

    WASTE_TYPES: ClassVar[list] = [wt.RECYCLABLES]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Allach-Untermenzing - Mannertstr.": {
            "district": "Allach-Untermenzing",
            "street": "Mannertstr.",
        },
        # A range printed on its own line below the street name.
        "Allach-Untermenzing - Nikolaus-Rüdinger-Str. (Nr. 17, 19–43)": {
            "district": "Allach-Untermenzing",
            "street": "Nikolaus-Rüdinger-Str. (Nr. 17, 19–43)",
        },
        # The holiday footnote below the dates must not be read as dates.
        "Sendling - Aberlestr.": {"district": "Sendling", "street": "Aberlestr."},
        # A single-street Abfuhrbezirk, printed on its heading line.
        "Pasing-Obermenzing - Menzinger Str.": {
            "district": "Pasing-Obermenzing",
            "street": "Menzinger Str.",
        },
        # The last street before the footer, in the middle-dot list layout.
        "Neuhausen-Nymphenburg - Zuccalistr.": {
            "district": "Neuhausen-Nymphenburg",
            "street": "Zuccalistr.",
        },
        # A range wrapped onto the next line of its column.
        "Laim - Westendstr. (Nr. 170 bis 272)": {
            "district": "Laim",
            "street": "Westendstr. (Nr. 170 bis 272)",
        },
        # Printed with an "fl" ligature, typed with plain letters.
        "Pasing-Obermenzing - Kaflerstraße": {
            "district": "Pasing-Obermenzing",
            "street": "Kaflerstraße",
        },
    }

    PARAMS = (
        cascading_select(
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
        ),
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[str]:
        """Stadtbezirke, then the street index of the Stadtbezirk's calendar.

        Issues the same declared requests as ``retrieve`` over a throwaway
        session (this runs at config-flow time, before a Source exists).
        """
        if field == "district":
            return sorted(_DISTRICTS)
        district = selections.get("district")
        if field != "street" or district not in _DISTRICTS:
            return []
        walker = retrievers.detached_source({"district": district})
        urls = _CALENDARS(walker)
        return street_names(PARSER(_CALENDAR_PDF(walker, urls[0], urls)))

    retrieve = retrievers.FanOutRetriever(
        prepare=_CALENDARS,
        targets=lambda source, urls: urls,
        fetch=_CALENDAR_PDF,
    )
    # Next year's calendar is optional; this year's must parse.
    parse = parsers.EachResponse(
        PARSER, then=RmgStreetCalendar(label=_LABEL), skip_failures_from=1
    )
    transform = RowTransformer(type_value_map={_LABEL: wt.RECYCLABLES})
