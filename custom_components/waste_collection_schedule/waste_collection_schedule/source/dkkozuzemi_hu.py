"""Dunakeszi Közüzemi Nonprofit Kft. (Dunakeszi, Hungary).

The page ``/szelektiv-es-zoldhulladek-korzetek`` has a drop-down of the town's
streets, each naming its district in ``data-area``, and below it a calendar PDF
per district ("Rév utcai körzet szállítási menetrend"), whose file name carries
the year. The PDFs are read by
:class:`~waste_collection_schedule.service.DunakesziCalendar.DunakesziCalendarParser`.

Some streets are listed twice, once per district they run through; for these
the district is needed too. "Fő út páratlan oldal" has a calendar but is missing
from the drop-down, so a district that no listed street names is accepted as
street as well.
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
from waste_collection_schedule.exceptions import (
    Localized,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.service import DunakesziCalendar as dunakeszi
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_PAGE_URL = "https://www.dkkozuzemi.hu/szelektiv-es-zoldhulladek-korzetek"
_CALENDAR = re.compile(r"(.+?)\s+szállítási menetrend", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)")


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The calendars of the street's district from this year on."""
    calendars: dict[str, dict[int, str]] = {}
    for link in parsers.HtmlParser("a[href*='.pdf']")(response):
        name = _CALENDAR.fullmatch(link.get_text(" ", strip=True))
        year = _YEAR.search(str(link["href"]).rsplit("/", 1)[-1])
        if name and year:
            url = urljoin(_PAGE_URL, str(link["href"]))
            calendars.setdefault(name[1], {})[int(year[1])] = url
    streets: dict[str, set[str]] = {}
    for option in parsers.HtmlParser("select#street option[data-area]")(response):
        if area := str(option["data-area"]).strip():
            streets.setdefault(option.get_text(" ", strip=True), set()).add(area)
    if not calendars or not streets:
        raise ValueError(f"no street or calendar list on {response.url}")
    for area in set(calendars).difference(*streets.values()):
        streets[area] = {area}
    # "Duna sor" and "Duna-sor" are two streets in two districts, but equal once
    # normalised: give both names both districts, so that the district is asked.
    merged: dict[str, set[str]] = {}
    for name, found in streets.items():
        streets[name] = merged.setdefault(dunakeszi.street_key(name), found)
        streets[name].update(found)

    areas = lookups.resolve(
        streets,
        params.get("street"),
        argument="street",
        normalize=dunakeszi.street_key,
    )
    wanted = params.get("district")
    if len(areas) == 1:
        # The street tells the district by itself.
        (area,) = areas
    elif wanted:
        by_name = {area: area for area in sorted(areas)}
        area = lookups.resolve(
            by_name, wanted, argument="district", normalize=lookups.normalize_loose
        )
    else:
        raise SourceArgumentRequiredWithSuggestions(
            "district",
            Localized(
                "this street runs through several districts",
                hu="Ez az utca több körzethez tartozik.",
            ),
            sorted(areas),
        )
    try:
        return grid.current_calendars(calendars, area, argument="district")
    except SourceArgumentNotFoundWithSuggestions as error:
        raise ValueError(f"no calendar listed for the district {area}") from error


@final
class Source(BaseSource):
    TITLE = "Dunakeszi Közüzemi Nonprofit Kft."
    DESCRIPTION = (
        "Source for Dunakeszi Közüzemi Nonprofit Kft. waste calendars: "
        "Dunakeszi in Pest county, Hungary."
    )
    URL = "https://www.dkkozuzemi.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Ady Endre u.": {"street": "Ady Endre u."},
        "Csiga köz": {"street": "csiga koz"},
        "Nagykert utca": {"street": "Nagykert utca"},
        "Rákóczi út": {"street": "Rákóczi út", "district": "Határ utcai körzet"},
        "Fő út páratlan oldal": {"street": "Fő út páratlan oldal"},
        "Duna-sor": {"street": "Duna-sor", "district": "Liget utcai körzet"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown street": {"street": "Nincsilyen utca"},
        "Missing district": {"street": "Rákóczi út"},
    }

    PARAMS = (
        cascading_select(
            ("street", field_terms.STREET),
            ("district", field_terms.DISTRICT),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        street={
            "en": (
                "Choose your street. If a part of it (some house numbers or one "
                "side) has an entry of its own and you live there, choose that one."
            ),
            "hu": (
                "Válaszd ki az utcádat. Ha az utca egy része (bizonyos házszámok "
                "vagy az egyik oldala) külön szerepel, és te ott laksz, azt "
                "válaszd."
            ),
        },
        district={
            "en": "This street belongs to two districts. Choose yours.",
            "hu": "Ez az utca két körzethez is tartozik. Válaszd ki a tiédet.",
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street as listed in the drop-down on "
            "https://www.dkkozuzemi.hu/szelektiv-es-zoldhulladek-korzetek (accents "
            "optional, e.g. 'Ady Endre u.'). Where the list has an entry of its own "
            "for some house numbers or one side of the street, enter that one if it "
            "is yours (e.g. 'Tisza u. 31.-119.', 'Fő út páros oldal'). A few "
            "streets run through two districts (e.g. 'Rákóczi út'): for these also "
            "enter 'District', the name the page shows after you choose your "
            "street, e.g. 'Határ utcai körzet'. If it is missing, the error "
            "message lists the names. There are no dates for a new year until the "
            "provider publishes its calendar."
        ),
        "hu": (
            "Az utcát úgy írd be, ahogy a "
            "https://www.dkkozuzemi.hu/szelektiv-es-zoldhulladek-korzetek oldal "
            "legördülő listájában szerepel (az ékezetek elhagyhatók), például „Ady "
            "Endre u.”. Ha a listában bizonyos házszámok vagy az utca egyik oldala "
            "külön szerepel, és te ott laksz, azt írd be, például „Tisza u. "
            "31.-119.” vagy „Fő út páros oldal”. Néhány utca két körzetben is benne "
            "van (például „Rákóczi út”): ezeknél a „Körzet” mezőt is töltsd ki azzal "
            "a névvel, amelyet az oldal az utca kiválasztása után kiír, például "
            "„Határ utcai körzet”. Ha hiányzik, a hibaüzenet felsorolja a neveket. "
            "Az új évre csak azután lesz dátum, hogy a szolgáltató közzéteszi a "
            "naptárát."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_PAGE_URL, pick=_calendars),
        targets=lambda source, calendars: calendars,
    )
    parse = dunakeszi.DunakesziCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            dunakeszi.MIXED: wt.GENERAL_WASTE,
            dunakeszi.SELECTIVE: wt.RECYCLABLES,
            dunakeszi.GREEN: wt.GARDEN_WASTE,
        }
    )
