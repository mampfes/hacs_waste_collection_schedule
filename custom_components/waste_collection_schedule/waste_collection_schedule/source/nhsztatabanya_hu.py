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
prints a mixed-waste day per district.

The calendars of Komárom, Esztergom, Tata and Tatabánya print no mixed-waste
day; they point to the route plan on the website. That is a "street | day" PDF
per town ("Vegyes hulladékszállítási napok", read by
:func:`~waste_collection_schedule.service.HuStreetTable.read_row_table`),
fetched when ``street`` is given. It is the provider's stated source, but an
undated document. Rows naming a part of a street, a block of flats or house
numbers, streets listed under two days and names that look like one street
spelled twice give no mixed dates. The days are those of family houses: blocks
of flats are collected on more days.

Esztergom prints separate district tables for selective and for garden waste
under different names, so ``district`` takes one name of each, separated by
";".

The newest calendar has to be readable; an older year that is not is left out,
so it cannot block next year's. The 2026 calendars of Perbál and Tatabánya are
image scans without text, so only their 2027 dates are returned. A district
name printed differently in the two years (Tát: "Falu" in 2026, "Tát-Falu" in
2027) gets the newest year only.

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
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://nhsztatabanya.hu/"
# "Vegyes hulladékszállítási napok": a "street | day" PDF for each town whose
# calendar points to it instead of printing the mixed waste day.
_STREET_PAGE = "https://nhsztatabanya.hu/tartalmak/vegyes_hulladekszallitasi_napok"
_STREET_TOWNS = frozenset({"komarom", "esztergom", "tata", "tatabanya"})
# Every calendar's file name says "Hulladéknaptár"; the street lists' do not.
_STREET_LISTS = r"/(?![^/]*napt)[^/]*\.pdf$"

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


def _targets(source: BaseSource, year_pages: list[str]) -> list[str]:
    """The year pages; with a street, the town's street list page after them."""
    town = lookups.normalize_loose(source.params.get("municipality"))
    if source.params.get("street") and town in _STREET_TOWNS:
        return [*year_pages, _STREET_PAGE]
    return year_pages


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
        "Vértesszőlős Baromállás dűlő": {
            "municipality": "Vértesszőlős",
            "district": "Baromállás dűlő",
        },
        "Komárom Szőny, Balaton u.": {
            "municipality": "Komárom",
            "district": "Szőny",
            "street": "Balaton u.",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Komárom unknown street": {
            "municipality": "Komárom",
            "district": "Szőny",
            "street": "Nincsilyen utca",
        },
        "Tát without district": {"municipality": "Tát"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        places={
            ("Komárom", "Tata", "Tatabánya", "Esztergom"): {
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
            "Vértesszőlős": {
                "district": {
                    "en": "This adds the mixed waste dates.",
                    "hu": "Ettől jelennek meg a vegyes hulladék dátumai.",
                }
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on the yearly 'hulladéknaptárak' page "
            "of https://nhsztatabanya.hu (accents optional, e.g. 'Tarján').\n\n"
            "'District' is needed only in Tata, Tatabánya, Tát, Komárom and "
            "Esztergom: give the full district name as the calendar prints it "
            "(case, accents and punctuation ignored, partial names do not work), "
            "e.g. Tata: '1. Körzet'; Tát: 'Tát-Kertváros' or 'Tát-Falu'; Tatabánya: "
            "'Felsőgalla, Hatostelep, Mésztelep'; Komárom: 'Szőny' or "
            "'Koppánymonostor'. Leave it empty to get the list of names.\n\n"
            "In Vértesszőlős 'District' is optional: 'Vértesszőlős' or 'Baromállás "
            "dűlő' adds the mixed waste dates.\n\n"
            "The mixed waste day in Komárom, Esztergom, Tata and Tatabánya is "
            "returned when you enter 'Street' as printed in the town's list on the "
            "'Vegyes hulladékszállítási napok' page (e.g. Komárom 'Balaton u.'). "
            "The lists are undated documents of the provider and give the days of "
            "family houses; blocks of flats have more.\n\n"
            "Esztergom needs two names separated by ';', the one of your area in "
            "the selective table and the one in the garden waste table of the "
            "newest calendar, e.g. 'Szentpál, Szentlázár, Kovácsi, Ripária, "
            "Csalamádé, Kenderes, Diósvölgy;Hévíz, Örmény, Aranyhegy, Szentanna, "
            "Királyi város, Prímás sziget, Csutimonostor, Pilisszentlélek, "
            "Szentpál, Szentlázár, Kovácsi, Ripária, Csalamádé, Kenderes, "
            "Diósvölgy'.\n\n"
            "Where the previous year's calendar prints a name differently, only the "
            "newest year is returned."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://nhsztatabanya.hu oldalon, az "
            "adott év „hulladéknaptárak” oldalán szerepel (az ékezetek "
            "elhagyhatók), például „Tarján”.\n\n"
            "A „Körzet” mező csak Tatán, Tatabányán, Táton, Komáromban és "
            "Esztergomban kell. A körzet teljes nevét írd be, ahogy a naptárban áll "
            "(a kis- és nagybetű, az ékezet és az írásjel nem számít, de a név egy "
            "része nem elég).\n\n"
            "- Tata: „1. Körzet”.\n"
            "- Tát: „Tát-Kertváros” vagy „Tát-Falu”.\n"
            "- Tatabánya: „Felsőgalla, Hatostelep, Mésztelep”.\n"
            "- Komárom: „Szőny” vagy „Koppánymonostor”.\n\n"
            "Ha üresen hagyod, megkapod a nevek listáját.\n\n"
            "Vértesszőlősön a „Körzet” nem kötelező: a „Vértesszőlős” vagy a "
            "„Baromállás dűlő” a vegyes hulladék dátumait adja hozzá.\n\n"
            "Komáromban, Esztergomban, Tatán és Tatabányán a vegyes hulladék "
            "dátumaihoz az „Utca” mezőt is töltsd ki, úgy, ahogy a „Vegyes "
            "hulladékszállítási napok” oldalon a város listájában áll, például "
            "Komáromban „Balaton u.”. Ezeken a listákon nincs dátum, és a családi "
            "házak napjait adják meg; a társasházaktól gyakrabban szállítanak.\n\n"
            "Esztergomban két név kell pontosvesszővel elválasztva: a területed "
            "neve a legújabb naptár szelektív táblázatából és a zöldhulladék "
            "táblázatából, például „Szentpál, Szentlázár, Kovácsi, Ripária, "
            "Csalamádé, Kenderes, Diósvölgy;Hévíz, Örmény, Aranyhegy, Szentanna, "
            "Királyi város, Prímás sziget, Csutimonostor, Pilisszentlélek, "
            "Szentpál, Szentlázár, Kovácsi, Ripária, Csalamádé, Kenderes, "
            "Diósvölgy”.\n\n"
            "Ha az előző évi naptár másképp ír egy nevet, csak a legújabb év "
            "dátumai jelennek meg."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_year_pages),
        targets=_targets,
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
    parse = grid.EachCalendar(
        grid.GridCalendarParser(street="street", street_lists=_STREET_LISTS),
        skip_failures_from=1,
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
