"""Nationalparkstadt Waldeck (Landkreis Waldeck-Frankenberg, Hessen, Germany).

The town's "Müllabfuhrkalender" runs on the ActiveCity CMS (``city_info``):
the calendar page embeds the district list (``var cities = [...]``) and, once
a district is chosen via ``?city_id=``, that district's street list
(``var streets = [...]``) as inline JavaScript arrays of ``{label, value}``
pairs. The iCal export ``m_calendar_ical.cfm`` takes the region, year,
district id and street id and needs no session or cookie.

The config flow therefore offers the district (Ortsteil) and then the street
as dropdowns and stores their ids; fetching is a plain per-year GET of the
iCal export.
"""

import re
from typing import ClassVar, final

from waste_collection_schedule import field_terms, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import SourceArgumentExceptionMultiple
from waste_collection_schedule.retrievers import Request, detached_source
from waste_collection_schedule.service.ICS import IcsFeedsParser, IcsSessionRetriever
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.waldeck-stadt.de"
_REGION_ID = "83"
_CALENDAR_PAGE = (
    f"{_BASE_URL}/Buergerservice/Muellbeseitigung/Muellkalender.htm/Abfuhrkalender"
)
_ICS_URL = f"{_BASE_URL}/city_info/display/ical/m_calendar_ical.cfm"

# One ``{'label': "Netze", 'value': "7"}`` entry of an inline JS list.
_JS_ITEM = re.compile(
    r"""['"]label['"]\s*:\s*"(?P<label>[^"]*)"\s*,\s*['"]value['"]\s*:\s*"(?P<value>\d+)\""""
)

# The calendar page: without a district it still embeds the district list,
# with one (``city_id``) it also embeds that district's streets.
_DISTRICTS_PAGE = Request(
    _CALENDAR_PAGE,
    params={"az": "all", "city_id": "0", "street_id": "0"},
)
_STREETS_PAGE = Request(
    _CALENDAR_PAGE,
    params=lambda district_id, *_, **__: {
        "az": "all",
        "city_id": district_id,
        "street_id": "0",
    },
)


def _js_list(html: str, name: str) -> list[tuple[str, str]]:
    """``(label, value)`` pairs of the inline ``var <name> = [...]`` list."""
    match = re.search(rf"var\s+{name}\s*=\s*\[(.*?)\]\s*;", html, re.DOTALL)
    if not match:
        return []
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in _JS_ITEM.finditer(match.group(1)):
        label = " ".join(item.group("label").split())
        value = item.group("value")
        if label and value != "0" and value not in seen:
            seen.add(value)
            pairs.append((label, value))
    return pairs


@final
class Source(BaseSource):
    TITLE = "Stadt Waldeck"
    DESCRIPTION = "Source for the waste collection calendar of Nationalparkstadt Waldeck, Hessen, Germany."
    URL = _BASE_URL
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@moell1987"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.HAZARDOUS,
        wt.OTHER,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Sachsenhausen, Ahornstraße": {"ortsteil": "10", "strasse": "12055"},
        "Waldeck, Abelauf": {"ortsteil": "1", "strasse": "12117"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown district": {"ortsteil": "999999", "strasse": "999999"},
    }

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Select your district (Ortsteil), then your street from the list "
            "that loads for that district."
        ),
        "de": (
            "Wählen Sie Ihren Ortsteil und anschließend Ihre Straße aus der "
            "Liste, die für diesen Ortsteil geladen wird."
        ),
    }

    PARAMS = (
        cascading_select(
            ("ortsteil", field_terms.DISTRICT),
            ("strasse", field_terms.STREET),
        ),
    )

    retrieve = IcsSessionRetriever(
        feed_url=_ICS_URL,
        feed_params=lambda ortsteil, year, strasse="0", **_: {
            "region_id": _REGION_ID,
            "year": year,
            "city_id": ortsteil,
            "street_id": strasse or "0",
        },
        # The export answers an unknown district/street id with HTTP 404.
        argument="strasse",
        argument_message="Stadt Waldeck does not know this district and street.",
    )

    parse = IcsFeedsParser(parsers.IcsParser())

    transform = ICSTransformer(
        type_value_map={
            "Restmüll": wt.GENERAL_WASTE,
            "Biomüll": wt.ORGANIC,
            "Papiermüll": wt.PAPER,
            "Gelbe Tonne": wt.RECYCLABLES,
            "Sondermüll": wt.HAZARDOUS,
            "Altreifen": wt.OTHER,
        },
    )

    @classmethod
    def get_choices(
        cls, field: str, selections: dict[str, str]
    ) -> list[tuple[str, str]]:
        """District and street lists for the cascading form, as (name, id)."""
        walker = detached_source()
        if field == "ortsteil":
            return sorted(
                _js_list(_DISTRICTS_PAGE(walker).text, "cities"),
                key=lambda pair: pair[0].casefold(),
            )
        if field == "strasse":
            district_id = selections.get("ortsteil")
            if not district_id:
                return []
            return _js_list(_STREETS_PAGE(walker, district_id).text, "streets")
        return []

    def _raise_empty(self) -> None:
        raise SourceArgumentExceptionMultiple(
            ("ortsteil", "strasse"),
            "No collections were found for this district and street.",
        )
