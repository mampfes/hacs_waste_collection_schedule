"""ÉAK Észak-Alföldi Környezetgazdálkodási Nonprofit Kft. (Nyíregyháza, Hungary).

ÉAK serves about 250 settlements in Szabolcs-Szatmár-Bereg and
Borsod-Abaúj-Zemplén county. The settlement page
(``/ugyfelszolgalat/telepulesek``) has a drop-down of the settlements and asks
``naptar-kereso.php?c=<settlement>`` for the settlement's entries; each entry
lists its calendar files by name ("4524 - Ajak - Hulladéknaptár 2027"), which
carries the year. The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Where the days depend on the street, entering the ``street`` (as printed in
the calendar's street list) adds them:

* mixed waste in Ajak, Demecser and Tuzsér (their other dates need no street);
* mixed waste and recyclables in Baktalórántháza, Csenger, Nyírpazony and
  Rakamaz;
* mixed waste, recyclables and garden waste in Fehérgyarmat, Ibrány,
  Kállósemjén, Kisvárda, Mátészalka, Nagyecsed, Nagykálló, Nyírbátor,
  Nyíregyháza, Tiszalök, Tiszavasvári, Újfehértó and Vásárosnamény (not for
  every street).

Where the list splits a street by house number or side, ``house_number`` is
needed too (e.g. Fehérgyarmat "Sport u.", Nyírbátor "Széchenyi u.",
Mátészalka "Jármi út").

In most of the towns of the last two groups nothing is returned without a
street. The 2026 calendars have no street list that can be read (except
Rakamaz), so these dates come from the 2027 ones. The further entries of the
larger towns are bulky-waste districts without a calendar.

1 January is left out when the calendar does not say what happens on that day.

The bulky waste days printed beside the table are read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`; where they
differ by district (Nyíregyháza, Mátészalka...), those of the entered street are read
from the table of districts by
:class:`~waste_collection_schedule.service.HuBulkyStreets.WithStreetBulkyDays`.
"""

from __future__ import annotations

import json
import re
from typing import Any, ClassVar, final

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, municipality, street
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuBulkyStreets as streets
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_SETTLEMENTS_URL = "https://www.eakhulladek.hu/ugyfelszolgalat/telepulesek"
_CALENDARS_URL = "https://www.eakhulladek.hu/naptar-kereso.php"
_YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")


def _settlement(response: Any, *_keys: Any, **params: Any) -> str:
    """The settlement as the drop-down spells it: '<option value="Ajak">'."""
    names = {
        str(option["value"]): str(option["value"])
        for option in parsers.HtmlParser("#naptarkereso_city option[value]")(response)
        if not str(option["value"]).startswith("0_")
    }
    if not names:
        raise ValueError(f"no settlement listed on {response.url}")
    return lookups.resolve(
        names,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _calendars(response: Any, settlement: str, **_params: Any) -> list[str]:
    """The settlement's calendar files from this year on."""
    # The reply starts with a byte order mark.
    reply = json.loads(response.content.decode("utf-8-sig"))
    by_year: dict[int, str] = {}
    for entry in reply.get("data") or []:
        for calendar in entry.get("evesnaptarak") or []:
            year = _YEAR.search(str(calendar.get("name")))
            if calendar.get("id") == "FILE" and calendar.get("file") and year:
                by_year.setdefault(int(year[1]), str(calendar["file"]))
    if not by_year:
        raise ValueError(f"no waste calendar listed for {settlement}")
    return grid.current_calendars({settlement: by_year}, settlement)


@final
class Source(BaseSource):
    TITLE = "ÉAK Nonprofit Kft."
    DESCRIPTION = (
        "Source for ÉAK Nonprofit Kft. (Nyíregyháza) waste calendars: settlements in "
        "Szabolcs-Szatmár-Bereg and Borsod-Abaúj-Zemplén county, Hungary."
    )
    URL = "https://www.eakhulladek.hu"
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
        "Anarcs": {"municipality": "Anarcs"},
        "Tiszakanyár": {"municipality": "tiszakanyar"},
        "Bököny": {"municipality": "Bököny"},
        "Tuzsér street": {"municipality": "Tuzsér", "street": "Petőfi tér"},
        "Vásárosnamény street": {
            "municipality": "Vásárosnamény",
            "street": "Jókai Mór út",
        },
        "Nyírbátor house number": {
            "municipality": "Nyírbátor",
            "street": "Széchenyi u.",
            "house_number": "43",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Budapest"},
        "Unknown street": {"municipality": "Tuzsér", "street": "Nincsilyen utca"},
    }

    PARAMS = (municipality(), street(optional=True), house_number(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://www.eakhulladek.hu/ugyfelszolgalat/telepulesek (accents "
            "optional, e.g. 'Anarcs'). Where the collection days depend on the "
            "street (e.g. Nyíregyháza, Kisvárda, Tuzsér), also enter 'Street' as "
            "printed in the calendar's street list: it adds the mixed waste dates "
            "and in many towns the recyclables and garden waste dates. Where the "
            "list splits your street by house number or side, also enter 'House "
            "number' (e.g. Nyírbátor 'Széchenyi u.' 43).\n\n"
            "The two bulky waste days printed in the calendar are returned too. "
            "You have to book one of them with ÉAK in advance. Where they differ "
            "by district (e.g. Nyíregyháza, Mátészalka), enter your 'Street' to get "
            "them; a street split between two districts gets none."
            + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://www.eakhulladek.hu/ugyfelszolgalat/telepulesek oldalon szerepel "
            "(az ékezetek elhagyhatók), például „Anarcs”. Ahol a szállítás napja "
            "utcánként más (például Nyíregyháza, Kisvárda, Tuzsér), töltsd ki az "
            "„Utca” mezőt is, úgy, ahogy a naptár utcajegyzékében áll. Ettől "
            "megjelennek a vegyes hulladék dátumai, sok településen pedig a szelektív "
            "és a zöldhulladék dátumai is. Ha a jegyzék házszám vagy oldal szerint "
            "megosztja az utcádat, a „Házszám” mezőt is töltsd ki (például Nyírbátor, "
            "„Széchenyi u.”, 43).\n\n"
            "A naptárba nyomtatott két lomtalanítási napot is megkapod. Az "
            "egyikre előre be kell jelentkezni az ÉAK-nál. Ahol körzetenként "
            "eltérnek (például Nyíregyháza, Mátészalka), ott add meg az utcádat. "
            "Ha az utcád két körzethez is tartozik, nem jelennek meg."
            + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(_SETTLEMENTS_URL, pick=_settlement),
            retrievers.Lookup(
                _CALENDARS_URL,
                params=lambda settlement, **_: {"c": settlement, "s": ""},
                pick=_calendars,
            ),
        ),
        targets=lambda source, context: context[1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    parse = streets.WithStreetBulkyDays(
        bulky.WithBulkyDays(
            grid.GridCalendarParser(
                district=None, street="street", house_number="house_number"
            )
        ),
        (streets.column_lists,),
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
