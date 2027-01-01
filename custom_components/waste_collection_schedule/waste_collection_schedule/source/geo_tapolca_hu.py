"""GEO-Csobánc Kft., formerly NHSZ Tapolca Nonprofit Kft. (Hungary).

About 44 settlements around Tapolca, Sümeg and Badacsony in Veszprém county
and its surroundings. One page (``/hulladeknaptarak``) links a PDF per
settlement and year; the link text names both ("Bazsi - Hulladéknaptár - 2027",
"8297 - Tapolca - Hulladéknaptár - 2027"). The file names and folders are not
regular, so only the link text is read. Every year from the current one on is
read (the newest when none is current). nhsztapolca.hu redirects to this site.

Badacsonytomaj and Tapolca have one calendar per postal code, so far with the
same collection days. The name alone selects the lowest code; the name with
its code in front ("8261 Badacsonytomaj") selects that calendar.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
The recyclable and most garden waste days are printed as rules in words
("MINDEN HÓNAP ELSŐ PÉNTEK"), with the holiday moves listed under the table.

Tapolca and Sümeg print the mixed-waste day per street on the back page:
entering the ``street`` (as printed there) adds those dates (in Tapolca those
of the small bins; the container list of the blocks of flats is not read).
Three streets in each town (e.g. Tapolca's "Ady E. u.", two days) get none.

Tapolca's recyclables row describes two collection systems. With ``district``
"Kiskukás rendszer" the small bins' days (first and third Thursday of each
month) are returned; the island system prints no days.

The bulky waste days printed beside the table are read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`.
Tapolca prints none: there they differ by street.
Badacsonytomaj's three calendars give the days of different parts, so the name
alone gets none.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality, street
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://geo-tapolca.hu/hulladeknaptarak"
# "Bazsi - Hulladéknaptár - 2027", "8257 - Badacsonytomaj - Hulladéknaptár - 2027"
_LINK_TEXT = re.compile(
    r"^\s*(?:(\d{4})\s*-\s*)?(.+?)\s*-\s*Hulladéknaptár\s*-\s*(20\d\d)\s*$"
)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars, told apart from the others by the link text."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _LINK_TEXT.match(anchor.get_text())
        if not match:
            continue
        code, name, year = match.groups()
        url = urljoin(str(response.url), str(anchor["href"]))
        # The lowest postal code is linked first and stands for the bare name.
        found.setdefault(name, {}).setdefault(int(year), url)
        if code:
            found.setdefault(f"{code} {name}", {})[int(year)] = url
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return grid.current_calendars(found, params.get("municipality"))


@final
class Source(BaseSource):
    TITLE = "GEO-Csobánc Kft. (Tapolca)"
    DESCRIPTION = (
        "Source for GEO-Csobánc Kft. (formerly NHSZ Tapolca and GEO-Tapolca) "
        "waste calendars: settlements around Tapolca, Sümeg and Badacsony, "
        "Hungary."
    )
    URL = "https://geo-tapolca.hu"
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
        "Bazsi": {"municipality": "Bazsi"},
        "Salföld": {"municipality": "salfold"},
        "Badacsonytomaj 8261": {"municipality": "8261 Badacsonytomaj"},
        "Tapolca Kossuth u.": {"municipality": "Tapolca", "street": "Kossuth u."},
        "Tapolca small bins": {
            "municipality": "Tapolca",
            "district": "Kiskukás rendszer",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Nincsilyen"},
        "Unknown street": {"municipality": "Tapolca", "street": "Nincsilyen u."},
    }

    PARAMS = (municipality(), district(optional=True), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://geo-tapolca.hu/hulladeknaptarak (accents optional, e.g. "
            "'Salföld'). For Badacsonytomaj and Tapolca you can put the postal "
            "code in front, as listed (e.g. '8261 Badacsonytomaj'). The "
            "mixed waste day of Tapolca and Sümeg depends on the street: enter "
            "'Street' as printed on the back page of the calendar to get those "
            "dates (in Tapolca those of the small bins, not of the containers of "
            "blocks of flats). Households in Tapolca with their own small "
            "recycling bin can enter 'District' 'Kiskukás rendszer' to get its "
            "recyclables dates; the recycling islands have no printed days."
            "\n\n"
            "The bulky waste day printed in the calendar is returned too. You must "
            "register for it beforehand with GEO-Csobánc. A two-day round is given "
            "on its first day. Tapolca's calendar prints no date. In Badacsonytomaj "
            "put the postal code in front to get it." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://geo-tapolca.hu/hulladeknaptarak "
            "oldalon szerepel (az ékezetek elhagyhatók), például „Salföld”. "
            "Badacsonytomajnál és Tapolcánál az irányítószámot is elé írhatod, ahogy "
            "a listában áll, például „8261 Badacsonytomaj”. Tapolcán és Sümegen a "
            "vegyes hulladék napja utcánként más: a dátumokhoz töltsd ki az „Utca” "
            "mezőt úgy, ahogy a naptár hátoldalán áll (Tapolcán ezek a kis kukák "
            "napjai, nem a társasházi konténereké). Ha Tapolcán saját kis szelektív "
            "kukád van, írd a „Körzet” mezőbe: „Kiskukás rendszer”, és megkapod a "
            "szelektív dátumait. A szelektív szigetekhez a naptár nem ad meg napokat."
            "\n\n"
            "A naptárba nyomtatott lomtalanítási napot is megkapod. Előre be kell "
            "jelentkezni rá a GEO-Csobáncnál. A kétnapos lomtalanítás az első napján "
            "szerepel. Tapolca naptárában nincs dátum. Badacsonytomajnál ehhez az "
            "irányítószámot is írd a név elé." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = bulky.WithBulkyDays(
        grid.GridCalendarParser(district="district", street="street")
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
