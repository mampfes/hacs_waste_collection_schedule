"""Zalai Közszolgáltató Nonprofit Kft. (ZKN; Zala county and nearby, Hungary).

The "Hulladéknaptárak" article links one PDF per settlement, the settlement
name being the link text ("ALIBÁNFA"): ZKN's own settlements first, then the
Lenti area served by its subcontractor Lenti Hulladékkezelő Kft. The folder of
the files carries the two-digit year (``/images/telepules26/alibanfa.pdf``),
so next year's calendars are picked up as soon as they are linked.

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
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select, house_number
from waste_collection_schedule.exceptions import Localized, SourceArgumentException
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import HOUSE_NUMBER_IF_SPLIT, StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak"
# "/images/telepules26/alibanfa.pdf": the calendars of 2026.
_CALENDAR = re.compile(r"/telepules(\d\d)/[^/]+\.pdf$", re.IGNORECASE)
# Calendars without a month table: a street plan, only usable with a street.
_STREET_PLANS = {"zalaegerszeg"}


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: "<a href=".../telepules26/x.pdf">NAME</a>"."""
    wanted = params.get("municipality")
    if lookups.normalize_loose(wanted) in _STREET_PLANS and not params.get("street"):
        raise SourceArgumentException(
            "street",
            Localized(
                f"The calendar of {wanted} gives the collection days street by "
                "street: enter your street as printed in its street list.",
                hu=f"A(z) „{wanted}” naptára utcánként adja meg a napokat: úgy írd be az "
                "utcádat, ahogy az utcajegyzékben szerepel.",
            ),
        )
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        year = _CALENDAR.search(str(anchor["href"]).split("?")[0])
        name = anchor.get_text(" ", strip=True)
        if year and name:
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(name.title(), {}).setdefault(2000 + int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, wanted)


@final
class Source(BaseSource):
    TITLE = "Zalai Közszolgáltató Nonprofit Kft. (ZKN)"
    DESCRIPTION = (
        "Source for Zalai Közszolgáltató Nonprofit Kft. waste calendars: "
        "settlements around Zalaegerszeg, Lenti, Zalalövő, Vasvár and "
        "Őriszentpéter in western Hungary."
    )
    URL = "https://www.zkn.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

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
            ("Bocfölde", "Csatár", "Sárhida"): {
                "district": {
                    "en": "The narrow streets ('Szűk utcák') are listed in the calendar.",
                    "hu": "A szűk utcákat a naptár sorolja fel.",
                }
            },
            "Vasvár": {
                "district": {
                    "en": ("The provider's calendar lists the streets of each side."),
                    "hu": (
                        "A szolgáltató naptára felsorolja, melyik utca melyik oldalhoz tartozik."
                    ),
                },
                "street": {
                    "en": "This adds the mixed waste dates of family houses.",
                    "hu": "Ettől jelennek meg a családi házak vegyes hulladékának dátumai.",
                },
                "confirm": HOUSE_NUMBER_IF_SPLIT,
            },
            "Zalaegerszeg": {
                "street": {
                    "en": (
                        "The list gives the days of family houses; blocks of flats are "
                        "served more often."
                    ),
                    "hu": (
                        "A lista a családi házak napjait adja meg, a társasházaktól "
                        "gyakrabban szállítanak."
                    ),
                }
            },
        },
        municipality={
            "en": (
                "Choose your settlement. If the collection days differ by district "
                "or street, the next step asks for yours. Lenti belongs to Lenti "
                "Hulladékkezelő Kft."
            ),
            "hu": (
                "Válaszd ki a településedet. Ha a gyűjtési napok körzetenként vagy "
                "utcánként eltérnek, a következő lépésben azt is kiválaszthatod. "
                "Lenti a Lenti Hulladékkezelő Kft.-hez tartozik."
            ),
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak (accents "
            "optional, e.g. 'Alibánfa').\n\n"
            "Leave 'District' empty except for Bocfölde and Csatár ('Normál "
            "utcákban' or 'Szűk utcákban', the narrow streets are listed in the "
            "calendar), Sárhida ('Sárhida; Normál utcákban' or 'szűk utcák; Szűk "
            "utcákban') and Vasvár ('KELET' or 'NYUGAT', the side of your street in "
            "the calendar's street list).\n\n"
            "In Vasvár you can instead enter 'Street' as printed in that list (e.g. "
            "'Alkotmány utca'): this also adds the mixed waste dates of family "
            "houses; add 'House number' where the two sides of the street differ.\n\n"
            "For Zalaegerszeg enter the street as printed in the calendar's street "
            "list (e.g. 'Ady Endre utca'); this gives the mixed waste dates and, "
            "for most streets, the recyclables and garden waste dates. The list "
            "gives the days of family houses; blocks of flats are collected more "
            "often and are not covered.\n\n"
            "For Lenti use the Lenti Hulladékkezelő Kft. source."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://www.zkn.hu/index.php/tevekenysegek/hulladeknaptarak oldalon "
            "szerepel (az ékezetek elhagyhatók), például „Alibánfa”.\n\n"
            "A „Körzet” mezőt hagyd üresen, kivéve négy településen.\n\n"
            "- Bocfölde és Csatár: „Normál utcákban” vagy „Szűk utcákban” (a szűk "
            "utcákat a naptár sorolja fel).\n"
            "- Sárhida: „Sárhida; Normál utcákban” vagy „szűk utcák; Szűk "
            "utcákban”.\n"
            "- Vasvár: „KELET” vagy „NYUGAT”, aszerint, hogy az utcád a naptár "
            "utcajegyzékében melyik oldalon van.\n\n"
            "Vasváron a körzet helyett az „Utca” mezőt is kitöltheted, úgy, ahogy a "
            "jegyzékben áll, például „Alkotmány utca”: így a családi házak vegyes "
            "hulladékának dátumai is megjelennek. Ha az utca két oldala eltér, a "
            "„Házszám” mezőt is töltsd ki.\n\n"
            "Zalaegerszegen az utcát úgy add meg, ahogy a naptár utcajegyzékében "
            "áll, például „Ady Endre utca”: ettől jelennek meg a vegyes hulladék "
            "dátumai, a legtöbb utcánál pedig a szelektív és a zöldhulladék dátumai "
            "is. A jegyzék a családi házak napjait tartalmazza; a társasházaktól "
            "gyakrabban szállítanak, ezeket a forrás nem kezeli.\n\n"
            "Lentihez a Lenti Hulladékkezelő Kft. forrását válaszd."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = grid.GridCalendarParser(street="street", house_number="house_number")
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
