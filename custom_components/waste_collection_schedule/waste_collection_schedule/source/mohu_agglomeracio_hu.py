"""MOHU BUDAPEST Zrt.: the settlements it serves around Budapest, Hungary.

Every settlement has a page on https://mohubudapest.hu with its calendars as PDFs,
one a year. Next year's calendar is read as soon as it is linked, together with
this year's. :mod:`~waste_collection_schedule.service.MohuBpCalendar` describes the
layouts. Budapest itself has a source of its own (``mohu_bp_hu``).

The mixed waste is a weekday in every calendar, without a word on 1 January, which
is therefore left out where it would be a collection day.
"""

from typing import ClassVar, final

from waste_collection_schedule import field_terms, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service import MohuBpCalendar as mohu
from waste_collection_schedule.service.HuCalendarGrid import GREEN, MIXED, SELECTIVE
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_WEEKDAY_OF_MIXED = {
    "en": "Choose the weekday on which your mixed waste is collected. Your calendar "
    "on https://mohubudapest.hu/szolgaltatasi-terulet.html says which streets have "
    "which.",
    "hu": "Válaszd ki, melyik napon viszik nálad a vegyes hulladékot. Hogy melyik "
    "utcában melyik nap van, a naptárad írja a "
    "https://mohubudapest.hu/szolgaltatasi-terulet.html oldalon.",
}
_ROUNDS_OF_STREET = {
    "en": "Your street is in more than one district, usually by its part. Your "
    "calendar on https://mohubudapest.hu/szolgaltatasi-terulet.html says which part "
    "belongs to which.",
    "hu": "Az utcád több körzethez is tartozik, többnyire szakaszonként. Hogy melyik "
    "szakasz melyikbe esik, a naptárad írja a "
    "https://mohubudapest.hu/szolgaltatasi-terulet.html oldalon.",
}
_PART_OF_TOWN = {
    "en": "The selective waste differs in the two parts of the settlement. Choose "
    "yours.",
    "hu": "A szelektív hulladékot a település két részén más napokon viszik. "
    "Válaszd ki a sajátodat.",
}


@final
class Source(BaseSource):
    TITLE = "MOHU BUDAPEST Zrt. (Szentendre, Pomáz, Fót, Pécel, ...)"
    DESCRIPTION = (
        "Source for MOHU BUDAPEST waste calendars: 21 settlements around Budapest."
    )
    URL = "https://mohubudapest.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Visegrád": {"municipality": "visegrad"},
        "Leányfalu": {
            "municipality": "Leányfalu",
            "district": "Gyulai Pál utcától Tahitótfalu felé eső rész",
        },
        "Szentendre Acél u.": {"municipality": "Szentendre", "street": "Acél u."},
        "Szentendre Őzláb utca": {
            "municipality": "Szentendre",
            "street": "Őzláb utca",
            "district": "SZ1+SZ3; szerda",
        },
        "Budakalász": {
            "municipality": "Budakalász",
            "street": "Arany János utca",
            "district": "kedd",
        },
        "Mogyoród": {"municipality": "Mogyoród", "street": "Ady Endre utca"},
        "Fót": {"municipality": "Fót", "street": "Dózsa György utca"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Szeged"},
        "Unknown street": {"municipality": "Fót", "street": "Nincsilyen utca"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
            ("district", field_terms.DISTRICT),
        ),
    )
    get_choices = SuggestedChoices(settled_by={"district": "street"})

    STEP_HINTS = StepHints(
        places={
            ("Budakalász",): {"district": _WEEKDAY_OF_MIXED},
            ("Leányfalu",): {"district": _PART_OF_TOWN},
            (
                "Csömör",
                "Fót",
                "Kistarcsa",
                "Mogyoród",
                "Nagytarcsa",
                "Pécel",
                "Pomáz",
                "Szentendre",
            ): {"district": _ROUNDS_OF_STREET},
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your settlement. New calendars are found by themselves.\n\n"
            "In Budakalász, Csömör, Fót, Kistarcsa, Mogyoród, Nagytarcsa, Pécel, Pomáz "
            "and Szentendre choose your street too. If the calendar does not name your "
            "street for a waste type, that waste type has no dates.\n\n"
            "'District' is only needed where the street does not tell the day: in "
            "Budakalász it is the weekday of the mixed waste, in Leányfalu the part of "
            "the settlement, elsewhere the district of a street that is in several."
        ),
        "hu": (
            "Válaszd ki a települést. Az új naptárakat a forrás magától megtalálja.\n\n"
            "Budakalászon, Csömörön, Fóton, Kistarcsán, Mogyoródon, Nagytarcsán, "
            "Pécelen, Pomázon és Szentendrén az utcát is válaszd ki. Ha a naptár "
            "valamelyik hulladékfajtánál nem írja az utcádat, annak a hulladékfajtának "
            "nem lesznek dátumai.\n\n"
            "A „Körzet” csak akkor kell, ha az utcából nem derül ki a nap: Budakalászon "
            "ez a vegyes hulladék napja, Leányfalun a településrész, máshol annak az "
            "utcának a körzete, amelyik több körzetben is szerepel."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(mohu.settlement_page, pick=mohu.calendar_links),
        targets=lambda source, context: context,
        fetch=retrievers.Request(lambda link, context, **_: link),
    )
    parse = mohu.CalendarParser()
    transform = ICSTransformer(
        type_value_map={
            MIXED: wt.GENERAL_WASTE,
            SELECTIVE: wt.RECYCLABLES,
            GREEN: wt.GARDEN_WASTE,
        }
    )
