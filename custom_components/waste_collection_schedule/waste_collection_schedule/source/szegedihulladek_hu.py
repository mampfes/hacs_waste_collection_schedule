"""Szegedi Hulladékgazdálkodási Nonprofit Kft. (Szeged, Hungary).

The provider serves Szeged and about twenty settlements around it in
Csongrád-Csanád and Bács-Kiskun county. Its home page holds a calendar search
by postal code: one hidden link per postal code
(``<a class="waste-calendar-result" data-postal-code="6422">``) to that area's
calendar PDF. Neither the page nor the link names the settlement or the year,
so the calendar is chosen by postal code (Szeged alone has thirteen) and every
calendar linked for the code is read; the year comes from the PDF heading
("2026. évi hulladéknaptár – Tompa").

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Calendars with a row per district (Dóc: "belterület" / "külterület"; Szeged
quarters) need the ``district`` parameter with the full printed name. Where the
waste types, or the mixed waste lines, name the same area differently, give
every name, separated by ";". The error message lists the names. In 6725 write
the mixed waste area as "Vegyes: <name>" where its name is also a garden waste
area ("Móraváros Moszkvai krt; Vegyes: Móraváros").

Known gaps. Only the recyclables are returned in 6720, 6721, 6722, for the
panel and housing estate rows of 6723 and 6724 ("Panel, Felsőváros, Tarján,
Gedó", "Lakótelep", "Lakópark"), "Odessza" in 6726 and "külterület" in 6765.
Mixed waste on two or more weekdays is left out (also 6760, and "Külterület" in
6758 and 6762). The 6710 calendar prints the same garden days for August and
September (7, 21), which looks like a misprint; they are read as printed.

The calendars print no bulky waste day. Those of the settlements with an agreed
one are read from the provider's page by
:mod:`~waste_collection_schedule.service.SzegedBulky`.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, postcode
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import SzegedBulky as bulky
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://www.szegedihulladek.hu/"


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The calendar(s) linked for the postal code."""
    found: dict[str, list[str]] = {}
    for anchor in parsers.HtmlParser("a.waste-calendar-result[data-postal-code][href]")(
        response
    ):
        url = urljoin(str(response.url), str(anchor["href"]))
        urls = found.setdefault(str(anchor["data-postal-code"]).strip(), [])
        if url not in urls:
            urls.append(url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return lookups.resolve(found, params.get("postcode"), argument="postcode")


@final
class Source(BaseSource):
    TITLE = "Szegedi Hulladékgazd. Nonprofit Kft."
    DESCRIPTION = (
        "Source for Szegedi Hulladékgazd. Nonprofit Kft. waste calendars: Szeged and "
        "the settlements around it in Csongrád-Csanád and Bács-Kiskun county, "
        "Hungary."
    )
    URL = "https://www.szegedihulladek.hu"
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
        "6724 Kálvária-Rókus": {
            "postcode": "6724",
            "district": (
                "Kálvária – Rókus; "
                "Kálvária-Rókus- Párizsi krt-Londoni krt páratlan oldal"
            ),
        },
        "Tompa": {"postcode": "6422"},
        "Nagyér": {"postcode": 6917},
        "Dóc belterület": {"postcode": "6766", "district": "belterület"},
        "Szeged Móraváros": {
            "postcode": "6725",
            "district": "Móraváros Moszkvai krt; Vegyes: Móraváros",
        },
        "Röszke belterület": {"postcode": "6758", "district": "Belterület"},
        "Tápé": {"postcode": "6753", "district": "Tápé, Tápéi kiskertek"},
        "Csengele belterület": {"postcode": "6765", "district": "belterület"},
        "Szeged 6721": {"postcode": "6721"},
        "Szeged 6728 Baktó": {"postcode": "6728", "district": "Baktó"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Dóc without district": {"postcode": "6766"},
        "Unknown postal code": {"postcode": "1011"},
    }

    PARAMS = (postcode(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the four-digit postal code you would type into the "
            "'Hulladéknaptár' search on https://www.szegedihulladek.hu (e.g. "
            "'6422' for Tompa). Leave 'District' empty unless the calendar of "
            "your postal code has a row per district; the error message then "
            "lists the names. Choose or enter one of them as listed, e.g. 6758: "
            "'Belterület'. Where the mixed waste areas are not those of the "
            "other types, the list has them in pairs separated by ';' (6724: "
            "'Kálvária – Rókus; Kálvária-Rókus- Párizsi krt-Londoni krt "
            "páratlan oldal'). In 6725 write the "
            "mixed waste area as 'Vegyes: <name>' where a garden waste area has "
            "the same name, e.g. 'Móraváros Moszkvai krt; Vegyes: Móraváros'. "
            "Some areas get no mixed or garden waste dates because the calendar's "
            "days cannot be read for them. The bulky waste day is returned for the "
            "settlements that have one in the table on the provider's page for "
            "this year." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Azt a négyjegyű irányítószámot írd be, amelyet a "
            "https://www.szegedihulladek.hu oldal „Hulladéknaptár” keresőjébe is "
            "beírnál, például Tompánál „6422”. A „Körzet” mezőt csak akkor töltsd ki, "
            "ha az irányítószámod naptárában körzetenként külön sor van; a neveket "
            "ilyenkor a hibaüzenet sorolja fel. Válaszd ki vagy írd be valamelyiket "
            "úgy, ahogy a listában áll. Például 6758: „Belterület”. Ahol a vegyes "
            "hulladék körzetei mások, mint a többié, a lista pontosvesszővel "
            "elválasztott párokat ad (6724: „Kálvária – Rókus; Kálvária-Rókus- Párizsi "
            "krt-Londoni krt páratlan oldal”). A 6725-ös irányítószámnál a vegyes "
            "hulladék területe elé "
            "írd oda, hogy „Vegyes:”, ha egy zöldhulladékos területnek is ugyanaz a "
            "neve, például „Móraváros Moszkvai krt; Vegyes: Móraváros”. Néhány "
            "területnél a vegyes vagy a zöldhulladék dátumai nem jelennek meg, mert a "
            "napjaik nem olvashatók ki a naptárból. A lomtalanítási napot azokra a "
            "településekre kapod meg, amelyeknek a szolgáltató oldalán lévő "
            "táblázatban van erre az évre időpontja." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.Together(
        retrievers.FanOutRetriever(
            prepare=retrievers.Lookup(_HOME_URL, pick=_calendars),
            targets=lambda source, urls: urls,
            fetch=retrievers.Request(lambda url, urls, **_: url),
        ),
        bulky.PAGE,
    )
    parse = bulky.WithTable(grid.GridCalendarParser())
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            BULKY: wt.BULKY_WASTE,
        }
    )
