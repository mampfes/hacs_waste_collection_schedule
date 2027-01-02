"""Zalai Közszolgáltató Nonprofit Kft. (ZKN; Zala county and nearby, Hungary).

ZKN merged into ZALAISPA in 2026: the calendars of 2027 of its own settlements
are listed on ZALAISPA's page
(:mod:`~waste_collection_schedule.service.ZalaispaCalendars`), so both sites are
read. The settlements of the Lenti area are not there: from 2027 they are
covered by ``lentihuke_hu``.

On zkn.hu the "Hulladéknaptárak" article links one PDF per settlement, the settlement
name being the link text ("ALIBÁNFA"): ZKN's own settlements first, then the
Lenti area served by its subcontractor Lenti Hulladékkezelő Kft. The folder of
the files carries the two-digit year (``/images/telepules26/alibanfa.pdf``).

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Some calendars have rows for parts of the settlement and need the ``district``
parameter with the full printed names, separated by ";" where the waste types
name them differently: Bocfölde ("Normál utcákban" or "Szűk utcákban", the
narrow streets listed in the calendar), Csatár (the same two names, for the
mixed waste day), Sárhida ("Sárhida; Normál utcákban" or
"szűk utcák; Szűk utcákban"), Vasvár ("KELET" or "NYUGAT") and Lenti (also covered by
``lentihuke_hu``; no mixed waste dates, and "Városrészek" gets garden waste
only).

Vasvár's mixed-waste day depends on the street: with ``street`` (as printed in
the list on the back page; ``house_number`` where the two sides of the street
belong to different districts) those dates are added, and the list's side of
the street serves as ``district``. The days are those of family houses.

Zalaegerszeg's calendar has no month table: the days depend on the street,
listed in an appendix. With the ``street`` parameter (as printed there) the
mixed-waste dates are returned, the recyclables dates for most streets and the
garden waste dates for many; without it the town is rejected with an argument
error. The list gives the days of family houses, blocks of flats are collected
more often and are not covered.

1 January is left out when the calendar does not say what happens on that day.

The bulky waste days printed beside the table are read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    district,
    house_number,
    municipality,
    street,
)
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import ZalaispaCalendars as zalaispa
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak"
# "/images/telepules26/alibanfa.pdf": the calendars of 2026.
_CALENDAR = re.compile(r"/telepules(\d\d)/[^/]+\.pdf$", re.IGNORECASE)


def _zkn_calendars(response: Any) -> dict[str, dict[int, str]]:
    """The calendars of zkn.hu: "<a href=".../telepules26/x.pdf">NAME</a>"."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        year = _CALENDAR.search(str(anchor["href"]).split("?")[0])
        name = anchor.get_text(" ", strip=True)
        if year and name:
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(name.title(), {}).setdefault(2000 + int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return found


@final
class Source(BaseSource):
    TITLE = "ZKN Zalai Közszolg. Nonprofit Kft."
    DESCRIPTION = (
        "Source for ZKN Zalai Közszolg. Nonprofit Kft. waste calendars: settlements "
        "around Zalaegerszeg, Lenti, Zalalövő, Vasvár and Őriszentpéter in western "
        "Hungary."
    )
    URL = "https://www.zkn.hu"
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
        "Csöde": {"municipality": "Csöde"},
        "Zalalövő": {"municipality": "zalalovo"},
        "Hegyhátszentjakab": {"municipality": "Hegyhátszentjakab"},
        "Zalaegerszeg Ady Endre utca": {
            "municipality": "Zalaegerszeg",
            "street": "Ady Endre utca",
        },
        "Sárhida": {"municipality": "Sárhida", "district": "Sárhida; Normál utcákban"},
        "Vasvár KELET": {"municipality": "Vasvár", "district": "KELET"},
        "Vasvár Alkotmány utca": {
            "municipality": "Vasvár",
            "street": "Alkotmány utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Vasvár without district": {"municipality": "Vasvár"},
        "Zalaegerszeg (street plan)": {"municipality": "Zalaegerszeg"},
        "Zalaegerszeg unknown street": {
            "municipality": "Zalaegerszeg",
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
            "Enter your settlement as listed on "
            "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak "
            "(accents optional, e.g. 'Alibánfa'); the 2027 calendars are read from "
            "ZALAISPA's page, where ZKN merged into. From 2027 the settlements of "
            "the Lenti area are served by the Lenti Hulladékkezelő Kft. source "
            "only. Leave 'District' empty except "
            "for Bocfölde and Csatár ('Normál utcákban' or 'Szűk utcákban', the "
            "narrow streets are listed in the calendar), Sárhida "
            "('Sárhida; Normál utcákban' or 'szűk utcák; Szűk utcákban') and "
            "Vasvár ('KELET' or 'NYUGAT', the side of your street in the "
            "calendar's street list). In Vasvár you can instead enter 'Street' "
            "as printed in that list (e.g. 'Alkotmány utca'): this also adds "
            "the mixed waste dates of family houses; add 'House number' where "
            "the two sides of the street differ. "
            "For Zalaegerszeg enter the street as printed "
            "in the calendar's street list (e.g. 'Ady Endre utca'); this gives the "
            "mixed waste dates and, for most streets, the recyclables and garden "
            "waste dates. The list gives the days of family houses; "
            "blocks of flats are collected more often and are not covered.\n\n"
            "The bulky waste day is returned too where the calendar prints one "
            "for the whole settlement." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak oldalon "
            "szerepel (az ékezetek elhagyhatók), például „Alibánfa”. A ZKN beolvadt a "
            "ZALAISPA-ba, a 2027-es naptárakat a forrás annak oldaláról olvassa. A "
            "Lenti térség településein 2027-től a Lenti Hulladékkezelő Kft. forrását "
            "válaszd. A „Körzet” mezőt "
            "hagyd üresen, kivéve négy településen. Bocfölde és Csatár: „Normál "
            "utcákban” vagy „Szűk utcákban” (a szűk utcákat a naptár sorolja fel). "
            "Sárhida: „Sárhida; Normál utcákban” vagy „szűk utcák; Szűk utcákban”. "
            "Vasvár: „KELET” vagy „NYUGAT”, aszerint, hogy az utcád a naptár "
            "utcajegyzékében melyik oldalon van. Vasváron a körzet helyett az „Utca” "
            "mezőt is kitöltheted, úgy, ahogy a jegyzékben áll, például „Alkotmány "
            "utca”: így a családi házak vegyes hulladékának dátumai is megjelennek. "
            "Ha az utca két oldala eltér, a „Házszám” mezőt is töltsd ki. "
            "Zalaegerszegen az utcát úgy add meg, ahogy a naptár utcajegyzékében áll, "
            "például „Ady Endre utca”: ettől jelennek meg a vegyes hulladék dátumai, "
            "a legtöbb utcánál pedig a szelektív és a zöldhulladék dátumai is. A "
            "jegyzék a családi házak napjait tartalmazza; a társasházaktól gyakrabban "
            "szállítanak, ezeket a forrás nem kezeli.\n\n"
            "A lomtalanítási napot is megkapod, ahol a naptár az egész "
            "településre kiír egyet." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = zalaispa.MergedCalendarsRetriever(
        (_CALENDARS_URL, _zkn_calendars),
        (zalaispa.CALENDARS_URL, zalaispa.listed_calendars),
    )
    parse = bulky.WithBulkyDays(
        grid.GridCalendarParser(street="street", house_number="house_number")
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
