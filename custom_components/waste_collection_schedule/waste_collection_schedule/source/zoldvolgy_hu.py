"""ZV Zöld Völgy Nonprofit Kft. (Borsod-Abaúj-Zemplén county, Hungary).

The calendar page lists every settlement with a link per year:
"Abaújlak 2026 · 2027". The file name carries the year
(``..._Hulladeknaptar-2026.pdf``, ``Abaujlak-2027.pdf``). The calendars are
MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Where a row lists the days of several streets' rounds, it is dropped rather
than returned. Where the days depend on the street, entering the ``street`` (as
printed in the calendar's street list) adds them:

* Onga and Ózd have no dates without it; with it most streets have all three
  types (Ózd's mixed waste from 2027 only);
* Sajószentpéter, Putnok and Felsőzsolca have only garden waste without it, and
  gain mixed waste and recyclables;
* Gesztely has only recyclables without it, and gains mixed waste and, on some
  streets, garden waste;
* elsewhere (e.g. Hernádkak, Szendrő, Szikszó) it adds the mixed waste dates.

Edelény and Kazincbarcika need the street too and have dates from 2027 only:
their 2026 calendar names no year in its text and cannot be read. Most Edelény
streets get all three types; in Kazincbarcika about half do, and about a third
get nothing (the source then reports that the calendar cannot be read).

Nine settlements (Berente, Mucsony, Rudabánya ...) print the mixed-waste day
per housing zone ("társasházas övezet", "családi házas övezet"); they need
``district``, the zone as printed.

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

_CALENDARS_URL = "https://zoldvolgy.hu/hulladeknaptar/"
_YEAR = re.compile(r"(20\d\d)\.pdf$", re.IGNORECASE)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: "<p>Abaújlak <a>2026</a> · <a>2027</a></p>"."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("p > a[href]")(response):
        year = _YEAR.search(str(anchor["href"]))
        paragraph = anchor.find_parent("p")
        name = paragraph.find(string=True, recursive=False) if paragraph else None
        if year and name and name.strip():
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(name.strip(), {}).setdefault(int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, params.get("municipality"))


@final
class Source(BaseSource):
    TITLE = "ZV Zöld Völgy Nonprofit Kft."
    DESCRIPTION = (
        "Source for ZV Zöld Völgy Nonprofit Kft. waste calendars: settlements "
        "around Kazincbarcika, Ózd, Edelény and Szikszó in "
        "Borsod-Abaúj-Zemplén county, Hungary."
    )
    URL = "https://zoldvolgy.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Abaújlak": {"municipality": "Abaújlak"},
        "Zubogy": {"municipality": "zubogy"},
        "Szikszó": {"municipality": "Szikszó"},
        "Berente családi házas": {
            "municipality": "Berente",
            "district": "családi házas övezet",
        },
        "Hernádkak street": {
            "municipality": "Hernádkak",
            "street": "Jókai Mór utca",
        },
        "Onga street": {"municipality": "Onga", "street": "Hernád utca"},
        "Edelény street": {"municipality": "Edelény", "street": "Ady Endre út"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        places={
            ("Edelény", "Kazincbarcika"): {
                "confirm": {
                    "en": (
                        "There are dates from 2027 only, and for some streets only those of "
                        "some waste types."
                    ),
                    "hu": (
                        "Itt csak 2027-től vannak dátumok, és néhány utcánál csak egyes "
                        "hulladékfajtáké jelennek meg."
                    ),
                }
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://zoldvolgy.hu/hulladeknaptar/ (accents optional, e.g. "
            "'Abaújlak').\n\n"
            "Where the collection days depend on the street (e.g. Onga, Ózd, "
            "Putnok, Szikszó), also enter 'Street' as printed in the calendar's "
            "street list: it adds the mixed waste dates and in some towns the "
            "recyclables and garden waste dates.\n\n"
            "Edelény and Kazincbarcika need 'Street' and have dates from 2027 only; "
            "some streets, mostly in Kazincbarcika, get nothing or only some types.\n\n"
            "Where the calendar prints the mixed-waste day per housing zone (e.g. "
            "Berente, Mucsony, Rudabánya), also enter the zone as printed; leave it "
            "empty to be shown the zones on offer."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://zoldvolgy.hu/hulladeknaptar/ "
            "oldalon szerepel (az ékezetek elhagyhatók), például „Abaújlak”.\n\n"
            "Ahol a szállítás napja utcánként más (például Onga, Ózd, Putnok, "
            "Szikszó), töltsd ki az „Utca” mezőt is, úgy, ahogy a naptár "
            "utcajegyzékében áll. Ettől megjelennek a vegyes hulladék dátumai, "
            "néhány településen pedig a szelektív és a zöldhulladék dátumai is.\n\n"
            "Edelényben és Kazincbarcikán az „Utca” kötelező, és csak 2027-től "
            "vannak dátumok; néhány utcánál, főleg Kazincbarcikán, csak egyes "
            "hulladékfajták jelennek meg, vagy semmi.\n\n"
            "Ahol a naptár lakóövezetenként adja meg a vegyes hulladék napját "
            "(például Berente, Mucsony, Rudabánya), a „Körzet” mezőbe az övezetet "
            "is írd be, ahogy a naptárban áll; ha üresen hagyod, megkapod a "
            "választható övezeteket."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = grid.GridCalendarParser(street="street")
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
