"""STKH Sopron és Térsége Nonprofit Kft. (Sopron, Hungary).

STKH serves Sopron and about 225 settlements in north-western Hungary.
Each has a page under https://stkh.hu/hulladeknaptar/ with its calendars as PDFs:
one a half-year or year, and in the towns one per waste type or a street list
beside it. The settlements come from the site's own index (WordPress' REST
interface, a hundred to a page), so nothing has to be updated here when a new
calendar or settlement is added. Next year's calendars are read as soon as they
are linked.

:mod:`~waste_collection_schedule.service.StkhCalendar` describes the layouts.

The mixed waste is a weekday in most calendars, without a word on 1 January,
which is therefore left out there.
"""

from typing import ClassVar, final

from waste_collection_schedule import field_terms, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select, text_field
from waste_collection_schedule.service import StkhCalendar as stkh
from waste_collection_schedule.service.HuCalendarGrid import GREEN, MIXED, SELECTIVE
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = "https://stkh.hu/wp-json/wp/v2/settlements"
_PER_PAGE = 100


def _index_page(number: int) -> retrievers.Lookup:
    """One page of the settlement index; only asked for after a full one."""
    return retrievers.Lookup(
        _INDEX_URL,
        params=lambda *_, **__: {
            "per_page": _PER_PAGE,
            "page": number,
            "_fields": "title,link",
        },
        when=lambda *pages, url=None, **_: (
            not url and (not pages or len(pages[-1] or ()) == _PER_PAGE)
        ),
        pick=stkh.settlements,
    )


_WEEKDAY_OF_MIXED = {
    "en": "Choose the weekday on which your mixed waste is collected. Your calendar "
    "on https://stkh.hu/hulladeknaptar/ says which streets have which.",
    "hu": "Válaszd ki, melyik napon viszik nálad a vegyes hulladékot. Hogy melyik "
    "utcában melyik nap van, a naptárad írja a https://stkh.hu/hulladeknaptar/ "
    "oldalon.",
}

_ROUNDS_OF_STREET = {
    "en": "Your street is in more than one round, usually by house number. V is the "
    "mixed, SZ the selective and Z the garden waste; your calendar on "
    "https://stkh.hu/hulladeknaptar/ says which house numbers belong to which.",
    "hu": "Az utcád több körzethez is tartozik, többnyire házszám szerint. V a vegyes, "
    "SZ a szelektív, Z a zöldhulladék; hogy melyik házszám melyikbe esik, a naptárad "
    "írja a https://stkh.hu/hulladeknaptar/ oldalon.",
}


@final
class Source(BaseSource):
    TITLE = "STKH Sopron és Térsége Nonprofit Kft."
    DESCRIPTION = (
        "Source for STKH waste calendars: Sopron and about 225 settlements in "
        "north-western Hungary."
    )
    URL = "https://www.stkh.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@markvp"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Újkér": {"municipality": "Újkér"},
        "Újkér 2027": {
            "url": "https://stkh.hu/wp-content/uploads/2026/12/9472_Ujker_Hulladeknaptar2027.pdf"
        },
        "Répcelak kedd": {"municipality": "repcelak", "district": "kedd"},
        "Csepreg Ady Endre u.": {"municipality": "Csepreg", "street": "Ady Endre u."},
        "Kőszeg Bem József u.": {"municipality": "Kőszeg", "street": "Bem József u."},
        "Szentgotthárd Kossuth Lajos utca Z1": {
            "municipality": "Szentgotthárd",
            "street": "Kossuth Lajos utca",
            "district": "Z1",
        },
        "Kapuvár Akácfa utca": {"municipality": "Kapuvár", "street": "Akácfa utca"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Szeged"},
        "Unknown street": {"municipality": "Csepreg", "street": "Nincsilyen utca"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
            ("district", field_terms.DISTRICT),
        ),
        # The only parameter there was; still read where it is set.
        text_field("url", "Calendar PDF URL", optional=True),
    )
    get_choices = SuggestedChoices(settled_by={"district": "street"})

    STEP_HINTS = StepHints(
        places={
            ("Fertőboz", "Fertőszentmiklós", "Répcelak"): {
                "district": _WEEKDAY_OF_MIXED
            },
            (
                "Bük",
                "Celldömölk",
                "Csepreg",
                "Ják",
                "Kapuvár",
                "Körmend",
                "Kőszeg",
                "Sárvár",
                "Sopron",
                "Szentgotthárd",
                "Vép",
            ): {"district": _ROUNDS_OF_STREET},
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on https://stkh.hu/hulladeknaptar/ "
            "(accents optional). New calendars are found by themselves.\n\n"
            "In the towns enter your street too, as the calendar's street list writes "
            "it: Bük, Celldömölk, Csepreg, Ják, Kapuvár, Körmend, Kőszeg, Sárvár, "
            "Sopron, Szentgotthárd and Vép. If a waste type's list does not name your "
            "street, that waste type has no dates.\n\n"
            "'District' is only needed where the street does not tell the round: the "
            "round's code ('V2' mixed, 'SZ1' selective, 'Z1' garden waste) or the "
            "weekday of the mixed waste ('kedd'), several separated by ';'. In "
            "Fertőboz, Fertőszentmiklós and Répcelak it is the weekday of the mixed "
            "waste.\n\n"
            "The link to the calendar PDF is not needed any more. A link set earlier is still "
            "read, but only has the dates of its own year."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://stkh.hu/hulladeknaptar/ oldalon "
            "szerepel (az ékezetek elhagyhatók). Az új naptárakat a forrás magától "
            "megtalálja.\n\n"
            "A városokban az utcát is add meg, úgy, ahogy a naptár utcalistája írja: "
            "Bük, Celldömölk, Csepreg, Ják, Kapuvár, Körmend, Kőszeg, Sárvár, Sopron, "
            "Szentgotthárd és Vép. Ha valamelyik hulladékfajta listájában nincs benne "
            "az utcád, annak a hulladékfajtának nem lesznek dátumai.\n\n"
            "A „Körzet” csak akkor kell, ha az utcából nem derül ki: a körzet jele "
            "(„V2” vegyes, „SZ1” szelektív, „Z1” zöldhulladék) vagy a vegyes hulladék "
            "napja („kedd”), több esetén pontosvesszővel elválasztva. Fertőbozon, "
            "Fertőszentmiklóson és Répcelakon ez a vegyes hulladék napja.\n\n"
            "A naptár PDF-jének linkjére már nincs szükség. A korábban beállított "
            "link továbbra is működik, de csak a saját évének dátumai vannak benne."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            *(_index_page(number) for number in range(1, 5)),
            retrievers.Lookup(
                stkh.settlement_page,
                when=lambda *_, url=None, **__: not url,
                pick=stkh.calendar_links,
            ),
        ),
        targets=lambda source, context: context[-1] or [source.params["url"]],
        fetch=retrievers.Request(lambda link, context, **_: link),
    )
    parse = stkh.SettlementCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            MIXED: wt.GENERAL_WASTE,
            SELECTIVE: wt.RECYCLABLES,
            GREEN: wt.GARDEN_WASTE,
        }
    )
