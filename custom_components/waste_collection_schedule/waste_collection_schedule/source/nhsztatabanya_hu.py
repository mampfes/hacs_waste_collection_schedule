"""NHSZ Tatabánya Zrt. (Komárom-Esztergom county, Hungary).

NHSZ Tatabánya serves 37 settlements around Tatabánya, Tata, Komárom and
Esztergom, and a few in Fejér and Pest county. Its home page links one page
per year ("2027 évi hulladéknaptárak"), whose address differs from year to
year, and each year page links one calendar PDF per settlement, the link text
being the settlement name. The year is taken from the home page's link text;
every year from the current one on is read (the newest when none is current).

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Tata, Tatabánya, Tát and Komárom print one row per district, picked
with the ``district`` parameter by the district's full printed name. Tát also
prints a mixed-waste day per district; in Tata and Tatabánya it depends on the
street (a separate street plan on the site) and is not returned, and in Komárom
it is not returned either.

Esztergom prints separate district tables for selective and for garden waste
under different names, so ``district`` takes one name of each, separated by
";". Its mixed waste days are only in a route plan on the website.

The newest calendar has to be readable; an older year that is not is left out,
so it cannot block next year's. The 2026 calendars of Perbál and Tatabánya are
image scans without text, so only their 2027 dates are returned. A district
name printed differently in the two years (Tát: "Falu" in 2026, "Tát-Falu" in
2027) gets the newest year only.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://nhsztatabanya.hu/"

# The home page's link to a year's calendars: "2027 évi hulladéknaptárak".
_YEAR_PAGE = re.compile(r"(20\d\d)\.?\s*évi\s+hulladéknaptár", re.IGNORECASE)


def _year_pages(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The calendar pages from this year on (else the newest), newest first."""
    pages: dict[int, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        match = _YEAR_PAGE.search(anchor.get_text(" ", strip=True))
        if match:
            url = urljoin(str(response.url), str(anchor["href"]))
            pages.setdefault(int(match[1]), url)
    if not pages:
        raise ValueError(f"no yearly calendar page linked on {response.url}")
    this_year = datetime.date.today().year
    current = [pages[year] for year in sorted(pages, reverse=True) if year >= this_year]
    return current or [pages[max(pages)]]


@final
class Source(BaseSource):
    TITLE = "NHSZ Tatabánya Zrt."
    DESCRIPTION = (
        "Source for NHSZ Tatabánya Zrt. waste calendars: settlements around "
        "Tatabánya, Tata, Komárom and Esztergom in Komárom-Esztergom county, "
        "Hungary."
    )
    URL = "https://nhsztatabanya.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Tarján": {"municipality": "Tarján"},
        "Tök": {"municipality": "tok"},
        "Dunaszentmiklós": {"municipality": "Dunaszentmiklós"},
        "Tát Kertváros": {"municipality": "Tát", "district": "Tát-Kertváros"},
        "Tata 1. Körzet": {"municipality": "Tata", "district": "1. Körzet"},
        "Komárom Koppánymonostor": {
            "municipality": "Komárom",
            "district": "Koppánymonostor",
        },
        "Tatabánya Felsőgalla": {
            "municipality": "Tatabánya",
            "district": "Felsőgalla, Hatostelep, Mésztelep",
        },
        "Esztergom Víziváros, Hévíz": {
            "municipality": "Esztergom",
            "district": (
                "Víziváros, Szenttamás, Hévíz, Örmény, Aranyhegy, Szentanna, "
                "Királyi város, Csutimonostor;"
                "Hévíz, Örmény, Aranyhegy, Szentanna, Királyi város, Prímás sziget, "
                "Csutimonostor, Pilisszentlélek, Szentpál, Szentlázár, Kovácsi, "
                "Ripária, Csalamádé, Kenderes, Diósvölgy"
            ),
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Tát without district": {"municipality": "Tát"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on the yearly 'hulladéknaptárak' "
            "page of https://nhsztatabanya.hu (accents optional, e.g. 'Tarján'). "
            "'District' is needed only in Tata, Tatabánya, Tát, Komárom and "
            "Esztergom: give the "
            "full district name as the calendar prints it (case, accents and "
            "punctuation ignored, partial names do not work), e.g. Tata: "
            "'1. Körzet'; Tát: 'Tát-Kertváros' or 'Tát-Falu'; Tatabánya: "
            "'Felsőgalla, Hatostelep, Mésztelep'; Komárom: 'Szőny' or "
            "'Koppánymonostor'. Leave it empty to get the list of names. The "
            "mixed waste day in Tata, Tatabánya, Komárom and Esztergom is not "
            "returned. Esztergom needs two names separated by ';', the one of your "
            "area in the selective table and the one in the garden waste table of "
            "the newest calendar, e.g. 'Szentpál, Szentlázár, Kovácsi, Ripária, "
            "Csalamádé, Kenderes, Diósvölgy;Hévíz, Örmény, Aranyhegy, Szentanna, "
            "Királyi város, Prímás sziget, Csutimonostor, Pilisszentlélek, "
            "Szentpál, Szentlázár, Kovácsi, Ripária, Csalamádé, Kenderes, "
            "Diósvölgy'. Where the previous year's calendar prints a name "
            "differently, only the newest year is returned."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_year_pages),
        targets=lambda source, year_pages: year_pages,
        fetch=retrievers.Request(
            lambda year_page, year_pages, calendar_url, **_: calendar_url,
            before=(
                retrievers.Lookup(
                    lambda year_page, year_pages, **_: year_page,
                    pick=lookups.link_pick("municipality"),
                ),
            ),
        ),
    )
    # Newest first: it must read, an older year that does not is left out.
    parse = parsers.EachResponse(grid.GridCalendarParser(), skip_failures_from=1)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
