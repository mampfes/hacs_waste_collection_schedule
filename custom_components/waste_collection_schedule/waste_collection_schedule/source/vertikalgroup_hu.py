"""VERTIKAL Group settlement calendars (Hungary).  # codespell:ignore vertikal

The customer site of VERTIKAL Group Nyrt. has a page per settlement under  # codespell:ignore vertikal
"Lakossági ügyfelek" (``/lakossagi-ugyfelek/lakossagi-ugyfelek/<slug>``) for the
about 230 settlements it collects in: its own areas in Pest, Nógrád,
Komárom-Esztergom and Fejér county, and the Szekszárd, Paks and Tamási area of
Alisca Terra Nonprofit Kft., whose site sends residents here. Each page links
the settlement's calendar PDF, the year in the file name
(``7100_szekszard_hulladeknaptar2026_jav.pdf``); every year from the current
one on is read (the newest when none is current).

The paginated settlement list (29 pages) is not walked: the site's
``sitemap.xml`` lists every settlement page, so one request finds the page. The
slug is the settlement name without accents ("Szekszárd" -> ``szekszard``), a
few with a numeric suffix (``godollo-2``), which is ignored when matching.

``ugyfelszolgalat_vertikalgroup_hu`` is a different source for the same site:
it reads the JSON behind the interactive calendar (``/hulladeknaptar``), which
holds only the about 20 towns of the Gödöllő and Vác area, resolved by street
and district. Prefer it for those towns; this source reads their PDF as well,
but without the street-level split, except for the mixed-waste day in the
towns below.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Towns that print a row per district use the ``district`` parameter, the
district's full printed name. The newest calendar has to be readable; an older
year that is not (or prints other district names, as Törökbálint does) is left
out, so it cannot block next year's.

In Gödöllő, Vác, Őrbottyán and Törökbálint the mixed-waste day depends on the
street: the optional ``street`` parameter, the name as printed in the
calendar's street list, adds its dates (from the 2027 calendar on).
``district`` is needed there as well.

In Paks, Szekszárd and Tamási some rounds are split by street and are not
returned. Paks: district "Gyapa" gives all three waste types, "Paks" green
waste only. Szekszárd: "Szekszárd" gives selective and green waste,
"Társasházak" green waste only. Tamási: "Fornád" gives all three; the town
itself needs both "Tamási" (green) and one of "Tamási DK-i, ÉK-i terület" or
"Tamási DNY-i-,ÉNY-i terület" (mixed), and has no selective dates.

Fadd's mixed-waste day is not Dombori's: ``district`` "Fadd" (optional) adds
it; with "Dombori", whose three weekdays are not told apart, there is none.

Szada's 2026 calendar moves the mixed waste day to Thursday from 5 July and
does not name the earlier day, so no mixed waste dates are given before that.

Not supported: Kisszékely and Újireg link a calendar that no longer exists.

Dorog's calendar prints three mixed waste days and refers to the settlement
list on the website ("dorog-utcalista.pdf", a table of day marks, read by
:func:`~waste_collection_schedule.service.HuStreetTable.read_mark_table`): it
is fetched when ``street`` is given. The list is an undated document of the
provider; streets it lists in parts with other days give no mixed dates.

Nagymaros' 2026 calendar prints "HÉTFŐ, KEDD, SZERDA" and its settlement page
links four undated street lists named after the town: Monday, Tuesday, the
Tuesday small-truck area and Wednesday
(:func:`~waste_collection_schedule.service.HuStreetTable.read_part_tables`).
They are fetched when ``street`` is given and used only all four together.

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
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import HuStreetTable as tables
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_SITEMAP_URL = "https://ugyfelszolgalat-vertikalgroup.hu/sitemap.xml"

_SETTLEMENT_PAGE = re.compile(
    r"<loc>\s*(https://[^<\s]+/lakossagi-ugyfelek/lakossagi-ugyfelek/([^/<\s]+))\s*</loc>"
)
# "godollo-2", "csomad-2-2": a page that was re-created keeps a counter.
_SLUG_COUNTER = re.compile(r"(?:-\d+)+$")
# "7100_szekszard_hulladeknaptar2026_jav.pdf", "2510_dorog_hulladeknaptar_2026_jav.pdf"
_CALENDAR_FILE = r"hulladeknaptar[_-]?(20\d\d)[^/]*\.pdf"
# Settlements whose calendar leaves the mixed day to a list linked beside it
# that can be read ("dorog-utcalista.pdf").
_LIST_TOWNS = frozenset({"dorog"})
# Nagymaros has a list per collection day instead, four files that only
# together cover the town.
_PART_TOWNS = {"nagymaros": 4}
_yearly = retrievers.yearly_links(_CALENDAR_FILE)


def _settlement_page(response: Any, *_keys: Any, **params: Any) -> str:
    """The settlement's page, found by its slug in the sitemap."""
    pages: dict[str, str] = {}
    for url, slug in _SETTLEMENT_PAGE.findall(response.text):
        pages.setdefault(_SLUG_COUNTER.sub("", slug), url)
    if not pages:
        raise ValueError(f"no settlement page listed in {response.url}")
    # Two settlements sharing a page ("acsa-acsaujlak") are found by either name.
    wanted = lookups.normalize_loose(params.get("municipality"))
    shared = [url for slug, url in pages.items() if wanted in slug.split("-")]
    if wanted.replace(" ", "-") not in pages and len(shared) == 1:
        return shared[0]
    # The slugs are all there is of the names: "also-nana" is offered as "Also Nana".
    return lookups.resolve(
        {slug.replace("-", " ").title(): url for slug, url in pages.items()},
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _documents(response: Any, *keys: Any, **params: Any) -> list[str]:
    """The page's calendars, newest last; with a street also its street list."""
    urls = _yearly(response, *keys, **params)[::-1]
    town = lookups.normalize_loose(params.get("municipality") or "")
    if not params.get("street"):
        return urls
    links = [
        urljoin(str(response.url), str(anchor["href"]))
        for anchor in parsers.HtmlParser("a[href]")(response)
    ]
    if town in _LIST_TOWNS:
        urls += [x for x in links if re.search(tables.LIST_URL, x, re.IGNORECASE)][:1]
    parts = list(
        dict.fromkeys(
            x
            for x in links
            if (name := re.search(tables.PART_URL, x, re.IGNORECASE))
            and name["town"] == town
        )
    )
    if len(parts) == _PART_TOWNS.get(town):
        urls += parts
    return urls


@final
class Source(BaseSource):
    TITLE = "VERTIKAL Group Nyrt. and Alisca Terra Regionális Hulladékgazdálkodási Nonprofit Kft."  # codespell:ignore vertikal
    DESCRIPTION = (
        "Source for the per-settlement waste calendars of VERTIKAL Group Nyrt.: "  # codespell:ignore vertikal
        "its areas in Pest, Nógrád, Komárom-Esztergom and Fejér county and the "
        "Alisca Terra area around Szekszárd, Paks and Tamási, Hungary."
    )
    URL = "https://ugyfelszolgalat-vertikalgroup.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Pincehely": {"municipality": "Pincehely"},
        "Pilisszentiván": {"municipality": "pilisszentivan"},
        "Csomád": {"municipality": "Csomád"},
        "Domonyvölgy": {"municipality": "Domony", "district": "Domonyvölgy"},
        "Fadd": {"municipality": "Fadd", "district": "Fadd"},
        "Paks-Gyapa": {"municipality": "Paks", "district": "Gyapa"},
        "Tamási DK-i terület": {
            "municipality": "Tamási",
            "district": "Tamási; Tamási DK-i, ÉK-i terület",
        },
        "Dorog Attila utca": {"municipality": "Dorog", "street": "Attila utca"},
        # The street list gives Thursday; other streets share the name in part.
        "Dorog Béla király utca": {
            "municipality": "Dorog",
            "street": "Béla király utca",
        },
        # The mixed day of family houses is printed apart from that of flats.
        "Gödöllő Kármán Tódor körzet": {
            "municipality": "Gödöllő",
            "district": "KÁRMÁN TÓDOR KÖRZET (CSALÁDI HÁZAS RÉSZ)",
        },
        "Nagymaros Váci út": {"municipality": "Nagymaros", "street": "Váci út"},
        "Törökbálint Bajor Gizi utca": {
            "municipality": "Törökbálint",
            "district": "KEMPELEN FARKAS KÖRZET",
            "street": "Bajor Gizi utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Domony without district": {"municipality": "Domony"},
        "Unknown street": {
            "municipality": "Törökbálint",
            "district": "KEMPELEN FARKAS KÖRZET",
            "street": "Nincsilyen utca",
        },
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
            "Paks": {
                "confirm": {
                    "en": "Only the garden waste dates are shown for the town of Paks.",
                    "hu": "Paks városnál csak a zöldhulladék dátumai jelennek meg.",
                }
            },
            "Szekszárd": {
                "confirm": {
                    "en": "The mixed waste dates are not shown for Szekszárd.",
                    "hu": "Szekszárdon a vegyes hulladék dátumai nem jelennek meg.",
                }
            },
            "Tamási": {
                "confirm": {
                    "en": "The recycling dates are not shown for the town of Tamási.",
                    "hu": "Tamási városnál a szelektív hulladék dátumai nem jelennek meg.",
                }
            },
            "Fadd": {
                "district": {
                    "en": "'Fadd' adds the mixed waste dates; it does not apply to Dombori.",
                    "hu": (
                        "A „Fadd” a vegyes hulladék dátumait adja hozzá, Domborira nem "
                        "érvényes."
                    ),
                }
            },
        },
        municipality={
            "en": (
                "Choose your settlement. If the collection days differ by district "
                "or street, the next step asks for yours. For Gödöllő, Vác, "
                "Veresegyház, Törökbálint, Őrbottyán and their surroundings, the "
                "other VERTIKAL Group Nyrt. entry in the provider list knows the "  # codespell:ignore vertikal
                "days of each street."
            ),
            "hu": (
                "Válaszd ki a településedet. Ha a gyűjtési napok körzetenként vagy "
                "utcánként eltérnek, a következő lépésben azt is kiválaszthatod. "
                "Gödöllő, Vác, Veresegyház, Törökbálint, Őrbottyán és környékük "
                "utcánkénti napjait a másik VERTIKAL Group Nyrt. szolgáltató ismeri "  # codespell:ignore vertikal
                "a listában."
            ),
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://ugyfelszolgalat-vertikalgroup.hu/lakossagi-ugyfelek (accents "
            "optional, e.g. 'Pincehely').\n\n"
            "'District' is needed only where the calendar has a row per district: "
            "give the full district name as printed (case, accents and punctuation "
            "ignored, partial names do not work), e.g. Domony: 'Domonyvölgy'; "
            "Törökbálint: 'KEMPELEN FARKAS KÖRZET'; Paks: 'Gyapa' or 'Paks' (town: "
            "green waste only); Szekszárd: 'Szekszárd' or 'Társasházak' (no mixed "
            "waste dates); Tamási: 'Fornád', or for the town two names separated by "
            "';', e.g. 'Tamási; Tamási DK-i, ÉK-i terület' (no selective dates); "
            "Fadd: 'Fadd' adds the mixed waste dates (not for Dombori). Leave it "
            "empty to get the list of names.\n\n"
            "Where the mixed-waste day depends on the street (Gödöllő, Vác, "
            "Őrbottyán, Törökbálint), also enter the street as printed in the "
            "calendar's street list (e.g. 'Bajor Gizi utca') to add the mixed-waste "
            "dates; 'District' is needed there too.\n\n"
            "In Dorog enter 'Street' as printed in the 'Dorog utcalista' linked on "
            "the settlement page (an undated list, e.g. 'Attila utca').\n\n"
            "In Nagymaros 'Street' works the same way, as the 'Utcalista' files on "
            "the settlement page print it (e.g. 'Váci út').\n\n"
            "For Gödöllő, Vác, Veresegyház, Törökbálint, Őrbottyán and the villages "
            "around them the 'VERTIKAL Group' source knows the street-level "  # codespell:ignore vertikal
            "schedule."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://ugyfelszolgalat-vertikalgroup.hu/lakossagi-ugyfelek oldalon "
            "szerepel (az ékezetek elhagyhatók), például „Pincehely”.\n\n"
            "A „Körzet” mező csak ott kell, ahol a naptárban körzetenként külön sor "
            "van. A teljes nevet írd be, ahogy a naptárban áll (a kis- és nagybetű, "
            "az ékezet és az írásjel nem számít, de a név egy része nem elég).\n\n"
            "- Domony: „Domonyvölgy”.\n"
            "- Törökbálint: „KEMPELEN FARKAS KÖRZET”.\n"
            "- Paks: „Gyapa” vagy „Paks” (a városnál csak a zöldhulladék jelenik "
            "meg).\n"
            "- Szekszárd: „Szekszárd” vagy „Társasházak” (a vegyes hulladék dátumai "
            "nem jelennek meg).\n"
            "- Tamási: „Fornád”, a városnál pedig két név pontosvesszővel "
            "elválasztva, például „Tamási; Tamási DK-i, ÉK-i terület” (a szelektív "
            "dátumai nem jelennek meg).\n"
            "- Fadd: a „Fadd” a vegyes hulladék dátumait adja hozzá (Domborira nem "
            "érvényes).\n\n"
            "Ha üresen hagyod, megkapod a nevek listáját.\n\n"
            "Ahol a vegyes hulladék napja utcánként más (Gödöllő, Vác, Őrbottyán, "
            "Törökbálint), a dátumokhoz add meg az utcát is, úgy, ahogy a naptár "
            "utcajegyzékében áll, például „Bajor Gizi utca”; itt a „Körzet” is "
            "kell.\n\n"
            "Dorogon az „Utca” mezőt úgy töltsd ki, ahogy a település oldalán lévő "
            "„Dorog utcalista” írja, például „Attila utca” (ezen a listán nincs "
            "dátum).\n\n"
            "Nagymaroson ugyanígy, a település oldalán lévő „Utcalista” fájlok "
            "szerint, például „Váci út”.\n\n"
            "Gödöllő, Vác, Veresegyház, Törökbálint, Őrbottyán és a környező falvak "
            "utcánkénti napjait a „VERTIKAL Group” nevű forrás ismeri."  # codespell:ignore vertikal
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(_SITEMAP_URL, pick=_settlement_page),
            retrievers.Lookup(
                lambda page, **_: page,
                pick=_documents,
            ),
        ),
        targets=lambda source, context: context[1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    # Newest first: it must read, an older year that does not is left out.
    parse = grid.EachCalendar(
        grid.GridCalendarParser(
            street="street", street_lists=f"{tables.LIST_URL}|{tables.PART_URL}"
        ),
        skip_failures_from=1,
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
