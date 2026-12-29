"""SZOVA Szombathelyi Vagyonhasznosító és Városgazdálkodási Nonprofit Zrt. (Szombathely, Hungary).

The waste management page links one calendar per settlement and year, each
link named by the settlement ("Szombathely", "Táplánszentkereszt",
"Vasszécseny"). The year is in the file name
(``9763_Vasszecseny_Hulladeknaptar2027_A4injket(3).pdf``); the rest of the
name changes with every upload, and a calendar may be linked more than once.
The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Szombathely prints a block per district ("1. körzet" to "9. körzet", the
streets of each listed on the following pages), chosen with the ``district``
parameter. Its mixed waste day depends on the street and is left out.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import STREETS_IN_CALENDAR, StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = (
    "https://szova.hu/HULLADeKGAZDaLKODaSI_IGAZGAToSaG/"
    "Hulladekgazdalkodasi_tevekenysegek.html"
)
_YEAR = re.compile(r"Hulladeknaptar[_\s-]*(20\d\d)[^/]*\.pdf$", re.IGNORECASE)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: links named by the settlement, year in the file."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        year = _YEAR.search(str(anchor["href"]))
        name = anchor.get_text(" ", strip=True)
        if year and name:
            url = urljoin(str(response.url), str(anchor["href"]))
            # The first link of a year is the one the page announces.
            found.setdefault(name, {}).setdefault(int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, params.get("municipality"))


@final
class Source(BaseSource):
    TITLE = "SZOVA Szombathelyi Vagyonhasznosító és Városgazdálkodási Nonprofit Zrt."
    DESCRIPTION = (
        "Source for SZOVA Szombathelyi Vagyonhasznosító és Városgazdálkodási Nonprofit Zrt. waste calendars: Szombathely, "
        "Táplánszentkereszt and Vasszécseny in western Hungary."
    )
    URL = "https://szova.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Vasszécseny": {"municipality": "vasszecseny"},
        "Szombathely 3. körzet": {
            "municipality": "Szombathely",
            "district": "3. körzet",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Szombathely without district": {"municipality": "Szombathely"},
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
            "Szombathely": {
                "district": STREETS_IN_CALENDAR,
                "confirm": {
                    "en": "The mixed waste dates are not shown for Szombathely.",
                    "hu": "Szombathelyen a vegyes hulladék dátumai nem jelennek meg.",
                },
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement: 'Szombathely', 'Táplánszentkereszt' or "
            "'Vasszécseny' (accents optional). For Szombathely also enter your "
            "district in full in 'District', from '1. körzet' to '9. körzet'; "
            "the streets of each district are listed on the last pages of the "
            "Szombathely calendar linked on https://szova.hu. Mixed waste "
            "days are not returned for Szombathely."
        ),
        "hu": (
            "Írd be a települést: „Szombathely”, „Táplánszentkereszt” vagy "
            "„Vasszécseny” (az ékezetek elhagyhatók). Szombathelynél a „Körzet” "
            "mezőbe a körzeted teljes nevét is írd be, „1. körzet” és „9. körzet” "
            "között. A körzetek utcáit a https://szova.hu oldalon lévő szombathelyi "
            "naptár utolsó oldalai sorolják fel. Szombathelynél a vegyes hulladék "
            "dátumai nem jelennek meg."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = grid.GridCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
