"""MOHU Miskolc Kft. (Gyöngyös and Bélapátfalva area, Heves county, Hungary).

MOHU Miskolc collects in 32 settlements around Gyöngyös and Bélapátfalva (the
Miskolc area itself is served by MiReHu, a different provider). The home page
links one page per year ("A 2027. évi hulladéknaptárak"), whose address
differs from year to year, so the year is read from the link. A year page
links one PDF per settlement, named in the link text: "Abasár" (2026),
"Abasár_Hulladéknaptár2027" (2027). The year pages are read from the current
year on, so next year's calendar is picked up as soon as its page is linked.
Some links of an older year are dead; an older year that cannot be read is
left out as long as the newest calendar can.

Mátrafüred and Mátraháza have their own calendars ("Gyöngyös-Mátrafüred").
The calendar of the town of Gyöngyös ("Gyöngyös – Családi") needs
``district``: "1. körzet" to "5. körzet" for family houses, "Társashát I."
(spelled so in the calendar) or "Társasház II." for blocks of flats. It gives
recyclables and garden waste. With ``street`` as well, the mixed-waste dates
come from the page of weekday paragraphs ("kommunális szállítási napok"). Its
names carry no type and are spelt unevenly, so only a street that reads one
weekday everywhere gets dates; streets listed for blocks of flats get none.
Its dates are taken as printed, including a few that fall on a Sunday.
In Abasár and Bélapátfalva the mixed-waste day depends on the street. Without
``street`` it is not returned there; entering the street (as printed in the
calendar's street list) adds the mixed-waste dates. Bélapátfalva lists its
streets in a two-row table after the calendar; IV. Béla út is listed by the
side of the road and gets none.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
The neighbouring Egri Hulladékgazdálkodási, PEVIK, Jászberényi VV and
REGIO-KOM settlements are published on szelektivkft.hu (source
``szelektivkft_hu``).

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
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://mohumiskolc.hu/"
# ".../a-2027-evi-hulladeknaptarak/", ".../hulladeknaptarak/" ("A 2026. évi ...").
_YEAR_PAGE = re.compile(r"/[^/]*hulladeknaptarak/?$", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")
_CALENDAR = re.compile(r"Hulladeknaptar[^/]*\.pdf$", re.IGNORECASE)
# "Abasár_Hulladéknaptár2027", "Gyöngyös – Családi Hulladéknaptár2027", "Tar,".
_NOT_A_NAME = re.compile(
    r"[_\s]*Hulladéknaptár\s*20\d\d|\s*[-–]\s*Családi|,\s*$", re.IGNORECASE
)


def _year_pages(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The year pages from this year on (else the newest), newest first."""
    pages: dict[int, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        href = str(anchor["href"])
        if not _YEAR_PAGE.search(href):
            continue
        # The year is in the address or, failing that, in the link text.
        year = _YEAR.search(href.rstrip("/").rsplit("/", 1)[-1]) or _YEAR.search(
            anchor.get_text(" ", strip=True)
        )
        if year:
            pages.setdefault(int(year[1]), urljoin(str(response.url), href))
    if not pages:
        raise ValueError(f"no yearly calendar page linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(pages) if year >= this_year] or [max(pages)]
    return [pages[year] for year in reversed(years)]


def _calendar(response: Any, page: str, pages: list[str], **params: Any) -> str | None:
    """The settlement's PDF on one year page.

    A settlement missing from an older page only has no calendar for that
    year; missing from the newest page it is unknown.
    """
    found: dict[str, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        if not _CALENDAR.search(str(anchor["href"])):
            continue
        name = _NOT_A_NAME.sub("", anchor.get_text(" ", strip=True)).strip()
        if name and not name.isdigit():
            url = urljoin(str(response.url), str(anchor["href"]))
            found.setdefault(name, url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    try:
        return lookups.resolve(
            found,
            params.get("municipality"),
            argument="municipality",
            normalize=lookups.normalize_loose,
        )
    except SourceArgumentNotFoundWithSuggestions:
        if page == pages[0]:
            raise
        return None


@final
class Source(BaseSource):
    TITLE = "MOHU Miskolc Kft."
    DESCRIPTION = (
        "Source for MOHU Miskolc Kft. waste calendars: settlements around "
        "Gyöngyös and Bélapátfalva in Heves and Nógrád county, Hungary."
    )
    URL = "https://mohumiskolc.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Visonta": {"municipality": "Visonta"},
        "Gyöngyöspata": {"municipality": "gyongyospata"},
        "Balaton (2026 link dead)": {"municipality": "Balaton"},
        "Abasár Aba tér": {"municipality": "Abasár", "street": "Aba tér"},
        "Bélapátfalva Sport u.": {"municipality": "Bélapátfalva", "street": "Sport u."},
        "Gyöngyös 3. körzet": {"municipality": "Gyöngyös", "district": "3. körzet"},
        "Gyöngyös Adácsi utca": {
            "municipality": "Gyöngyös",
            "district": "5. körzet",
            "street": "Adácsi utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Miskolc"},
        "Unknown street": {"municipality": "Abasár", "street": "Nincsilyen utca"},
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
            "Gyöngyös": {
                "district": {
                    "en": (
                        "The numbered districts are for family houses, the 'Társasház' "
                        "lines for blocks of flats."
                    ),
                    "hu": (
                        "A számozott körzetek a családi házakra vonatkoznak, a „Társasház” "
                        "sorok a társasházakra."
                    ),
                },
                "street": {
                    "en": (
                        "Streets the calendar lists under several days have no mixed waste "
                        "dates."
                    ),
                    "hu": (
                        "Azoknál az utcáknál, amelyek a naptárban több napnál is "
                        "szerepelnek, a vegyes hulladék dátumai nem jelennek meg."
                    ),
                },
            },
        },
        municipality={
            "en": (
                "Choose your settlement. Mátrafüred and Mátraháza have entries of "
                "their own, 'Gyöngyös-Mátrafüred' and 'Gyöngyös-Mátraháza'. If the "
                "collection days differ by district or street, the next step asks "
                "for yours."
            ),
            "hu": (
                "Válaszd ki a településedet. Mátrafüred és Mátraháza külön "
                "szerepel, „Gyöngyös-Mátrafüred” és „Gyöngyös-Mátraháza” néven. Ha "
                "a gyűjtési napok körzetenként vagy utcánként eltérnek, a következő "
                "lépésben azt is kiválaszthatod."
            ),
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on the current year's "
            "'hulladéknaptárak' page of https://mohumiskolc.hu (accents optional, "
            "e.g. 'Visonta'). Mátrafüred and Mátraháza have their own calendars: "
            "'Gyöngyös-Mátrafüred', 'Gyöngyös-Mátraháza'.\n\n"
            "For the town of Gyöngyös enter 'District' as the calendar prints it: "
            "'1. körzet' to '5. körzet' (family houses, see the street list on page "
            "1), 'Társashát I.' or 'Társasház II.' (blocks of flats). Add 'Street' "
            "as printed in the list of weekdays (e.g. 'Adácsi utca') for the mixed "
            "waste dates; streets listed there on several days, or with blocks of "
            "flats, get none. Leave 'District' empty elsewhere.\n\n"
            "In Abasár and Bélapátfalva the mixed waste day depends on the street: "
            "enter the street as printed in the calendar's street list (e.g. 'Aba "
            "tér') to add the mixed waste dates."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://mohumiskolc.hu oldalon, az "
            "idei „hulladéknaptárak” oldalon szerepel (az ékezetek elhagyhatók), "
            "például „Visonta”. Mátrafürednek és Mátraházának saját naptára van: "
            "„Gyöngyös-Mátrafüred”, „Gyöngyös-Mátraháza”.\n\n"
            "Gyöngyös városnál a „Körzet” mezőt úgy töltsd ki, ahogy a naptárban "
            "áll: „1. körzet” – „5. körzet” (családi házak, az utcajegyzék az 1. "
            "oldalon van), illetve „Társashát I.” vagy „Társasház II.” "
            "(társasházak; az elsőt a naptár írja így). A vegyes hulladék "
            "dátumaihoz az „Utca” mezőt is töltsd ki, úgy, ahogy a hétköznapok "
            "listájában áll, például „Adácsi utca”. Azok az utcák, amelyek ott több "
            "napnál is szerepelnek, vagy társasház is van bennük, nem kapnak vegyes "
            "dátumot. Máshol hagyd üresen a „Körzet” mezőt.\n\n"
            "Abasáron és Bélapátfalván a vegyes hulladék napja utcánként más: a "
            "dátumokhoz add meg az utcát úgy, ahogy a naptár utcajegyzékében áll, "
            "például „Aba tér”."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_year_pages),
        targets=lambda source, pages: pages,
        fetch=retrievers.Request(
            lambda page, pages, pdf, **_: pdf,
            before=(retrievers.Lookup(lambda page, pages, **_: page, pick=_calendar),),
            when=lambda page, pages, pdf, **_: pdf is not None,
            raise_for_status=False,
        ),
    )
    # The newest calendar (first) must read; an older year's dead link is skipped.
    parse = parsers.EachResponse(
        grid.GridCalendarParser(street="street"), skip_failures_from=1
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
