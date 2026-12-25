"""NHSZ Szolnok Közszolgáltató Nonprofit Kft. (Szolnok, Hungary).

NHSZ Szolnok serves Szolnok and about 30 settlements around it in
Jász-Nagykun-Szolnok and Pest county. The home page has a settlement selector
(``<select class="selectCity">``); choosing a settlement posts its name back
(``city_input``) and the page returned carries that settlement's menu, which
links its calendars with the year in the link text: "Szelektív hulladékgyűjtés
ütemterv 2027" (older ones per half-year: "ütemterv 2025 2. félév"). The
selector is read first, so a misspelt settlement is answered with the list
rather than with Szolnok's calendar, the site's default. Calendars are read
from the current year on, so next year's is picked up as soon as it is linked.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Some towns print one row per part of town or collection route and need the
``district`` parameter, the full row name as printed: Szolnok
("Településrész"), Szajol, Martfű, Mezőtúr, Újszász, Rákóczifalva, Tószeg and
Abony (the weekday row). In Mezőtúr the selective and the green-waste routes
differ and both names are given, separated by ";".
Most villages have no green-waste round, and Tiszabő no door-to-door selective
collection either. Tószeg's green-waste dates are not returned (both rows are
labelled as the first route).

Where the calendar gives several mixed-waste weekdays and lists the streets of
each (for example Kengyel, Farmos, Újszász, Rákóczifalva or Tószeg), the
optional ``street`` parameter, the name as printed in that list, adds that
street's mixed-waste dates. Where the town has district rows, ``district`` is
needed as well. In Abony each mixed-waste date is currently listed twice.

The provider's former name was NHSZ Zounok; nhszzounok.hu is an outdated copy
of this site.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality, street
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://nhszszolnok.hu/"

# "Szelektív hulladékgyűjtés ütemterv 2027", "... ütemterv 2025 2. félév".
_CALENDAR_LINK = re.compile(r"ütemterv\s+(20\d\d)", re.IGNORECASE)


def _settlement(response: Any, *_keys: Any, **params: Any) -> str:
    """The settlement as the selector spells it (the value the site expects)."""
    names = {
        str(option["value"]): str(option["value"])
        for option in parsers.HtmlParser("select.selectCity option[value]")(response)
        if option["value"]
    }
    if not names:
        raise ValueError(f"no settlement selector on {response.url}")
    return lookups.resolve(
        names,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _calendars(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The chosen settlement's calendars from this year on (else the newest)."""
    by_year: dict[int, dict[str, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        text = anchor.get_text(" ", strip=True)
        match = _CALENDAR_LINK.search(text)
        if not match or ".pdf" not in str(anchor["href"]).lower():
            continue
        url = urljoin(str(response.url), str(anchor["href"]))
        by_year.setdefault(int(match[1]), {}).setdefault(url, text)
    if not by_year:
        raise ValueError(f"no waste calendar linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    # A year has one calendar, or two half-year calendars ("1. félév", "2. félév").
    return [
        url
        for year in years
        for url, _text in sorted(by_year[year].items(), key=lambda link: link[1])
    ]


@final
class Source(BaseSource):
    TITLE = "NHSZ Szolnok Közszolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for NHSZ Szolnok Közszolgáltató Nonprofit Kft. waste calendars: "
        "Szolnok and the settlements around it in Jász-Nagykun-Szolnok and "
        "Pest county, Hungary."
    )
    URL = "https://nhszszolnok.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Szolnok Széchenyi városrész": {
            "municipality": "Szolnok",
            "district": "Széchenyi városrész",
        },
        "Zagyvarékas": {"municipality": "zagyvarekas"},
        "Csataszög": {"municipality": "Csataszög"},
        "Kengyel Béke út": {"municipality": "kengyel", "street": "Béke út"},
        "Rákóczifalva I. járat, Alma út": {
            "municipality": "Rákóczifalva",
            "district": "I. Gyűjtőjárat (utcajegyzék, a hátoldalon)",
            "street": "Alma út",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Jászberény"},
        "Unknown street": {"municipality": "Kengyel", "street": "Nincsilyen utca"},
    }

    PARAMS = (
        municipality(),
        district(optional=True),
        street(optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed in the settlement selector on "
            "https://nhszszolnok.hu (accents optional, e.g. 'Zagyvarékas'). "
            "Leave 'District' empty unless your town's calendar has several "
            "rows, then enter the row's full name as printed (case and accents "
            "optional). Szolnok: the part of town of your street, e.g. "
            "'Széchenyi városrész' (the street finder on the site names it). "
            "Szajol: 'Szajol' or 'Alamand dűlő'. Martfű: e.g. "
            "'Óváros (utcajegyzék, a hátoldalon)'. Újszász: e.g. "
            "'I. Gyűjtőjárat - Hétfő (utcajegyzék a hátoldalon)'. Mezőtúr: the "
            "selective and the green-waste route separated by ';', e.g. "
            "'II. Gyűjtőjárat (utcajegyzék, a hátoldalon); "
            "I. Zöldjárat (utcajegyzék, a hátoldalon)'. Rákóczifalva: e.g. "
            "'I. Gyűjtőjárat (utcajegyzék, a hátoldalon)'. Tószeg: e.g. "
            "'I. Gyűjtőjárat (utcajegyzék a hátoldalon)'. Abony: the weekday "
            "of your street, e.g. 'HÉTFŐ'. If the name is missing or wrong, "
            "the error lists the valid ones. Where the mixed waste day depends "
            "on the street, enter the street as printed in the calendar's "
            "street list (e.g. 'Béke út' in Kengyel, 'Alma út' in "
            "Rákóczifalva) to add the mixed waste dates; where the town has "
            "district rows, give 'District' too. Tószeg's green waste dates "
            "are not returned."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(_HOME_URL, pick=_settlement),
            retrievers.Lookup(
                _HOME_URL,
                method="POST",
                data=lambda settlement, **_: {"city_input": settlement},
                pick=_calendars,
            ),
        ),
        targets=lambda source, context: context[1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    parse = grid.GridCalendarParser(street="street")
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
