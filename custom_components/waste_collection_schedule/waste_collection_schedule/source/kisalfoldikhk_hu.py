"""Kisalföldi Hulladékgazdálkodási Nonprofit Kft. (Mosonmagyaróvár, Hungary).

The calendar page lists one calendar per settlement and year in two forms: a
plain list of PDF links named by the settlement under the heading of the year
("2027-es hulladéknaptárak"), and download cards titled "Acsalag
Hulladéknaptár 2026" whose button carries the download address (the address
itself names a misleading year). Settlements sharing a calendar ("Püski,
Dunaremete") are listed under each of their names. The calendars are
MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Mosonmagyaróvár's calendar prints no collection dates (the days depend on the
street and are published as a separate route plan), so the town is rejected.

In Csorna, Levél and Rajka the mixed waste day depends on the street. The
provider publishes a "street | day" web page per town (an undated table, read
by :mod:`~waste_collection_schedule.service.HuStreetTable`); it is fetched when
``street`` is given. A street gets the dates only where its day is one the
calendar prints (Csorna's page also lists Friday streets, which the calendar
does not name: they get none). Rajka's calendar prints two days of the
selective round per month in one cell, which is not read: without a street the
town is rejected, with one only the mixed waste dates are returned.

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
from waste_collection_schedule.exceptions import Localized, SourceArgumentException
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://kisalfoldikhk.hu/hulladeknaptarak/"
# The card title: "Acsalag Hulladéknaptár 2026", "Csorna Hulladéknaptár 2026.".
_CARD_TITLE = re.compile(r"^(.+?)\s+hulladéknaptár\s+(20\d\d)\b", re.IGNORECASE)
# The heading above a plain list: "2027-es hulladéknaptárak".
_HEADING_YEAR = re.compile(r"\b(20\d\d)\b.*hulladéknaptár", re.IGNORECASE)
# The one-time token the page adds to every download address.
_REFRESH = re.compile(r"&refresh=\w+")
# The "street | day" pages (linked from the site's "Kommunális hulladékszállítási
# napok" overview); only these towns' calendars leave the day to the street.
_STREET_PAGE = (
    "https://kisalfoldikhk.hu/{}-kommunalis-hulladekszallitasi-napok-utca-bontasban/"
)
_STREET_TOWNS = {"csorna": "csorna", "level": "level", "rajka": "rajka"}
_STREET_LISTS = r"utca-bontasban/?$"
# The seat's calendar has no dates: "a 2026. évben megszokott napok szerint".
_NO_DATES = {"mosonmagyarovar"}


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars from the year lists and the download cards."""
    wanted = params.get("municipality")
    if lookups.normalize_loose(wanted) in _NO_DATES:
        raise SourceArgumentException(
            "municipality",
            Localized(
                f"The calendar of {wanted} prints no collection dates (the days "
                "depend on the street); it is not supported.",
                hu=f"A(z) „{wanted}” naptárában nincsenek dátumok, mert a napok utcánként "
                "eltérnek, ezért nem használható.",
            ),
        )
    found: dict[str, dict[int, str]] = {}

    def add(names: str, year: str, url: object) -> None:
        # "Püski, Dunaremete": one calendar for both.
        for name in names.split(","):
            if name.strip() and url:
                address = _REFRESH.sub("", urljoin(str(response.url), str(url)))
                found.setdefault(name.strip(), {}).setdefault(int(year), address)

    for card in parsers.HtmlParser("div.card")(response):
        title = card.select_one(".package-title")
        button = card.select_one("a[data-downloadurl]")
        named = _CARD_TITLE.match(title.get_text(" ", strip=True)) if title else None
        if named and button:
            add(named[1], named[2], button["data-downloadurl"])
    for anchor in parsers.HtmlParser("ul > li > a[href]")(response):
        # The list follows its heading; other lists (menus, the footer) do not.
        listing = anchor.find_parent("ul")
        heading = listing.find_previous_sibling("h2") if listing else None
        year = _HEADING_YEAR.search(heading.get_text()) if heading else None
        if year and re.search(r"\.pdf$", str(anchor["href"]), re.IGNORECASE):
            add(anchor.get_text(" ", strip=True), year[1], anchor["href"])
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    urls = grid.current_calendars(found, wanted)
    town = _STREET_TOWNS.get(lookups.normalize_loose(wanted))
    if params.get("street") and town:
        urls.append(_STREET_PAGE.format(town))
    return urls


@final
class Source(BaseSource):
    TITLE = "Kisalföldi Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = (
        "Source for Kisalföldi Hulladékgazdálkodási Nonprofit Kft. waste "
        "calendars: settlements around Mosonmagyaróvár and Csorna in "
        "Győr-Moson-Sopron county, Hungary."
    )
    URL = "https://kisalfoldikhk.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Acsalag": {"municipality": "Acsalag"},
        "Bősárkány": {"municipality": "bosarkany"},
        "Dunaremete": {"municipality": "Dunaremete"},
        "Jánossomorja": {"municipality": "Jánossomorja"},
        "Levél, Akácos": {"municipality": "Levél", "street": "Akácos utca"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Mosonmagyaróvár": {"municipality": "Mosonmagyaróvár"},
        "Levél unknown street": {
            "municipality": "Levél",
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
            "Rajka": {
                "confirm": {
                    "en": "Only the mixed waste dates are shown for Rajka.",
                    "hu": "Rajkán csak a vegyes hulladék dátumai jelennek meg.",
                }
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on "
            "https://kisalfoldikhk.hu/hulladeknaptarak/ (accents optional, e.g. "
            "'Acsalag'). Leave 'District' empty: no calendar published now needs "
            "it. Mosonmagyaróvár is not supported: its calendar prints no dates. In "
            "Csorna, Levél and Rajka enter 'Street' as listed on the provider's "
            "'utca bontásban' page of the town (an undated list) to add the mixed "
            "waste dates, e.g. Levél 'Akácos'. In Rajka this is required and only "
            "mixed waste is returned."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://kisalfoldikhk.hu/hulladeknaptarak/ oldalon szerepel (az ékezetek "
            "elhagyhatók), például „Acsalag”. A „Körzet” mezőt hagyd üresen, a most "
            "közzétett naptárak egyikéhez sem kell. Mosonmagyaróvárt a forrás nem "
            "kezeli, mert a naptárában nincsenek dátumok. Csornán, Levélen és Rajkán "
            "a vegyes hulladék dátumaihoz töltsd ki az „Utca” mezőt is, úgy, ahogy a "
            "szolgáltató „utca bontásban” oldalán áll (ezen a listán nincs dátum), "
            "például Levélen „Akácos”. Rajkán ez kötelező, és ott csak a vegyes "
            "hulladék dátumai jelennek meg."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_CALENDARS_URL, pick=_calendars),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = grid.GridCalendarParser(street="street", street_lists=_STREET_LISTS)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
