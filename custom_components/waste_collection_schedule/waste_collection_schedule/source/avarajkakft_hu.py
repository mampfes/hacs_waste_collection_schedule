"""AVAR AJKA Városgazdálkodási és Hulladékgazdálkodási Közszolgáltató Nonprofit Kft. (Ajka, Veszprém county, Hungary).

The calendar article lists one link per settlement, the link text being the
settlement's name; the file name carries the year
(``/images/8497_adorjanhaza_hulladeknaptar2027.pdf``). Only one year is
listed at a time. The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Ajka and Devecser print one row per district (Ajka: "SZ1".."SZ4" for the
selective and "Z1".."Z4" for the green waste round; Devecser: "SZ1" / "SZ2"
for the selective and "V1" / "V2" for the mixed waste round; the streets of
each district are listed on the calendar's second page), chosen with the
optional ``district`` parameter: the full printed name of one district per
round, separated by ";" (Ajka's green waste districts are "Z1 és Z3" and
"Z2 és Z4"). Ajka's calendar prints no mixed waste day; it points to a
separate street by street table ("Ajka - vegyes, háztartási hulladék", read by
:func:`~waste_collection_schedule.service.HuStreetTable.read_column_table`),
fetched when ``street`` is given. It is the provider's stated source, an
undated list headed with a year. It lists family houses "(egyéni)" and blocks of
flats "(társasházak)" and house ranges separately, so ``street`` must be the
name exactly as printed, with that addition.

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
from waste_collection_schedule.step_hints import STREETS_IN_CALENDAR, StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = (
    "https://avarajkakft.hu/component/content/article/9-hl/147-hulladeknaptarak.html"
)
_YEAR = re.compile(r"hulladeknaptar[_-]?(20\d\d)[^/]*\.pdf$", re.IGNORECASE)
# Ajka's street table of mixed waste days: not a calendar.
_STREET_TABLE = re.compile(r"haztartasi", re.IGNORECASE)
_STREET_LISTS = r"haztartasi[^/]*\.pdf"


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars: "<a href=...2027.pdf>Adorjánháza</a>"."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        href = str(anchor["href"])
        year = _YEAR.search(href)
        # "Ajka - hulladék naptár" -> "Ajka".
        name = anchor.get_text(" ", strip=True).split(" - ")[0].strip()
        if year and name and not _STREET_TABLE.search(href):
            url = urljoin(str(response.url), href)
            found.setdefault(name, {}).setdefault(int(year[1]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    urls = grid.current_calendars(found, params.get("municipality"))
    if params.get("street"):
        urls.extend(_street_tables(response, params.get("municipality")))
    return urls


def _street_tables(response: Any, settlement: object) -> list[str]:
    """The settlement's street table ("Ajka - vegyes, háztartási hulladék")."""
    wanted = lookups.normalize_loose(str(settlement or ""))
    return [
        urljoin(str(response.url), str(anchor["href"]))
        for anchor in parsers.HtmlParser("a[href]")(response)
        if _STREET_TABLE.search(str(anchor["href"]))
        and lookups.normalize_loose(anchor.get_text(" ", strip=True).split(" - ")[0])
        == wanted
    ]


@final
class Source(BaseSource):
    TITLE = "AVAR AJKA Városgazdálkodási és Hulladékgazdálkodási Közszolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for AVAR AJKA Városgazdálkodási és Hulladékgazdálkodási Közszolgáltató Nonprofit Kft. waste calendars: Ajka, Devecser "
        "and the surrounding settlements in Veszprém county, Hungary."
    )
    URL = "https://www.avarajkakft.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Adorjánháza": {"municipality": "Adorjánháza"},
        "Úrkút": {"municipality": "urkut"},
        "Devecser SZ2, V2": {"municipality": "Devecser", "district": "SZ2; V2"},
        "Ajka SZ1, Z1 és Z3": {"municipality": "Ajka", "district": "SZ1; Z1 és Z3"},
        "Ajka Ady Endre utca": {
            "municipality": "Ajka",
            "district": "SZ1; Z1 és Z3",
            "street": "Ady Endre utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Ajka without district": {"municipality": "Ajka"},
        "Ajka unknown street": {
            "municipality": "Ajka",
            "district": "SZ1; Z1 és Z3",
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
            "Ajka": {
                "district": STREETS_IN_CALENDAR,
                "street": {
                    "en": (
                        "'(egyéni)' stands for family houses, '(társasházak)' for blocks of "
                        "flats."
                    ),
                    "hu": (
                        "Az „(egyéni)” a családi házakat jelöli, a „(társasházak)” a "
                        "társasházakat."
                    ),
                },
            },
            "Devecser": {"district": STREETS_IN_CALENDAR},
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'Hulladéknaptárak' on "
            "https://www.avarajkakft.hu (accents optional, e.g. 'Adorjánháza').\n\n"
            "Leave 'District' empty except in Ajka and Devecser, whose calendar "
            "lists the streets of each district on its second page. Enter both "
            "district names in full, as printed, separated by ';': in Ajka the "
            "selective ('SZ1' .. 'SZ4') and the green waste district ('Z1 és Z3' or "
            "'Z2 és Z4'), e.g. 'SZ1; Z1 és Z3'; in Devecser the selective and the "
            "mixed waste district, e.g. 'SZ1; V1' or 'SZ2; V2'.\n\n"
            "For Ajka's mixed waste days enter 'Street' exactly as printed in the "
            "'Ajka - vegyes, háztartási hulladék' table (an undated list), "
            "including '(egyéni)', '(társasházak)' or a house range, e.g. 'Ady "
            "Endre utca' or 'Alkotmány utca (egyéni)'."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.avarajkakft.hu oldalon a "
            "„Hulladéknaptárak” alatt szerepel (az ékezetek elhagyhatók), például "
            "„Adorjánháza”.\n\n"
            "A „Körzet” mezőt hagyd üresen, kivéve Ajkán és Devecserben: ott a "
            "naptár második oldala sorolja fel a körzetek utcáit. Mindkét körzetet "
            "teljes névvel, pontosvesszővel elválasztva add meg. Ajkán ez a "
            "szelektív („SZ1” – „SZ4”) és a zöldhulladék körzete („Z1 és Z3” vagy "
            "„Z2 és Z4”), például „SZ1; Z1 és Z3”. Devecserben a szelektív és a "
            "vegyes hulladék körzete: „SZ1; V1” vagy „SZ2; V2”.\n\n"
            "Az ajkai vegyes hulladék napjaihoz az „Utca” mezőt is töltsd ki, "
            "pontosan úgy, ahogy az „Ajka - vegyes, háztartási hulladék” "
            "táblázatban áll (ezen a listán nincs dátum), az „(egyéni)” vagy "
            "„(társasházak)” jelöléssel, illetve a házszámokkal együtt, például "
            "„Ady Endre utca” vagy „Alkotmány utca (egyéni)”."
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
