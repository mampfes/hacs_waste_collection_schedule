"""NHSZ Szolnok Közszolgáltató Nonprofit Kft. (Szolnok, Hungary).

NHSZ Szolnok serves Szolnok and about 30 settlements around it in
Jász-Nagykun-Szolnok and Pest county and, from 2027, 75 around Balassagyarmat,
Szécsény, Rétság and Szob (Nógrád and Pest county). The home page has a
settlement selector (its names are in the script variable ``NHSZ_PICKER``);
choosing a settlement posts its name back (``city_input``) and the page returned
carries that settlement's menu, which links its calendars with the year in the
link text: "Szelektív hulladékgyűjtés ütemterv 2027" (older ones per half-year:
"ütemterv 2025 2. félév") or "Hulladéknaptár 2027". The
selector is read first, so a misspelt settlement is answered with the list
rather than with Szolnok's calendar, the site's default. Calendars are read
from the current year on, so next year's is picked up as soon as it is linked.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Some towns print one row per part of town or collection route and need the
``district`` parameter, the full row name as printed: Szolnok
("Településrész"), Szajol, Martfű, Mezőtúr, Újszász, Rákóczifalva, Tószeg,
Balassagyarmat ("Észak", "Dél") and Abony (the weekday row). In Mezőtúr the selective and the green-waste routes
differ and both names are given, separated by ";".
Most villages have no green-waste round, and Tiszabő no door-to-door selective
collection either. Tószeg's green-waste dates are not returned (both rows are
labelled as the first route).

Where the calendar gives several mixed-waste weekdays and lists the streets of
each (for example Kengyel, Farmos, Szécsény, Balassagyarmat or Nagymaros), the
optional ``street`` parameter, the name as printed in that list, adds that
street's mixed-waste dates. Where the town has district rows, ``district`` is
needed as well.

Szolnok's calendar prints every weekday and lists no streets: there the day is
read from the provider's street finder ("Utcakereső", read by
:mod:`~waste_collection_schedule.service.HuStreetTable`), an undated list. With
a street, the one page of its initial letter is fetched. A street collected on
several days gets all of them; one the finder lists in parts with other days
gets none. ``district`` is still needed (the calendar's own rows).

The provider's former name was NHSZ Zounok; nhszzounok.hu is an outdated copy
of this site.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import json
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import STREETS_IN_CALENDAR, StepHints
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://nhszszolnok.hu/"
# The site's street finder ("Utcakereső"): one page per initial letter.
_SEARCH_URL = "https://nhszszolnok.hu/development/AJAX_szemet_query.php"
_STREET_LISTS = r"AJAX_szemet_query"

# The selector's settlements: ``window.NHSZ_PICKER={"cities":[{"n":"Abony",...``.
_SELECTOR = re.compile(r"NHSZ_PICKER\s*=\s*(?=\{)")

# "Szelektív hulladékgyűjtés ütemterv 2027", "... ütemterv 2025 2. félév",
# "Hulladéknaptár 2027".
_CALENDAR_LINK = re.compile(r"(?:ütemterv|hulladéknaptár)\s+(20\d\d)", re.IGNORECASE)


def _settlement(response: Any, *_keys: Any, **params: Any) -> str:
    """The settlement as the selector spells it (the value the site expects)."""
    match = _SELECTOR.search(response.text)
    if not match:
        raise ValueError(f"no settlement selector on {response.url}")
    cities = json.JSONDecoder().raw_decode(response.text, match.end())[0]["cities"]
    names = {str(city["n"]): str(city["n"]) for city in cities}
    return lookups.resolve(
        names,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _letter(street_name: object) -> str:
    """The finder's page a street is on: its initial without the accent."""
    initial = lookups.normalize_loose(str(street_name or ""))[:1].upper()
    return initial if initial.isascii() and initial.isalpha() else ""


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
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
    urls = [
        url
        for year in years
        for url, _text in sorted(by_year[year].items(), key=lambda link: link[1])
    ]
    # Szolnok's calendar prints every weekday; the finder has the street's.
    town = lookups.normalize_loose(params.get("municipality") or "")
    letter = _letter(params.get("street"))
    if town == "szolnok" and letter:
        urls.append(f"{_SEARCH_URL}?telepules=Szolnok&type={letter}")
    return urls


@final
class Source(BaseSource):
    TITLE = "NHSZ Szolnok Közszolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for NHSZ Szolnok Nonprofit Kft. waste calendars: "
        "settlements around Szolnok and Balassagyarmat in Jász-Nagykun-Szolnok, "
        "Nógrád and Pest county, Hungary."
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
        "Szolnok Sándor utca": {
            "municipality": "Szolnok",
            "district": "Széchenyi városrész",
            "street": "Sándor utca",
        },
        "Zagyvarékas": {"municipality": "zagyvarekas"},
        "Csataszög": {"municipality": "Csataszög"},
        "Kengyel Béke út": {"municipality": "kengyel", "street": "Béke út"},
        "Rákóczifalva I. járat, Alma út": {
            "municipality": "Rákóczifalva",
            "district": "I. Gyűjtőjárat (utcajegyzék, a hátoldalon)",
            "street": "Alma út",
        },
        "Szécsény Béke u.": {"municipality": "Szécsény", "street": "Béke u."},
        "Balassagyarmat Észak, Hunyadi u. emeletes házak": {
            "municipality": "Balassagyarmat",
            "district": "Észak",
            "street": "Hunyadi u. emeletes házak",
        },
        "Szanda": {"municipality": "Szanda"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Jászberény"},
        "Unknown street": {"municipality": "Kengyel", "street": "Nincsilyen utca"},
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
            "Szolnok": {
                "district": {
                    "en": (
                        "The street finder on https://nhszszolnok.hu names the part of town "
                        "of your street."
                    ),
                    "hu": (
                        "Az utcád városrészét a https://nhszszolnok.hu utcakeresője mutatja "
                        "meg."
                    ),
                }
            },
            "Abony": {
                "district": {
                    "en": "Choose the weekday of your street.",
                    "hu": "Azt a napot válaszd, amelyik az utcádhoz tartozik.",
                }
            },
            ("Martfű", "Újszász", "Mezőtúr", "Rákóczifalva"): {
                "district": STREETS_IN_CALENDAR
            },
            "Tószeg": {
                "district": STREETS_IN_CALENDAR,
                "confirm": {
                    "en": "The garden waste dates are not shown for Tószeg.",
                    "hu": "Tószegen a zöldhulladék dátumai nem jelennek meg.",
                },
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed in the settlement selector on "
            "https://nhszszolnok.hu (accents optional, e.g. 'Zagyvarékas').\n\n"
            "Leave 'District' empty unless your town's calendar has several rows, "
            "then enter the row's full name as printed (case and accents optional).\n\n"
            "- Szolnok: the part of town of your street, e.g. 'Széchenyi városrész' "
            "(the street finder on the site names it).\n"
            "- Szajol: 'Szajol' or 'Alamand dűlő'.\n"
            "- Martfű: e.g. 'Óváros (utcajegyzék, a hátoldalon)'.\n"
            "- Újszász: e.g. 'I. Gyűjtőjárat - Hétfő (utcajegyzék a hátoldalon)'.\n"
            "- Mezőtúr: the selective and the green-waste route separated by ';', "
            "e.g. 'II. Gyűjtőjárat (utcajegyzék, a hátoldalon); I. Zöldjárat "
            "(utcajegyzék, a hátoldalon)'.\n"
            "- Rákóczifalva: e.g. 'I. Gyűjtőjárat (utcajegyzék, a hátoldalon)'.\n"
            "- Tószeg: e.g. 'I. Gyűjtőjárat (utcajegyzék a hátoldalon)'.\n"
            "- Balassagyarmat: 'Észak' or 'Dél'.\n"
            "- Abony: the weekday of your street, e.g. 'HÉTFŐ'.\n\n"
            "If the name is missing or wrong, the error lists the valid ones.\n\n"
            "Where the mixed waste day depends on the street, enter the street as "
            "printed in the calendar's street list (e.g. 'Béke út' in Kengyel, "
            "'Béke u.' in Szécsény, 'Alma út' in Rákóczifalva) to add the mixed "
            "waste dates; where the town has district rows, give 'District' too.\n\n"
            "Szolnok: enter 'Street' as the 'Utcakereső' on the site prints it "
            "(e.g. 'Sándor utca'; an undated list).\n\n"
            "Tószeg's green waste dates are not returned."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://nhszszolnok.hu oldal "
            "településválasztójában szerepel (az ékezetek elhagyhatók), például "
            "„Zagyvarékas”.\n\n"
            "A „Körzet” mezőt csak akkor töltsd ki, ha a településed naptárában "
            "több sor van: ekkor a sor teljes nevét írd be, ahogy a naptárban áll "
            "(a kis- és nagybetű, illetve az ékezet nem számít).\n\n"
            "- Szolnok: az utcád városrésze, például „Széchenyi városrész” (az "
            "oldal utcakeresője megmutatja).\n"
            "- Szajol: „Szajol” vagy „Alamand dűlő”.\n"
            "- Martfű: például „Óváros (utcajegyzék, a hátoldalon)”.\n"
            "- Újszász: például „I. Gyűjtőjárat - Hétfő (utcajegyzék a "
            "hátoldalon)”.\n"
            "- Mezőtúr: a szelektív és a zöldhulladék járata pontosvesszővel "
            "elválasztva, például „II. Gyűjtőjárat (utcajegyzék, a hátoldalon); I. "
            "Zöldjárat (utcajegyzék, a hátoldalon)”.\n"
            "- Rákóczifalva: például „I. Gyűjtőjárat (utcajegyzék, a hátoldalon)”.\n"
            "- Tószeg: például „I. Gyűjtőjárat (utcajegyzék a hátoldalon)”.\n"
            "- Balassagyarmat: „Észak” vagy „Dél”.\n"
            "- Abony: az utcád napja, például „HÉTFŐ”.\n\n"
            "Ha a név hiányzik vagy hibás, a hibaüzenet felsorolja a jókat.\n\n"
            "Ahol a vegyes hulladék napja utcánként más, a dátumokhoz add meg az "
            "utcát is, úgy, ahogy a naptár utcajegyzékében áll (például Kengyelen "
            "„Béke út”, Szécsényben „Béke u.”, Rákóczifalván „Alma út”); ha a "
            "településen körzetek is vannak, a „Körzet” is kell.\n\n"
            "Szolnokon az „Utca” mezőt úgy töltsd ki, ahogy az oldal „Utcakereső” "
            "része írja, például „Sándor utca” (ezen a listán nincs dátum).\n\n"
            "Tószegen a zöldhulladék dátumai nem jelennek meg."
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
    parse = grid.GridCalendarParser(street="street", street_lists=_STREET_LISTS)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
