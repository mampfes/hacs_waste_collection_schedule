"""PELSO-KOM Nonprofit Kft. (Lengyeltóti, Somogy county, Hungary).

The "Hulladékgyűjtési naptárak" page links three settlement lists per year
("Települések A-F", "G-P", "S-Z"; the year is in the address:
``/2027-telepulesek-a-f/``). Each list is a paginated WordPress Download
Manager listing, ten settlements a page, naming the settlement and its
download address. The list for the settlement's initial is read page by page
until the settlement is found, for every year from the current one on.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
The resort towns on the lake shore print their mixed waste days as a table
of date ranges with one or more weekdays each; every weekday listed for a range
is read as a collection day (the PDFs print no further explanation). Three of
these calendars have two such tables, chosen with the ``district`` parameter:
"Balatonboglár" or "Szőlőskislak", "Balatonlelle" or "Irmapuszta, Rádpuszta",
"Balatonfenyves" or "Imremajor". Without it such a calendar is read without the
mixed waste round, so the parser and the retrieve branch depend on whether a
district was entered. Tab's "KEDD, PÉNTEK" (no date ranges) is not read.

The bulky waste day comes from the provider's one list for all settlements, by
:mod:`~waste_collection_schedule.service.PelsoBulky`.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, NamedTuple, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality, street
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service import PelsoBulky as bulky
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://pelsokom.hu/"
# The menu entry of the page linking the settlement lists.
_MENU_ENTRY = "hulladekgyujtesi naptarak"
# "/2027-telepulesek-a-f/": the year and the range of initials.
_LISTING = re.compile(r"/(20\d\d)-telepulesek-([a-z])-([a-z])/?$")
# A listing has ten settlements a page; pages read after the first.
_FURTHER_PAGES = 5


class _Page(NamedTuple):
    """What one listing page says about the wanted settlement."""

    download: str | None
    next_page: str | None
    names: tuple[str, ...]


def _index_page(response: Any, *_keys: Any, **_params: Any) -> str:
    """The page linking the settlement lists, from the site menu."""
    for anchor in parsers.HtmlParser("a[href]")(response):
        if lookups.normalize_loose(anchor.get_text(" ", strip=True)) == _MENU_ENTRY:
            return urljoin(str(response.url), str(anchor["href"]))
    raise ValueError(f"no calendar page linked on {response.url}")


def _listings(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The lists holding the settlement's initial, from this year on."""
    wanted = lookups.normalize_loose(params.get("municipality") or "")
    by_year: dict[int, dict[tuple[str, str], str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        url = urljoin(str(response.url), str(anchor["href"]))
        listing = _LISTING.search(url)
        if listing:
            letters = (listing[2], listing[3])
            by_year.setdefault(int(listing[1]), {}).setdefault(letters, url)
    if not by_year:
        raise ValueError(f"no settlement list linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    found = [
        url
        for year in years
        for (first, last), url in by_year[year].items()
        if first <= wanted[:1] <= last
    ]
    if not found:
        raise SourceArgumentNotFound("municipality", params.get("municipality"))
    return found


def _settlement(
    response: Any, _listing: Any, _lists: Any, *earlier: Any, **params: Any
) -> _Page:
    """The settlement's download on one page of a list, or the next page."""
    wanted = lookups.normalize_loose(params.get("municipality") or "")
    names = [name for page in earlier if page is not None for name in page.names]
    download = None
    for title in parsers.HtmlParser(".package-title a")(response):
        name = title.get_text(" ", strip=True)
        names.append(name)
        card = title.find_parent(class_="card")
        link = card.select_one("[data-downloadurl]") if card else None
        if link is not None and lookups.normalize_loose(name) == wanted:
            # The "refresh" token is not needed to download.
            address = re.sub(r"&refresh=[^&]*", "", str(link["data-downloadurl"]))
            download = download or urljoin(str(response.url), address)
    if len(names) == sum(len(page.names) for page in earlier if page is not None):
        raise ValueError(f"no settlement listed on {response.url}")
    following = parsers.HtmlParser("a.next.page-numbers[href]")(response)
    next_page = (
        urljoin(str(response.url), str(following[0]["href"])) if following else None
    )
    return _Page(download, next_page, tuple(names))


def _next_page(_listing: Any, _lists: Any, *pages: Any, **_params: Any) -> str | None:
    """The page to read next, while the settlement has not been found."""
    last = pages[-1]
    return None if last is None or last.download else last.next_page


def _download(_listing: Any, _lists: Any, *pages: Any, **params: Any) -> str:
    read = [page for page in pages if page is not None]
    for page in read:
        if page.download:
            return page.download
    if read[-1].next_page:
        raise ValueError(f"the settlement list continues after {read[-1].next_page}")
    raise SourceArgumentNotFoundWithSuggestions(
        "municipality", params.get("municipality"), sorted(read[-1].names)
    )


def _has_district(**params: Any) -> bool:
    return bool(str(params.get("district") or "").strip())


def _no_district(**params: Any) -> bool:
    return not _has_district(**params)


_CALENDARS = retrievers.FanOutRetriever(
    prepare=retrievers.Chain(
        retrievers.Lookup(_HOME_URL, pick=_index_page),
        retrievers.Lookup(lambda index, **_: index, pick=_listings),
    ),
    targets=lambda source, context: context[1],
    fetch=retrievers.Request(
        _download,
        before=(
            retrievers.Lookup(lambda listing, *_, **__: listing, pick=_settlement),
            *(
                retrievers.Lookup(
                    _next_page,
                    when=lambda *found, **_: _next_page(*found) is not None,
                    pick=_settlement,
                ),
            )
            * _FURTHER_PAGES,
        ),
    ),
)


_RETRIEVE = retrievers.Together(_CALENDARS, bulky.LIST)


@final
class Source(BaseSource):
    TITLE = "PELSO-KOM Nonprofit Kft."
    DESCRIPTION = (
        "Source for PELSO-KOM Nonprofit Kft. waste calendars: Lengyeltóti, "
        "Tab, Fonyód, Balatonlelle, Balatonboglár and the surrounding "
        "settlements south of Lake Balaton in Somogy county, Hungary."
    )
    URL = "https://www.pelsokom.hu"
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
        "Andocs": {"municipality": "Andocs"},
        "Somogyacsa": {"municipality": "Somogyacsa"},
        "Törökkoppány": {"municipality": "torokkoppany"},
        "Balatonfenyves Imremajor": {
            "municipality": "Balatonfenyves",
            "district": "Imremajor",
        },
        "Balatonlelle street": {
            "municipality": "Balatonlelle",
            "street": "Petőfi Sándor utca",
        },
    }

    PARAMS = (municipality(), district(optional=True), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as named in the settlement lists under "
            "'Hulladékgyűjtési naptárak' on https://pelsokom.hu (accents "
            "optional, e.g. 'Andocs'). Lake shore calendars list mixed waste days "
            "by season; every weekday listed is included. For Balatonboglár, "
            "Balatonlelle and Balatonfenyves, enter as 'District' the heading of "
            "your area's table ('Balatonboglár' or 'Szőlőskislak', 'Balatonlelle' "
            "or 'Irmapuszta, Rádpuszta', 'Balatonfenyves' or 'Imremajor'), "
            "otherwise no mixed waste dates are given. Tab's mixed waste days are "
            "not included. The bulky waste day of the provider's list is returned too; "
            "where it differs by district, enter your 'Street' (Balatonkeresztúr, "
            "Balatonboglár, Balatonfenyves, Balatonlelle) or the district "
            "'Imremajor' or 'Szőlőskislak'. A street that is in two districts "
            "gets no day." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://pelsokom.hu oldalon a "
            "„Hulladékgyűjtési naptárak” alatti listákban szerepel (az ékezetek "
            "elhagyhatók), például „Andocs”. A Balaton-parti naptárak évszakonként "
            "adják meg a vegyes hulladék napjait; a forrás minden felsorolt napot "
            "megjelenít. Balatonbogláron, Balatonlellén és Balatonfenyvesen a "
            "„Körzet” mezőbe a területed táblázatának címét írd be („Balatonboglár” "
            "vagy „Szőlőskislak”, „Balatonlelle” vagy „Irmapuszta, Rádpuszta”, "
            "„Balatonfenyves” vagy „Imremajor”), különben a vegyes hulladék dátumai "
            "nem jelennek meg. Tab vegyes hulladékos napjait a forrás nem "
            "tartalmazza. A szolgáltató listájában szereplő lomtalanítási napot is "
            "megkapod. Ahol körzetenként eltér, ott add meg az utcádat "
            "(Balatonkeresztúr, Balatonboglár, Balatonfenyves, Balatonlelle), "
            "vagy az „Imremajor”, illetve a „Szőlőskislak” körzetet. Ha az utcád "
            "két körzethez is tartozik, nem jelenik meg nap." + PROVIDER_FINDER["hu"]
        ),
    }

    # One download, read with or without a zone: without one the parser must
    # not ask for it, the main town being read today without any.
    retrieve = retrievers.FallbackRetriever(
        retrievers.Branch("zone", _RETRIEVE, when=_has_district),
        retrievers.Branch("town", _RETRIEVE, when=_no_district),
    )
    parse = parsers.FirstNonEmptyBranch(
        {
            "zone": bulky.WithBulkyList(grid.GridCalendarParser()),
            "town": bulky.WithBulkyList(grid.GridCalendarParser(district=None)),
        }
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            BULKY: wt.BULKY_WASTE,
        }
    )
