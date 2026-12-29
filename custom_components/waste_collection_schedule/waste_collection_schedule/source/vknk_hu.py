"""Várpalotai Közszolgáltató Nonprofit Kft. (Várpalota, Hungary).

The calendar page lists every calendar as a download named
"8414_Olaszfalu_Hulladéknaptár2027" (the postcode prefix is not always
there): the settlement and the year are read from that name. The links are
opaque ``/download-attachment/<token>`` addresses redirecting to the PDF.
The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Várpalota's calendar has a row per part of town and needs the ``district``
parameter with the full printed name ("Inota városrész"). The row names state
the mixed waste day, which is returned except where it is two days
("Alsóváros városrész"). Where the mixed waste round runs on several weekdays
(Pétfürdő) it is left out.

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
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://vknk.hu/hulladeknaptar-szelektiv/"
# "8414_Olaszfalu_Hulladéknaptár2027", "Porva_Hulladéknaptár2026".
_CALENDAR_NAME = re.compile(
    r"^(?:\d{4}[_\s]+)?(.+?)[_\s]+Hullad[ée]knapt[áa]r[_\s]*(20\d\d)", re.IGNORECASE
)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars, by the name of each download."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a.attachment-link[href]")(response):
        named = _CALENDAR_NAME.match(
            str(anchor.get("title") or anchor.get_text(" ", strip=True)).strip()
        )
        if named:
            name = named[1].replace("_", " ").strip()
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(name, {}).setdefault(int(named[2]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, params.get("municipality"))


@final
class Source(BaseSource):
    TITLE = "Várpalotai Közszolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for Várpalotai Közszolgáltató Nonprofit Kft. waste calendars: "
        "Pétfürdő, Berhida and the other settlements around Várpalota in "
        "Veszprém and Fejér county, Hungary."
    )
    URL = "https://www.vknk.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Olaszfalu": {"municipality": "Olaszfalu"},
        "Ősi": {"municipality": "osi"},
        "Berhida": {"municipality": "Berhida"},
        "Várpalota Inota": {
            "municipality": "Várpalota",
            "district": "Inota városrész",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Várpalota without district": {"municipality": "Várpalota"},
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
            "Várpalota": {
                "confirm": {
                    "en": (
                        "The mixed waste dates are not shown for Alsóváros, because it has "
                        "two mixed waste days."
                    ),
                    "hu": (
                        "Alsóvárosban a vegyes hulladék dátumai nem jelennek meg, mert ott "
                        "két napon is viszik."
                    ),
                }
            },
            "Pétfürdő": {
                "confirm": {
                    "en": (
                        "The mixed waste dates are not shown for Pétfürdő, because it has "
                        "two mixed waste days."
                    ),
                    "hu": (
                        "Pétfürdőn a vegyes hulladék dátumai nem jelennek meg, mert ott két "
                        "napon is viszik."
                    ),
                }
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as named in the calendar list on "
            "https://vknk.hu/hulladeknaptar-szelektiv/ (accents optional, e.g. "
            "'Olaszfalu'). For Várpalota also enter 'District' with the full name "
            "of your part of town ('Alsóváros városrész', 'Inota városrész', "
            "'Kálvária városrész', 'Kismező városrész' or 'Loncsos városrész'); "
            "leave it empty elsewhere. No mixed waste dates are returned for "
            "Alsóváros and Pétfürdő, which have two mixed waste days."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://vknk.hu/hulladeknaptar-szelektiv/ oldal naptárlistájában "
            "szerepel (az ékezetek elhagyhatók), például „Olaszfalu”. Várpalotánál a "
            "„Körzet” mezőbe a városrészed teljes nevét is írd be: „Alsóváros "
            "városrész”, „Inota városrész”, „Kálvária városrész”, „Kismező városrész” "
            "vagy „Loncsos városrész”. Máshol hagyd üresen. Alsóvárosban és Pétfürdőn "
            "a vegyes hulladék dátumai nem jelennek meg, mert ott két vegyes "
            "hulladékos nap van."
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
