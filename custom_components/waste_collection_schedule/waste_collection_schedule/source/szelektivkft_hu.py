"""Szelektív Hulladékhasznosító és Környezetvédelmi Nonprofit Kft. (Hatvan, Hungary).

Szelektív serves about 180 settlements in Heves, Nógrád, Jász-Nagykun-Szolnok
and Pest county. The settlement list (``/telepulesek``) links one page per
settlement (``/telepules/<slug>``), and each settlement page links its waste
calendars as documents named in the link text: "Szirák – 2026. évi
hulladéknaptár", or two half-year calendars ("2025. I. félévi hulladéknaptár").
The document URLs (``/megtekintes/<id>``) carry no year, so the calendars are
picked by their link text, from the current year on (next year's calendar is
read as soon as it is linked).

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Towns split into districts or collection programmes (Bátonyterenye, Domony,
Heves, Jászberény, Mátraverebély, Pásztó, Salgótarján, Vizslás) need the ``district``
parameter with the full printed name. Where the mixed waste day depends on the
street, entering the ``street`` (as printed in the calendar's street list) adds
the mixed waste dates: Bátonyterenye, Heves and Salgótarján (``district`` is
needed as well), Lőrinci (no district), Tura (district and street are both needed),
Pásztó (``district``, plus ``street`` for mixed waste) and Hatvan (street only;
without it an error is returned, with it all three waste types).
Salgótarján's list has bare names without "utca" or "út".

Eger (street only, all three types; without it an error is returned): the
calendar's tables print all five weekday rounds together and later pages list
the streets by weekday. A street gets the family houses' selective and green
days of its weekday and the mixed waste day of the "Kommunális hulladék" list.
``district`` "társasházas" takes the selective days from the blocks of flats'
table and list instead (their green follows the family houses' list, as the
calendar says), "családi házas" the family houses'. Without it, a street the
flats' list has on another weekday gets no selective days. A street listed
under two weekdays, or only for a part, gets no days of that list: the calendar
does not say whether that is two collections a week or two stretches.

Jászapáti, Jászárokszállás, Jászkisér and Jászladány (REGIO-KOM) print several
mixed waste weekdays. With ``street`` the day is read from REGIO-KOM's
spreadsheet of routes (:mod:`~waste_collection_schedule.service.HuStreetTable`),
or from the calendar's own page of routes where it has one (Jászapáti and
Jászárokszállás 2027), which goes before the spreadsheet. A street listed for a
part or under two days gets no mixed waste. In Jászapáti and Jászárokszállás a
green cell such as "08-09" is two days: the first for the Monday and Tuesday
routes, the second for the others. Without a street only the Christmas tree
days of such a calendar are returned as green waste.

The bulky waste days come from the monthly posts of the news, by
:mod:`~waste_collection_schedule.service.SzelektivBulky`.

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
from waste_collection_schedule.choices import SuggestedChoices, suggested_select
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import HuStreetTable as tables
from waste_collection_schedule.service import SzelektivBulky as bulky
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_SETTLEMENTS_URL = "https://szelektivkft.hu/telepulesek"

# "Szirák – 2026. évi hulladéknaptár", "Szirák – 2025. II. félévi hulladéknaptár".
_CALENDAR_LINK = re.compile(
    r"(20\d\d)\.\s*(?:I{1,2}\.\s*)?(?:fél)?évi\s+hulladéknaptár", re.IGNORECASE
)


# REGIO-KOM's mixed waste routes by street, a sheet for each of its settlements.
_ROUTES_URL = (
    "https://regiokomkft.hu/dokumentumok/gyujtesi_napok/jaratok_utca_szerint.xlsx"
)
_ROUTE_TOWNS = (
    "Jászapáti",
    "Jászárokszállás",
    "Jászágó",
    "Visznek",
    "Pusztamonostor",
    "Jászdózsa",
    "Jászladány",
    "Jászalsószentgyörgy",
    "Jászkisér",
    "Jászszentandrás",
    "Jászivány",
)


def _calendar_links(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement page's calendars from this year on (else the newest year).

    With a street, REGIO-KOM's spreadsheet of routes follows them for the
    settlements it has a sheet of.
    """
    by_year: dict[int, list[tuple[int, str]]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _CALENDAR_LINK.search(anchor.get_text(" ", strip=True))
        if not match:
            continue
        url = urljoin(str(response.url), str(anchor["href"]))
        links = by_year.setdefault(int(match[1]), [])
        if all(url != known for _number, known in links):
            number = re.search(r"(\d+)/?$", url)
            links.append((int(number[1]) if number else 0, url))
    if not by_year:
        raise ValueError(f"no waste calendar linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    # A year has one calendar, or two half-year calendars.
    urls = [url for year in years for _number, url in sorted(by_year[year])]
    wanted = lookups.normalize_loose(params.get("municipality") or "")
    if params.get("street") and wanted in map(lookups.normalize_loose, _ROUTE_TOWNS):
        urls.append(_ROUTES_URL)
    return urls


@final
class Source(BaseSource):
    TITLE = "Szelektív Hulladékhasznosító Nonprofit Kft."
    DESCRIPTION = (
        "Source for Szelektív Hulladékhasznosító Nonprofit Kft. (Hatvan) waste "
        "calendars: settlements in Heves, Nógrád, Jász-Nagykun-Szolnok and Pest "
        "county, Hungary."
    )
    URL = "https://szelektivkft.hu"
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
        "Aldebrő": {"municipality": "Aldebro"},
        "Vizslás-Újlak": {"municipality": "Vizslás", "district": "Vizslás-Újlak"},
        "Szirák": {"municipality": "Szirák"},
        "Bátonyterenye Kisterenye": {
            "municipality": "Bátonyterenye",
            "district": "Kisterenye",
        },
        "Pásztó-Kelet, Ady Endre utca": {
            "municipality": "Pásztó",
            "district": "Pásztó; Pásztó-Kelet",
            "street": "Ady Endre utca",
        },
        "Eger street": {"municipality": "Eger", "street": "Blaskovics utca"},
        "Jászkisér street": {"municipality": "Jászkisér", "street": "Ág utca"},
        "Heves street": {
            "municipality": "Heves",
            "district": "SZ2; Z1",
            "street": "Holló u.",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Bátonyterenye without district": {"municipality": "Bátonyterenye"},
        "Heves unknown street": {
            "municipality": "Heves",
            "district": "SZ2; Z1",
            "street": "Nincsilyen utca",
        },
    }

    PARAMS = (
        suggested_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
        ),
    )
    # (Eger's street is asked for first, so its error never names the housing.)
    get_choices = SuggestedChoices(
        offers={"district": {"Eger": ("családi házas", "társasházas")}}
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your settlement and, where you are asked, your district and "
            "street from the lists. Choose '–' to leave one out: if that is your "
            "street, the mixed waste dates are missing.\n\n"
            "In YAML enter your settlement as listed on "
            "https://szelektivkft.hu/telepulesek "
            "(accents optional, e.g. 'Szirák'). Leave 'District' empty unless your "
            "town's calendar has several districts or programmes; then enter the "
            "full printed name (e.g. Bátonyterenye: 'Kisterenye' or 'Nagybátony, "
            "Maconka'; Vizslás: 'Vizslás' or 'Vizslás-Újlak'; Domony: "
            "'Domonyvölgy', which covers the whole village). Where each waste type "
            "has its own names, give one per type separated by ';' (Jászberény: "
            "'B. program; 3. program'; Heves: 'SZ1; Z1'). Where the mixed waste "
            "day depends on the street, also enter 'Street' as printed in the "
            "calendar's street list to add the mixed waste dates: Bátonyterenye, "
            "Heves, Pásztó and Salgótarján (with 'District'), Lőrinci, Tura (with "
            "'District'; nothing is returned without the street) and Hatvan "
            "(the street is required there). Pásztó needs one name per waste "
            "type, e.g. 'Pásztó; Pásztó-Kelet' or 'Pásztó; Pásztó-Nyugat', or "
            "'Mátrakeresztes, Hasznos'. In Salgótarján enter the bare name "
            "(e.g. 'Petőfi'). Eger needs 'Street' (e.g. 'Blaskovics utca'); "
            "enter 'District' 'társasházas' if you live in a block of flats "
            "(their green waste follows the family houses' list), or "
            "'családi házas' if you live in a family house: without it some "
            "streets get no selective waste dates. In "
            "Jászapáti, Jászárokszállás, Jászkisér and Jászladány enter "
            "'Street' to add the mixed waste dates (in Jászapáti and "
            "Jászárokszállás also the green waste days of your route). The bulky waste "
            "days announced in the news for this month and later are returned too "
            "(none for Hatvan, where they differ by district)." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Válaszd ki a listákból a településedet, és ahol kérdezi, a körzetedet és "
            "az utcádat is. A „–” kihagyja az adott lépést: ha az utcádat hagyod ki, "
            "a vegyes hulladék napjai nem jelennek meg.\n\n"
            "YAML-ben a települést úgy írd be, ahogy a "
            "https://szelektivkft.hu/telepulesek "
            "oldalon szerepel (az ékezetek elhagyhatók), például „Szirák”. A „Körzet” "
            "mezőt csak akkor töltsd ki, ha a településed naptárában több körzet vagy "
            "program van: ekkor a teljes nevet írd be, ahogy a naptárban áll. "
            "Bátonyterenye: „Kisterenye” vagy „Nagybátony, Maconka”. Vizslás: "
            "„Vizslás” vagy „Vizslás-Újlak”. Domony: „Domonyvölgy”, ez az egész "
            "falura érvényes. Ha hulladékfajtánként más a név, mindegyikhez adj meg "
            "egyet, pontosvesszővel elválasztva (Jászberény: „B. program; 3. "
            "program”, Heves: „SZ1; Z1”). Ahol a vegyes hulladék napja utcánként más, "
            "a dátumokhoz az „Utca” mezőt is töltsd ki, úgy, ahogy a naptár "
            "utcajegyzékében áll: Bátonyterenyén, Hevesen, Pásztón és Salgótarjánban "
            "(a „Körzet” mellett), Lőrinciben, Turán (a „Körzet” mellett; utca nélkül "
            "semmi sem jelenik meg) és Hatvanban (itt az utca kötelező). Pásztón "
            "hulladékfajtánként egy név kell: „Pásztó; Pásztó-Kelet”, „Pásztó; "
            "Pásztó-Nyugat” vagy „Mátrakeresztes, Hasznos”. Salgótarjánban az utcának "
            "csak a nevét írd be, például „Petőfi”. Egerben az „Utca” kötelező, "
            "például „Blaskovics utca”; ha társasházban laksz, írd a „Körzet” mezőbe: "
            "„társasházas” (a zöldhulladék napjai ekkor is a családi házak listája "
            "szerint alakulnak), ha családi házban, akkor azt, hogy „családi "
            "házas”: enélkül egyes utcáknál a szelektív hulladék napjai nem jelennek "
            "meg. Jászapátin, Jászárokszálláson, Jászkiséren és "
            "Jászladányban a vegyes hulladék dátumaihoz töltsd ki az „Utca” mezőt "
            "(Jászapátin és Jászárokszálláson a járatod zöldhulladékos napjai is így "
            "jelennek meg). A hírekben erre a hónapra és a későbbiekre meghirdetett "
            "lomtalanítási napokat is megkapod (Hatvanban nem, mert ott körzetenként "
            "eltér)." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.Together(
        retrievers.FanOutRetriever(
            prepare=retrievers.Chain(
                retrievers.Lookup(
                    _SETTLEMENTS_URL,
                    pick=lookups.link_pick("municipality", href=r"/telepules/"),
                ),
                retrievers.Lookup(lambda page, **_: page, pick=_calendar_links),
            ),
            targets=lambda source, context: context[1],
            fetch=retrievers.Request(lambda url, context, **_: url),
        ),
        bulky.NEWS,
    )
    parse = bulky.WithNews(
        grid.GridCalendarParser(street="street", street_lists=tables.SHEET_URL)
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            BULKY: wt.BULKY_WASTE,
        }
    )
