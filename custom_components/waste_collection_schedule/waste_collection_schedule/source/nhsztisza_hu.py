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
The lists are undated documents of the provider. Where its news announced a
new day that a list does not show yet, the news is followed (``_DAY_CHANGES``).

The expected bulky waste day printed beside the table is read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    district,
    house_number,
    municipality,
    street,
)
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import HuStreetTable as tables
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_SELECTOR_URL = (
    "https://www.nhsztisza.hu/new/szolgaltatasaink/szelektiv-hulladekgyujtes/"
)

# "Hulladéknaptár 2027. (PDF) — Tiszafüred-Örvény",
# "Hulladéknaptár Egyek-Telekháza 2026. (PDF)".
_CALENDAR_LINK = re.compile(r"hulladéknaptár.*?(20\d\d)", re.IGNORECASE)
_NOT_A_NAME = re.compile(r"hulladéknaptár|20\d\d\.?|\(PDF\)|[—–]", re.IGNORECASE)

# "Ürítési nap változás 2027.01.01-től", news of the provider:
# https://www.nhsztisza.hu/new/hirek/uritesi-nap-valtozas-2027-01-01-tol-nagyivan-szihalom-kunhegyes-fegyvernek-tiszacsege/
# Only what neither the calendars nor the street lists show; the streets are
# written as the lists print them ("Balmazújvárosi útfél" is on none).
_DAY_CHANGES = {
    "Tiszacsege": grid.DayChange(
        since=datetime.date(2027, 1, 1),
        old=1,
        new=0,
        streets=(
            "Barna",
            "Bartók Béla",
            "Báthori",
            "Csokonai",
            "Csurgó",
            "Erzsébet",
            "Ipar",
            "Kossuth",
            "Madách",
            "Pacsirta",
            "Petőfi",
            "Táncsics",
            "Vásártér",
            "Wesselényi",
            "Balmazújvárosi útfél",
        ),
    ),
    # (The list has these under no weekday, or already on Friday.)
    "Kunhegyes": grid.DayChange(
        since=datetime.date(2027, 1, 1),
        old=2,
        new=4,
        streets=("Nagy Sándor", "Füleki S.", "József A."),
    ),
}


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

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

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
        municipality(),
        district(optional=True),
        street(optional=True),
        house_number(optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed in the 'Településválasztó' selector "
            "on https://www.nhsztisza.hu (accents optional, e.g. 'Tiszaigar'). An "
            "outlying part with its own calendar is entered as the settlement, "
            "as its calendar link names it (e.g. 'Tiszafüred-Örvény', "
            "'Fegyvernek-Szapárfalu'). Leave 'District' empty unless your "
            "town's calendar has several rows, then enter the row's full name "
            "as printed (case and accents optional). Fegyvernek, Füzesabony, "
            "Kunhegyes and Tiszafüred: the collection route of your street, "
            "'I. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)' or "
            "'II. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)' (the street list is "
            "on the back of the calendar). Karcag, Kisújszállás and Túrkeve: "
            "your weekday district, e.g. 'Hétfői körzet'; the mixed waste day "
            "is taken from that weekday. In Karcag and Kisújszállás you can "
            "instead enter 'Street' as printed in the calendar's street list "
            "(e.g. Kisújszállás 'Apafi utca'), with 'House number' where the "
            "list splits the street (e.g. Karcag 'Nyár utca' 34). Where the "
            "calendar prints several mixed waste weekdays (e.g. Abádszalók, "
            "Tiszacsege, Füzesabony), enter 'Street' exactly as printed in the "
            "'Utcajegyzék' linked on your settlement page (e.g. Abádszalók "
            "'Ady Endre') to get the mixed waste dates. The lists are undated "
            "documents of the provider. From 2027 Fegyvernek's Monday streets "
            "are collected on Friday, as the calendar states. From 2027 the streets "
            "of Tiszacsege and Kunhegyes that the provider's news moves to Monday "
            "and Friday get those days."
            "\n\n"
            "The bulky waste day printed in the calendar is returned too. The "
            "provider prints it as the expected day." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.nhsztisza.hu oldal "
            "„Településválasztó” listájában szerepel (az ékezetek elhagyhatók), "
            "például „Tiszaigar”. Ha egy külső településrésznek saját naptára van, "
            "azt írd be településként, ahogy a naptár linkjén áll, például "
            "„Tiszafüred-Örvény” vagy „Fegyvernek-Szapárfalu”. A „Körzet” mezőt csak "
            "akkor töltsd ki, ha a településed naptárában több sor van: ekkor a sor "
            "teljes nevét írd be, ahogy a naptárban áll (a kis- és nagybetű, illetve "
            "az ékezet nem számít). Fegyvernek, Füzesabony, Kunhegyes és Tiszafüred: "
            "az utcád gyűjtőjárata, „I. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)” vagy "
            "„II. GYŰJTŐJÁRAT (utcajegyzék, a hátoldalon)”; az utcajegyzék a naptár "
            "hátoldalán van. Karcag, Kisújszállás és Túrkeve: a körzeted napja, "
            "például „Hétfői körzet”; a vegyes hulladék napja is ez. Karcagon és "
            "Kisújszálláson a körzet helyett az „Utca” mezőt is kitöltheted, úgy, "
            "ahogy a naptár utcajegyzékében áll (például Kisújszálláson „Apafi "
            "utca”), és ha a jegyzék megosztja az utcát, a „Házszám” mezőt is "
            "(például Karcagon „Nyár utca”, 34). Ahol a naptár a vegyes hulladékhoz "
            "több napot ír (például Abádszalók, Tiszacsege, Füzesabony), a dátumokhoz "
            "az „Utca” mezőt pontosan úgy töltsd ki, ahogy a településed oldalán lévő "
            "„Utcajegyzék” írja, például Abádszalókon „Ady Endre”. Ezeken a listákon "
            "nincs dátum. Fegyverneken a hétfői utcákból 2027-től pénteken "
            "szállítanak, ahogy a naptár írja. Tiszacsege és Kunhegyes azon "
            "utcáiban, amelyekről a szolgáltató híre ürítési nap változást ír, "
            "2027-től az új nap érvényes."
            "\n\n"
            "A naptárba nyomtatott lomtalanítási napot is megkapod. A szolgáltató "
            "ezt várható időpontként adja meg." + PROVIDER_FINDER["hu"]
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
    parse = bulky.WithBulkyDays(
        grid.GridCalendarParser(
            street="street",
            house_number="house_number",
            street_lists=tables.LIST_URL,
            day_changes=_DAY_CHANGES,
        )
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
