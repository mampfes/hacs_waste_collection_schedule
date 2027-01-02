"""ZALAISPA Regionális Hulladékgazdálkodási és Környezetvédelmi Nonprofit Zrt. (western Hungary: Zala county and nearby).

The collection schedule page lists every settlement in one table
(:mod:`~waste_collection_schedule.service.ZalaispaCalendars`). The settlement
and the year are read from the calendar's name; the PDF file names follow no
fixed pattern, so the link in the row is used. Next
year's rows are picked up as soon as they are listed.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
The settlement pages linked from the first cell repeat the table as HTML, but
the PDF is the document the shared reader already understands. Zalaszentgrót
prints two districts (I. / II.), chosen with the optional ``district``
parameter. Hévíz, Balatongyörök and Vonyarcvashegy print the mixed waste days
by date range, some ranges with several weekdays; every weekday listed is read
as a collection day (the PDFs print no further explanation). The last two also
print a service period for holiday home owners (1 April to 30 September),
which is not applied.

The former ZKN settlements (see ``zkn_hu``) are listed too. Some of them need
``district`` (Bocfölde, Csatár, Sárhida, Vasvár). Zalaegerszeg's days depend on
the street, so ``street`` is required there; in Vasvár ``street`` (with
``house_number`` where the two sides differ) adds the mixed waste dates.

Keszthely's calendar describes the rounds in words ("páratlan hét csütörtök")
with a street list instead of a month table. It is rejected with an argument
error.

1 January is left out when the calendar does not say what happens on that day.

The bulky waste days printed beside the table are read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`.
"""

from __future__ import annotations

from typing import Any, ClassVar, final

from waste_collection_schedule import lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    district,
    house_number,
    municipality,
    street,
)
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import ZalaispaCalendars as zalaispa
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

# Calendars without a month table: rules in words and a street list.
_RULE_TEXTS = {"keszthely"}


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendar PDFs from this year on."""
    wanted = params.get("municipality")
    if lookups.normalize_loose(wanted) in _RULE_TEXTS:
        raise SourceArgumentException(
            "municipality",
            f"The calendar of {wanted} gives the collection days as rules by "
            "street instead of a month table; it is not supported.",
        )
    zalaispa.require_street(params)
    return grid.current_calendars(zalaispa.listed_calendars(response), wanted)


@final
class Source(BaseSource):
    TITLE = "ZALAISPA Regionális Nonprofit Zrt."
    DESCRIPTION = (
        "Source for ZALAISPA Regionális Nonprofit Zrt. waste calendars: settlements "
        "around Zalaszentgrót, Hévíz and Keszthely in Zala county and around Rum, "
        "Hungary."
    )
    URL = "https://www.zalaispa.hu"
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
        "Alsóújlak": {"municipality": "Alsóújlak"},
        "Döbröce": {"municipality": "dobroce"},
        "Hévíz": {"municipality": "Hévíz"},
        "Zalaszentgrót II.": {"municipality": "Zalaszentgrót", "district": "II."},
        "Zalaegerszeg Ady Endre utca": {
            "municipality": "Zalaegerszeg",
            "street": "Ady Endre utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Zalaszentgrót without district": {"municipality": "Zalaszentgrót"},
        "Keszthely (rules, no table)": {"municipality": "Keszthely"},
        "Zalaegerszeg without street": {"municipality": "Zalaegerszeg"},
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
            "https://www.zalaispa.hu/informaciok/telepulesi-hulladekok-szallitasi-rendje "
            "(accents optional, e.g. 'Alsóújlak'). Leave 'District' empty unless "
            "your town's calendar has several districts (Zalaszentgrót: 'I.' or "
            "'II.', by the street list on the calendar; Bocfölde and Csatár: 'Normál "
            "utcákban' or 'Szűk utcákban'; Sárhida: 'Sárhida; Normál utcákban' or "
            "'szűk utcák; Szűk utcákban'; Vasvár: 'KELET' or 'NYUGAT'). For "
            "Zalaegerszeg enter 'Street' as printed in the calendar's street list "
            "(e.g. 'Ady Endre utca'); this gives the days of family houses, not of "
            "blocks of flats. In Vasvár 'Street' can replace 'District' and adds the "
            "mixed waste dates of family houses; add 'House number' where the two "
            "sides of the street differ. Hévíz, Balatongyörök and "
            "Vonyarcvashegy list mixed waste days by season; every weekday listed "
            "is included, also outside the service period that the last two "
            "print for holiday home owners (April to September). Keszthely "
            "publishes its schedule as rules with a street list and is not "
            "supported.\n\n"
            "The bulky waste day is returned too where the calendar prints one "
            "for the whole settlement." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://www.zalaispa.hu/informaciok/telepulesi-hulladekok-szallitasi-rendje "
            "oldalon szerepel (az ékezetek elhagyhatók), például „Alsóújlak”. A "
            "„Körzet” mezőt csak akkor töltsd ki, ha a településed naptárában több "
            "körzet van (Zalaszentgrót: „I.” vagy „II.”, a naptárban lévő utcajegyzék "
            "szerint; Bocfölde és Csatár: „Normál utcákban” vagy „Szűk utcákban”; "
            "Sárhida: „Sárhida; Normál utcákban” vagy „szűk utcák; Szűk utcákban”; "
            "Vasvár: „KELET” vagy „NYUGAT”). Zalaegerszegen az „Utca” mezőt úgy töltsd "
            "ki, ahogy a naptár utcajegyzékében áll, például „Ady Endre utca”: ez a "
            "családi házak napjait adja, a társasházakét nem. Vasváron az „Utca” a "
            "körzet helyett is megadható, és a családi házak vegyes hulladékának "
            "dátumait is hozza; ha az utca két oldala eltér, a „Házszám” mezőt is "
            "töltsd ki. Hévíz, Balatongyörök és Vonyarcvashegy évszakonként adja meg a "
            "vegyes hulladék napjait. A forrás minden felsorolt napot megjelenít, "
            "azon az időszakon kívül is, amelyet az utóbbi kettő a "
            "nyaralótulajdonosoknak ad meg (áprilistól szeptemberig). Keszthelyt a "
            "forrás nem kezeli, mert ott a rend szabályokból és utcajegyzékből áll.\n\n"
            "A lomtalanítási napot is megkapod, ahol a naptár az egész "
            "településre kiír egyet." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(zalaispa.CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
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
