"""ZALAISPA Regionális Hulladékgazdálkodási és Környezetvédelmi Nonprofit Zrt. (western Hungary: Zala county and nearby).

The collection schedule page lists every settlement in one table: the first
cell names the calendar ("Alsóújlak hulladékszállítási naptár 2026"), the
second links its PDF. The settlement and the year are read from that name; the
PDF file names follow no fixed pattern, so the link in the row is used. Next
year's rows are picked up as soon as they are listed.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
The settlement pages linked from the first cell repeat the table as HTML, but
the PDF is the document the shared reader already understands. Zalaszentgrót
prints two districts (I. / II.), chosen with the optional ``district``
parameter. Hévíz, Balatongyörök and Vonyarcvashegy print the mixed waste days
by date range, some ranges with several weekdays; every weekday listed is read
as a collection day (the PDFs print no further explanation). The last two also
print a service period for holiday home owners (1 April to 30 September),
which is not applied.

Keszthely's calendar describes the rounds in words ("páratlan hét csütörtök")
with a street list instead of a month table. It is rejected with an argument
error.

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
from waste_collection_schedule.exceptions import Localized, SourceArgumentException
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import STREETS_IN_CALENDAR, StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = (
    "https://www.zalaispa.hu/informaciok/telepulesi-hulladekok-szallitasi-rendje"
)
# "Alsóújlak hulladékszállítási naptár 2026"
_CALENDAR_NAME = re.compile(
    r"^(.+?)\s+hulladékszállítási\s+naptár\s+(20\d\d)\b", re.IGNORECASE
)
# Calendars without a month table: rules in words and a street list.
_RULE_TEXTS = {"keszthely"}


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendar PDFs: one table row per settlement and year."""
    wanted = params.get("municipality")
    if lookups.normalize_loose(wanted) in _RULE_TEXTS:
        raise SourceArgumentException(
            "municipality",
            Localized(
                f"The calendar of {wanted} gives the collection days as rules by "
                "street instead of a month table; it is not supported.",
                hu=f"A(z) „{wanted}” naptára utcánkénti szabályokkal adja meg a napokat, "
                "ezért nem használható.",
            ),
        )
    found: dict[str, dict[int, str]] = {}
    for row in parsers.HtmlParser("table tr")(response):
        anchors = row.select("a[href]")
        name = next(
            (
                match
                for anchor in anchors
                if (match := _CALENDAR_NAME.search(anchor.get_text(" ", strip=True)))
            ),
            None,
        )
        pdf = next(
            (
                str(anchor["href"])
                for anchor in anchors
                if str(anchor["href"]).lower().split("?")[0].endswith(".pdf")
            ),
            None,
        )
        if name and pdf:
            url = urljoin(str(response.url), pdf)
            found.setdefault(name[1].strip(), {}).setdefault(int(name[2]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, wanted)


@final
class Source(BaseSource):
    TITLE = (
        "ZALAISPA Regionális Hulladékgazdálkodási és Környezetvédelmi Nonprofit Zrt."
    )
    DESCRIPTION = (
        "Source for ZALAISPA Regionális Hulladékgazdálkodási és Környezetvédelmi Nonprofit Zrt. waste calendars: settlements around "
        "Zalaszentgrót, Hévíz and Keszthely in Zala county and around Rum, "
        "Hungary."
    )
    URL = "https://www.zalaispa.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Alsóújlak": {"municipality": "Alsóújlak"},
        "Döbröce": {"municipality": "dobroce"},
        "Hévíz": {"municipality": "Hévíz"},
        "Zalaszentgrót II.": {"municipality": "Zalaszentgrót", "district": "II."},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Zalaszentgrót without district": {"municipality": "Zalaszentgrót"},
        "Keszthely (rules, no table)": {"municipality": "Keszthely"},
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
            "Zalaszentgrót": {"district": STREETS_IN_CALENDAR},
            ("Balatongyörök", "Vonyarcvashegy"): {
                "confirm": {
                    "en": (
                        "The calendar gives the mixed waste days by season. Every listed "
                        "day is shown, even if it only applies to holiday-home owners."
                    ),
                    "hu": (
                        "A naptár évszakonként adja meg a vegyes hulladék napjait. Minden "
                        "felsorolt nap megjelenik, akkor is, ha csak a "
                        "nyaralótulajdonosokra vonatkozik."
                    ),
                }
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://www.zalaispa.hu/informaciok/telepulesi-hulladekok-szallitasi-rendje "
            "(accents optional, e.g. 'Alsóújlak'). Leave 'District' empty unless "
            "your town's calendar has several districts (Zalaszentgrót: 'I.' or "
            "'II.', by the street list on the calendar). Hévíz, Balatongyörök and "
            "Vonyarcvashegy list mixed waste days by season; every weekday listed "
            "is included, also outside the service period that the last two "
            "print for holiday home owners (April to September). Keszthely "
            "publishes its schedule as rules with a street list and is not "
            "supported."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://www.zalaispa.hu/informaciok/telepulesi-hulladekok-szallitasi-rendje "
            "oldalon szerepel (az ékezetek elhagyhatók), például „Alsóújlak”. A "
            "„Körzet” mezőt csak akkor töltsd ki, ha a településed naptárában több "
            "körzet van (Zalaszentgrót: „I.” vagy „II.”, a naptárban lévő utcajegyzék "
            "szerint). Hévíz, Balatongyörök és Vonyarcvashegy évszakonként adja meg a "
            "vegyes hulladék napjait. A forrás minden felsorolt napot megjelenít, "
            "azon az időszakon kívül is, amelyet az utóbbi kettő a "
            "nyaralótulajdonosoknak ad meg (áprilistól szeptemberig). Keszthelyt a "
            "forrás nem kezeli, mert ott a rend szabályokból és utcajegyzékből áll."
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
