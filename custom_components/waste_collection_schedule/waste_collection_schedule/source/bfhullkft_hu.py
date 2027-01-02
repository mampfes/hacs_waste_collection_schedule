"""Balatonfüredi Hulladékgazdálkodási Nonprofit Kft. (Balatonfüred, Hungary).

The collection schedule page lists one link per settlement inside an
accordion titled with the year ("2026. évi hulladéknaptár"), the link text
being the settlement's name; the file name ends in the year
(``.../Aszofo2026.pdf``). The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Where the mixed waste day depends on the street or the season, the dates come
from the street table the same page folds under each settlement. A table
prints a winter (1 October - 31 March) and a summer (1 April - 30 September)
day, the limits read from its heading; each half must be a day the calendar's
mixed line names for it. A street with an empty winter cell gets no mixed
dates. Where every street of the table has the same days, no ``street`` is
needed. A table is only applied to a calendar of a year the page is headed
with. In Balatonszepezd, Révfülöp and Zánka a street with a Friday gets no
dates from 4 January to the end of 2027, with a warning in the log (the
provider moves some to Thursday without naming them). Holiday changes published only as images on the provider's site are not
applied.

Holiday-home owners pay for and are served in the summer period only (the
provider's FAQ; "26 szállítási alkalom a nyaralótulajdonosoknak" in some
table headings): with ``district`` "nyaralótulajdonos" the mixed dates are
those of the summer period. Selective and green dates are the calendar's.

1 January is left out when the calendar does not say what happens on that day.

The bulky waste days printed beside the table are read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`.
"""

from __future__ import annotations

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    district,
    municipality,
    street,
)
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://bfhullkft.hu/hulladekszallitasimenetrend/"
_FILE_YEAR = re.compile(r"(20\d\d)\.pdf$", re.IGNORECASE)
_TITLE_YEAR = re.compile(r"(20\d\d)\.\s*évi\s+hulladéknaptár", re.IGNORECASE)


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: links in the "<year>. évi hulladéknaptár" lists."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("details a[href]")(response):
        href = str(anchor["href"])
        if ".pdf" not in href.lower():
            continue
        accordion = anchor.find_parent("details")
        summary = accordion.find("summary") if accordion else None
        title = _TITLE_YEAR.search(summary.get_text(" ", strip=True) if summary else "")
        year = title or _FILE_YEAR.search(href)
        name = anchor.get_text(" ", strip=True)
        if year and name:
            url = urljoin(str(response.url), href)
            found.setdefault(name, {}).setdefault(int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    # The street tables are on the same page.
    return [*grid.current_calendars(found, params.get("municipality")), _CALENDARS_URL]


@final
class Source(BaseSource):
    TITLE = "Balatonfüredi Hulladékgazd. Nonprofit Kft."
    DESCRIPTION = (
        "Source for Balatonfüredi Hulladékgazd. Nonprofit Kft. waste calendars: "
        "Balatonfüred and the settlements of the Balaton Uplands in Veszprém county, "
        "Hungary."
    )
    URL = "https://www.bfhullkft.hu"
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
        "Aszófő": {"municipality": "Aszófő"},
        "Kővágóörs-Pálköve": {"municipality": "kovagoors palkove"},
        "Balatonfüred": {"municipality": "Balatonfüred"},
        "Tihany Árpád u.": {"municipality": "Tihany", "street": "Árpád u."},
        "Révfülöp Ady Endre u.": {
            "municipality": "Révfülöp",
            "street": "Ady Endre u.",
        },
    }

    PARAMS = (municipality(), street(optional=True), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under the year's 'évi hulladéknaptár' "
            "heading on https://bfhullkft.hu/hulladekszallitasimenetrend/ (accents "
            "optional, e.g. 'Aszófő'). Where the mixed waste day depends on the "
            "street (e.g. Balatonfüred, Tihany, Révfülöp), add 'Street' as printed "
            "in the settlement's street table on that page (e.g. 'Árpád u.') to get "
            "the mixed waste dates, with the winter and summer days of that table. "
            "A street with an empty winter cell gets none. In Balatonszepezd, "
            "Révfülöp and Zánka, streets with a Friday collection get no mixed "
            "waste dates from 4 January 2027 to the end of 2027: the provider moves "
            "some of them to Thursday without naming which. Holiday-home owners, "
            "who are served from 1 April to 30 September only, enter "
            "'nyaralótulajdonos' as 'District'; leave it empty (or 'állandó lakos') "
            "for a permanent resident. Holiday changes published only as images on "
            "the provider's site are not applied.\n\n"
            "The bulky waste day printed in the calendar is returned too; you "
            "have to register for it in advance. Where it differs by street none "
            "is given." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://bfhullkft.hu/hulladekszallitasimenetrend/ oldalon az adott év "
            "„évi hulladéknaptár” címe alatt szerepel (az ékezetek elhagyhatók), "
            "például „Aszófő”. Ahol a vegyes hulladék napja utcánként más (például "
            "Balatonfüred, Tihany, Révfülöp), töltsd ki az „Utca” mezőt is, úgy, "
            "ahogy a település utcatáblázatában áll ugyanezen az oldalon, például "
            "„Árpád u.”. Így a vegyes hulladék dátumai is megjelennek, a táblázat "
            "téli és nyári napjai szerint. Az az utca, amelynél a téli cella üres, "
            "nem kap vegyes dátumot. Balatonszepezden, Révfülöpön és Zánkán a pénteki "
            "utcák 2027. január 4-től az év végéig nem kapnak vegyes dátumot, mert a "
            "szolgáltató egy részüket csütörtökre teszi át, de nem írja meg, "
            "melyeket. Nyaralótulajdonosként, akitől csak április 1. és szeptember "
            "30. között szállítanak, a „Körzet” mezőbe írd be: „nyaralótulajdonos”. "
            "Állandó lakosként hagyd üresen, vagy írd be: „állandó lakos”. A csak "
            "képként közzétett ünnepi változásokat a forrás nem veszi figyelembe.\n\n"
            "A naptárba nyomtatott lomtalanítási napot is megkapod; előre be kell "
            "jelentkezni rá. Ahol utcánként eltér, ott nem jelenik meg."
            + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = bulky.WithBulkyDays(
        grid.GridCalendarParser(
            district=None,
            street="street",
            street_lists=r"hulladekszallitasimenetrend/?$",
            contract="district",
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
