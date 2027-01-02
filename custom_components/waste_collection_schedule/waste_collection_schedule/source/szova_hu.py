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
parameter. Its mixed waste day depends on the street: the calendar refers to a
list published apart ("kommunális szállítási napok" on the contracts page),
read for the optional ``street`` (with ``house_number`` where the list splits
it). The list gives the one weekly day; the extra days of households that
contracted two or three collections a week are not returned.

Szombathely's bulky waste days are in a list of streets linked on the site's
bulky waste page, read for the ``street`` by
:mod:`~waste_collection_schedule.service.HuBulkyPages`; the other streets and
the two villages are collected on request.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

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
from waste_collection_schedule.service import HuBulkyPages as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = (
    "https://szova.hu/HULLADeKGAZDaLKODaSI_IGAZGAToSaG/"
    "Hulladekgazdalkodasi_tevekenysegek.html"
)
# The page with the list of Szombathely's mixed waste days by street.
_LIST_PAGE = "https://szova.hu/HULLADeKGAZDaLKODaSI_IGAZGAToSaG/Szerzodeskotes.html"
_LIST_URL = r"utcankkenti[^/]*\.pdf"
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


def _street_list(response: Any, *_keys: Any, **_params: Any) -> str | None:
    """The linked list of mixed waste days by street, ``None`` if there is none."""
    for anchor in parsers.HtmlParser("a[href]")(response):
        if re.search(_LIST_URL, str(anchor["href"]), re.IGNORECASE):
            return urljoin(str(response.url), str(anchor["href"]))
    return None


def _wants_list(*_keys: Any, **params: Any) -> bool:
    town = lookups.normalize_loose(str(params.get("municipality") or ""))
    return bool(params.get("street")) and town == "szombathely"


@final
class Source(BaseSource):
    TITLE = "SZOVA Szombathelyi Nonprofit Zrt."
    DESCRIPTION = (
        "Source for SZOVA Szombathelyi Nonprofit Zrt. waste calendars: Szombathely, "
        "Táplánszentkereszt and Vasszécseny in western Hungary."
    )
    URL = "https://szova.hu"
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
        "Vasszécseny": {"municipality": "vasszecseny"},
        "Szombathely 3. körzet": {
            "municipality": "Szombathely",
            "district": "3. körzet",
        },
        "Szombathely, street split by house number": {
            "municipality": "Szombathely",
            "district": "3. körzet",
            "street": "Hadnagy utca",
            "house_number": "64",
        },
        "Szombathely, street with a bulky waste day": {
            "municipality": "Szombathely",
            "district": "3. körzet",
            "street": "Batthyány tér",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Szombathely without district": {"municipality": "Szombathely"},
    }

    PARAMS = (
        municipality(),
        district(optional=True),
        street(optional=True),
        house_number(optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement: 'Szombathely', 'Táplánszentkereszt' or "
            "'Vasszécseny' (accents optional). For Szombathely also enter your "
            "district in full in 'District', from '1. körzet' to '9. körzet'; "
            "the streets of each district are listed on the last pages of the "
            "Szombathely calendar linked on https://szova.hu. For the mixed "
            "waste days of Szombathely also enter your street in 'Street' (e.g. "
            "'Acél utca'), and your number in 'House number' where the street is "
            "split by it; without a street only recycling and garden waste are "
            "returned. Extra days of contracts with two or three collections a "
            "week are not included. A Szombathely street on the provider's "
            "list of street bulky waste collections also gets its day (give "
            "'House number' where the list names houses); the other streets and "
            "the villages are collected on request." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Írd be a települést: „Szombathely”, „Táplánszentkereszt” vagy "
            "„Vasszécseny” (az ékezetek elhagyhatók). Szombathelynél a „Körzet” "
            "mezőbe a körzeted teljes nevét is írd be, „1. körzet” és „9. körzet” "
            "között. A körzetek utcáit a https://szova.hu oldalon lévő szombathelyi "
            "naptár utolsó oldalai sorolják fel. A szombathelyi vegyes hulladék "
            "dátumaihoz az „Utca” mezőbe az utcádat is írd be (például „Acél "
            "utca”), a „Házszám” mezőbe pedig a házszámot, ha az utca aszerint "
            "oszlik meg; utca nélkül csak a szelektív és a zöldhulladék jelenik "
            "meg. A heti két-három ürítésre szóló szerződések pótnapjai nem "
            "szerepelnek. Ha a szombathelyi utcád rajta van a közterületi "
            "lomtalanítás listáján, a napja is megjelenik (ahol a lista "
            "házszámokat ír, add meg a házszámot is); a többi utcában és a két "
            "községben bejelentésre viszik el a lomot." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.Together(
        retrievers.FanOutRetriever(
            prepare=retrievers.Chain(
                retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
                retrievers.Lookup(_LIST_PAGE, when=_wants_list, pick=_street_list),
            ),
            targets=lambda source, found: [*found[0], *filter(None, found[1:])],
            fetch=retrievers.Request(lambda url, found, **_: url),
        ),
        bulky.SZOVA_LIST,
    )
    parse = bulky.WithBulkyPages(
        grid.GridCalendarParser(
            street="street", house_number="house_number", street_lists=_LIST_URL
        ),
        is_bulky=bulky.is_szova_list,
        days=bulky.szova_days,
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
