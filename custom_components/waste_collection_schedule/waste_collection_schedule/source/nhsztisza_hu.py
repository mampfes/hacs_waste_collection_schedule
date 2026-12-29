"""NHSZ Tisza Nonprofit Kft. (Tiszafüred, Hungary).

NHSZ Tisza serves about 40 settlements along Lake Tisza in
Jász-Nagykun-Szolnok, Heves and Hajdú-Bihar county. Every page of the site
carries a settlement selector (``<select class="dms-select">``) whose options
are the settlement pages, and a settlement page links its calendars with the
year in the link text: "Hulladéknaptár 2027. (PDF)". A page shared by a
settlement and its outlying part names each calendar ("Hulladéknaptár 2027.
(PDF) — Tiszafüred-Örvény", "Hulladéknaptár Egyek-Telekháza 2026. (PDF)");
the part is entered as the settlement, whether the selector lists it
(Egyek-Telekháza) or not (Tiszafüred-Örvény). Calendars are read from the
current year on, so next year's is picked up as soon as it is linked.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Towns with two collection routes (Fegyvernek, Füzesabony, Kunhegyes,
Tiszafüred: "I. GYŰJTŐJÁRAT" / "II. GYŰJTŐJÁRAT") or a row per weekday district
(Karcag, Kisújszállás, Túrkeve: "Hétfői körzet") need the ``district``
parameter: the full row name as the calendar prints it, e.g.
"II. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)".

In Karcag, Kisújszállás and Túrkeve the mixed-waste day is the weekday in the
district name. Karcag and Kisújszállás also list the streets of each district,
so ``street`` (as printed) can be entered instead of ``district``; where the
list splits a street by house number (Karcag "Nyár utca"), ``house_number`` is
needed too. Túrkeve needs ``district``.

In the route towns and others whose calendar prints several weekdays, the day
is read from the street list the settlement page links ("Utcajegyzék a
kommunális hulladék begyűjtéséhez", read by
:mod:`~waste_collection_schedule.service.HuStreetTable`): it is fetched with
the calendars when ``street`` is given, and serves only the settlement it is
headed with, not its outlying parts. A street gets the dates only where its
listed weekday is one the calendar prints, or where the calendar's mixed line
says that weekday's collection is now on another (Fegyvernek 2027: "a hétfői
gyűjtést, pénteken végezzük", so the Monday streets get Fridays). A street typed
with its type also finds a listed name without one ("Ady Endre utca" the entry
"Ady Endre"), and a name typed without it the only entry of that name; where two
listed streets share the name, type it as printed.
The lists are undated documents of the provider.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select, house_number
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import HuStreetTable as tables
from waste_collection_schedule.step_hints import (
    HOUSE_NUMBER_IF_SPLIT,
    STREETS_IN_CALENDAR,
    StepHints,
)
from waste_collection_schedule.transformers import ICSTransformer

_SELECTOR_URL = (
    "https://www.nhsztisza.hu/new/szolgaltatasaink/szelektiv-hulladekgyujtes/"
)

# "Hulladéknaptár 2027. (PDF) — Tiszafüred-Örvény",
# "Hulladéknaptár Egyek-Telekháza 2026. (PDF)".
_CALENDAR_LINK = re.compile(r"hulladéknaptár.*?(20\d\d)", re.IGNORECASE)
_NOT_A_NAME = re.compile(r"hulladéknaptár|20\d\d\.?|\(PDF\)|[—–]", re.IGNORECASE)


def _settlement_page(response: Any, *_keys: Any, **params: Any) -> str:
    """The settlement's page from the selector.

    An outlying part the selector does not list ("Tiszafüred-Örvény") is on
    the page of the settlement its name starts with.
    """
    pages = {
        option.get_text(" ", strip=True): str(option["value"])
        for option in parsers.HtmlParser("select.dms-select option[value]")(response)
        if str(option["value"]).startswith("http")
    }
    if not pages:
        raise ValueError(f"no settlement selector on {response.url}")
    wanted = lookups.normalize_loose(params.get("municipality") or "")
    parents = [
        name
        for name in pages
        if f"{wanted} ".startswith(f"{lookups.normalize_loose(name)} ")
    ]
    if not parents:
        raise SourceArgumentNotFoundWithSuggestions(
            "municipality", params.get("municipality"), sorted(pages)
        )
    return pages[max(parents, key=len)]


def _street_lists(response: Any) -> list[str]:
    """The street lists the settlement page links."""
    urls = [
        urljoin(str(response.url), str(anchor["href"]))
        for anchor in parsers.HtmlParser("a[href]")(response)
        if anchor.get_text(" ", strip=True).startswith("Utcajegyzék")
    ]
    return list(dict.fromkeys(u for u in urls if re.search(tables.LIST_URL, u, re.I)))


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars from this year on (else the newest year).

    With a street, the settlement page's street list follows them.
    """
    by_year: dict[int, dict[str, str]] = {}
    printed: dict[str, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        text = anchor.get_text(" ", strip=True)
        match = _CALENDAR_LINK.search(text)
        if not match or ".pdf" not in str(anchor["href"]).lower():
            continue
        label = " ".join(_NOT_A_NAME.sub(" ", text).split())
        name = lookups.normalize_loose(label)
        printed.setdefault(name, label)
        url = urljoin(str(response.url), str(anchor["href"]))
        by_year.setdefault(int(match[1]), {}).setdefault(name, url)
    if not by_year:
        raise ValueError(f"no waste calendar linked on {response.url}")

    # A page shared with an outlying part names each calendar; a year with a
    # single calendar covers the whole page.
    wanted = lookups.normalize_loose(params.get("municipality") or "")
    known = wanted in printed or not any(name.startswith(wanted) for name in printed)
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    urls = []
    for year in years:
        links = by_year[year]
        if wanted in links:
            urls.append(links[wanted])
        elif len(links) == 1 and known:
            urls.extend(links.values())
        else:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipality",
                params.get("municipality"),
                sorted(label for label in printed.values() if label),
            )
    if params.get("street"):
        urls.extend(_street_lists(response))
    return urls


@final
class Source(BaseSource):
    TITLE = "NHSZ Tisza Nonprofit Kft."
    DESCRIPTION = (
        "Source for NHSZ Tisza Nonprofit Kft. (Tiszafüred) waste calendars: "
        "settlements around Lake Tisza in Jász-Nagykun-Szolnok, Heves and "
        "Hajdú-Bihar county, Hungary."
    )
    URL = "https://www.nhsztisza.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Tiszaigar": {"municipality": "Tiszaigar"},
        "Újszentmargita": {"municipality": "ujszentmargita"},
        "Tiszaszentimre-Újszentgyörgy": {
            "municipality": "Tiszaszentimre-Újszentgyörgy"
        },
        "Tiszafüred II. gyűjtőjárat": {
            "municipality": "Tiszafüred",
            "district": "II. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)",
        },
        "Karcag Szerdai körzet": {
            "municipality": "Karcag",
            "district": "Szerdai körzet",
        },
        "Abádszalók street": {"municipality": "Abádszalók", "street": "Aba út"},
        "Fegyvernek Monday street": {
            "municipality": "Fegyvernek",
            "district": "I. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)",
            "street": "Fő út",
        },
        "Karcag street and house number": {
            "municipality": "Karcag",
            "street": "Nyár utca",
            "house_number": "34",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Tiszafüred without district": {"municipality": "Tiszafüred"},
        "Abádszalók unknown street": {
            "municipality": "Abádszalók",
            "street": "Nincsilyen utca",
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
        ),
        house_number(optional=True),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        places={
            ("Füzesabony", "Kunhegyes", "Tiszafüred"): {
                "district": STREETS_IN_CALENDAR
            },
            "Fegyvernek": {
                "district": STREETS_IN_CALENDAR,
                "confirm": {
                    "en": (
                        "The Monday streets are collected on Friday from 2027, as the "
                        "calendar states."
                    ),
                    "hu": (
                        "Azokból az utcákból, ahonnan eddig hétfőn vitték a vegyes "
                        "hulladékot, 2027-től pénteken viszik, ahogy a naptár írja."
                    ),
                },
            },
            ("Karcag", "Kisújszállás"): {
                "district": {
                    "en": (
                        "Your district is named after the weekday of your mixed waste."
                    ),
                    "hu": (
                        "A körzeted neve az a nap, amelyiken a vegyes hulladékot viszik nálad."
                    ),
                },
                "street": {
                    "en": "The district is enough here, so you can leave this empty.",
                    "hu": "Itt elég a körzet, ezt üresen hagyhatod.",
                },
            },
        },
        municipality={
            "en": (
                "Choose your settlement. Some outlying parts have entries of their "
                "own, e.g. 'Tiszafüred-Örvény' or 'Fegyvernek-Szapárfalu'. If the "
                "collection days differ by district or street, the next step asks "
                "for yours."
            ),
            "hu": (
                "Válaszd ki a településedet. Néhány külső településrész külön "
                "szerepel, például „Tiszafüred-Örvény” vagy "
                "„Fegyvernek-Szapárfalu”. Ha a gyűjtési napok körzetenként vagy "
                "utcánként eltérnek, a következő lépésben azt is kiválaszthatod."
            ),
        },
        confirm=HOUSE_NUMBER_IF_SPLIT,
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed in the 'Településválasztó' selector on "
            "https://www.nhsztisza.hu (accents optional, e.g. 'Tiszaigar'). An "
            "outlying part with its own calendar is entered as the settlement, as "
            "its calendar link names it (e.g. 'Tiszafüred-Örvény', "
            "'Fegyvernek-Szapárfalu').\n\n"
            "Leave 'District' empty unless your town's calendar has several rows, "
            "then enter the row's full name as printed (case and accents optional).\n\n"
            "- Fegyvernek, Füzesabony, Kunhegyes and Tiszafüred: the collection "
            "route of your street, 'I. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)' or "
            "'II. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)' (the street list is on "
            "the back of the calendar).\n"
            "- Karcag, Kisújszállás and Túrkeve: your weekday district, e.g. "
            "'Hétfői körzet'; the mixed waste day is taken from that weekday.\n\n"
            "In Karcag and Kisújszállás you can instead enter 'Street' as printed "
            "in the calendar's street list (e.g. Kisújszállás 'Apafi utca'), with "
            "'House number' where the list splits the street (e.g. Karcag 'Nyár "
            "utca' 34).\n\n"
            "Where the calendar prints several mixed waste weekdays (e.g. "
            "Abádszalók, Tiszacsege, Füzesabony), enter 'Street' exactly as printed "
            "in the 'Utcajegyzék' linked on your settlement page (e.g. Abádszalók "
            "'Ady Endre') to get the mixed waste dates. The lists are undated "
            "documents of the provider.\n\n"
            "From 2027 Fegyvernek's Monday streets are collected on Friday, as the "
            "calendar states."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.nhsztisza.hu oldal "
            "„Településválasztó” listájában szerepel (az ékezetek elhagyhatók), "
            "például „Tiszaigar”. Ha egy külső településrésznek saját naptára van, "
            "azt írd be településként, ahogy a naptár linkjén áll, például "
            "„Tiszafüred-Örvény” vagy „Fegyvernek-Szapárfalu”.\n\n"
            "A „Körzet” mezőt csak akkor töltsd ki, ha a településed naptárában "
            "több sor van: ekkor a sor teljes nevét írd be, ahogy a naptárban áll "
            "(a kis- és nagybetű, illetve az ékezet nem számít).\n\n"
            "- Fegyvernek, Füzesabony, Kunhegyes és Tiszafüred: az utcád "
            "gyűjtőjárata, „I. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)” vagy „II. "
            "GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)”; az utcajegyzék a naptár "
            "hátoldalán van.\n"
            "- Karcag, Kisújszállás és Túrkeve: a körzeted napja, például „Hétfői "
            "körzet”; a vegyes hulladék napja is ez.\n\n"
            "Karcagon és Kisújszálláson a körzet helyett az „Utca” mezőt is "
            "kitöltheted, úgy, ahogy a naptár utcajegyzékében áll (például "
            "Kisújszálláson „Apafi utca”), és ha a jegyzék megosztja az utcát, a "
            "„Házszám” mezőt is (például Karcagon „Nyár utca”, 34).\n\n"
            "Ahol a naptár a vegyes hulladékhoz több napot ír (például Abádszalók, "
            "Tiszacsege, Füzesabony), a dátumokhoz az „Utca” mezőt pontosan úgy "
            "töltsd ki, ahogy a településed oldalán lévő „Utcajegyzék” írja, "
            "például Abádszalókon „Ady Endre”. Ezeken a listákon nincs dátum.\n\n"
            "Fegyverneken a hétfői utcákból 2027-től pénteken szállítanak, ahogy a "
            "naptár írja."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(_SELECTOR_URL, pick=_settlement_page),
            retrievers.Lookup(lambda page, **_: page, pick=_calendars),
        ),
        targets=lambda source, context: context[1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    parse = grid.GridCalendarParser(
        street="street", house_number="house_number", street_lists=tables.LIST_URL
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
