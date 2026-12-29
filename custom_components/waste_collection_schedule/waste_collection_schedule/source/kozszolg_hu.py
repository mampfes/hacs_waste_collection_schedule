"""KÖZSZOLG Pápai Köztisztasági és Szolgáltató Nonprofit Kft. (Pápa, Hungary).

The collection page shows the calendars as embedded PDF frames without any
caption, so the settlement, the town district and the year are read from the
file name: ``8571_Bakonykoppany_Hulladeknaptar2026.pdf``,
``8511_Papa_Borsosgyor_Hulladeknaptar2026.pdf``. The file names carry no
accents; the names are matched ignoring accents. The calendars are
MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Pápa's outer districts (Borsosgyőr, Kéttornyúlak, Tapolcafő) have a calendar
each, chosen with the ``district`` parameter. The calendar of the town itself
prints the weeks of the collections ("5-9, 19-23"), the day depending on the
street; it is rejected rather than returned.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import (
    Localized,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://www.kozszolg.hu/index.php/hulladekgyujtes-szallitas"
# "8500_Papa_Hulladeknaptar2026v2.pdf", "8511_Papa_Borsosgyor_Hulladeknaptar2026.pdf".
_FILE_NAME = re.compile(
    r"/(?:\d{4}_)?([^/_]+)(?:_([^/]+?))?_Hulladeknaptar(20\d\d)[^/]*\.pdf$",
    re.IGNORECASE,
)
# The file names have no accents.
_ACCENTED = {
    "Bakonykoppany": "Bakonykoppány",
    "Bakonyszucs": "Bakonyszücs",
    "Borsosgyor": "Borsosgyőr",
    "Kettornyulak": "Kéttornyúlak",
    "Papa": "Pápa",
    "Tapolcafo": "Tapolcafő",
}


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The calendars of the settlement (or of the town district), by file name."""
    found: dict[str, dict[str, dict[int, str]]] = {}
    for frame in parsers.HtmlParser("iframe[src], a[href]")(response):
        address = str(frame.get("src") or frame.get("href"))
        named = _FILE_NAME.search(address)
        if named:
            town = _ACCENTED.get(named[1], named[1])
            part = (named[2] or "").replace("_", " ")
            part = _ACCENTED.get(part, part)
            url = urljoin(str(response.url), address)
            years = found.setdefault(town, {}).setdefault(part, {})
            years.setdefault(int(named[3]), url)
    if not found:
        raise ValueError(f"no waste calendar embedded on {response.url}")
    parts = lookups.resolve(
        found,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )
    districts = {name: years for name, years in parts.items() if name}
    if not districts:
        return grid.current_calendars({"": parts[""]}, "", argument="municipality")
    if not params.get("district"):
        raise SourceArgumentRequiredWithSuggestions(
            "district",
            Localized(
                "only the outer districts have a calendar with dates (in the town "
                "itself the collection day depends on the street)",
                hu="Dátumos naptára csak a külső városrészeknek van, a városban a nap "
                "utcánként eltér.",
            ),
            sorted(districts),
        )
    return grid.current_calendars(districts, params["district"], argument="district")


@final
class Source(BaseSource):
    TITLE = "KÖZSZOLG Pápai Köztisztasági és Szolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for KÖZSZOLG Pápai Köztisztasági és Szolgáltató Nonprofit Kft. "
        "waste calendars: Bakonykoppány, Bakonyszücs and the outer districts "
        "of Pápa in Veszprém county, Hungary."
    )
    URL = "https://www.kozszolg.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Bakonykoppány": {"municipality": "Bakonykoppány"},
        "Bakonyszücs": {"municipality": "bakonyszucs"},
        "Pápa Borsosgyőr": {"municipality": "Pápa", "district": "Borsosgyőr"},
        "Pápa Kéttornyúlak": {"municipality": "Pápa", "district": "Kéttornyúlak"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Pápa without district": {"municipality": "Pápa"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        places={
            "Pápa": {
                "district": {
                    "en": (
                        "Only the outer districts have a calendar with dates, the town "
                        "itself has none."
                    ),
                    "hu": (
                        "Dátumos naptára csak a külső városrészeknek van, magának a "
                        "városnak nincs."
                    ),
                }
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement: 'Bakonykoppány', 'Bakonyszücs' or 'Pápa' "
            "(accents optional). For Pápa also enter the outer district in "
            "'District': 'Borsosgyőr', 'Kéttornyúlak' or 'Tapolcafő'. The town "
            "of Pápa itself is not supported: its calendar on "
            "https://www.kozszolg.hu/index.php/hulladekgyujtes-szallitas prints "
            "collection weeks, the day depending on the street."
        ),
        "hu": (
            "Írd be a települést: „Bakonykoppány”, „Bakonyszücs” vagy „Pápa” (az "
            "ékezetek elhagyhatók). Pápánál a „Körzet” mezőbe a külső városrészt is "
            "írd be: „Borsosgyőr”, „Kéttornyúlak” vagy „Tapolcafő”. Magát Pápa "
            "városát a forrás nem kezeli: a "
            "https://www.kozszolg.hu/index.php/hulladekgyujtes-szallitas oldalon lévő "
            "naptára csak heteket ad meg, a nap pedig utcánként más."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = grid.GridCalendarParser(district=None)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
