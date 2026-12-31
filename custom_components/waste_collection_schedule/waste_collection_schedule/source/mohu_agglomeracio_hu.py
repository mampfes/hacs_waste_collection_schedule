"""MOHU BUDAPEST Zrt.: the settlements it serves around Budapest, Hungary.

Every settlement has a page on https://mohubudapest.hu with its calendars as PDFs,
one a year. Next year's calendar is read as soon as it is linked, together with
this year's. :mod:`~waste_collection_schedule.service.MohuBpCalendar` describes the
layouts. Budapest itself has a source of its own (``mohu_bp_hu``).

Only the printed dates are given: those of the selective and the green waste. The
calendars name nothing but a weekday for the mixed waste.
"""

from typing import ClassVar, final

from waste_collection_schedule import retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality, street
from waste_collection_schedule.service import MohuBpCalendar as mohu
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer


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

    WASTE_TYPES: ClassVar[list] = [wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Visegrád": {"municipality": "visegrad"},
        "Leányfalu": {
            "municipality": "Leányfalu",
            "district": "Gyulai Pál utcától Tahitótfalu felé eső rész",
        },
        "Szentendre Acél u.": {"municipality": "Szentendre", "street": "Acél u."},
        "Csömör Középhegy utca": {
            "municipality": "Csömör",
            "street": "Középhegy utca",
            "district": "III. körzet",
        },
        "Budakalász": {"municipality": "Budakalász", "street": "Arany János utca"},
        "Mogyoród": {"municipality": "Mogyoród", "street": "Ady Endre utca"},
        "Fót": {"municipality": "Fót", "street": "Dózsa György utca"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Szeged"},
        "Unknown street": {"municipality": "Fót", "street": "Nincsilyen utca"},
        "Street in two districts": {
            "municipality": "Csömör",
            "street": "Középhegy utca",
        },
    }

    PARAMS = (municipality(), street(optional=True), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement: Budakalász, Csömör, Dömös, Dunabogdány, Fót, "
            "Isaszeg, Kerepes, Kisoroszi, Kistarcsa, Leányfalu, Mogyoród, Nagytarcsa, "
            "Pécel, Pilisszentlászló, Pócsmegyer, Pomáz, Pusztazámor, Szentendre, "
            "Szigetmonostor, Tahitótfalu or Visegrád. New calendars are found by "
            "themselves.\n\n"
            "In Budakalász, Csömör, Fót, Kistarcsa, Mogyoród, Nagytarcsa, Pécel, Pomáz "
            "and Szentendre enter your street too, as the calendar on "
            "https://mohubudapest.hu writes it. The district is only needed in "
            "Leányfalu and for a street that is in several districts; leave it empty "
            "at first, and the error message lists the possible values.\n\n"
            "Mixed waste is not included, because the calendars print a weekday for it "
            "but no dates. You can add it with the 'static' source."
            + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Írd be a településedet: Budakalász, Csömör, Dömös, Dunabogdány, Fót, "
            "Isaszeg, Kerepes, Kisoroszi, Kistarcsa, Leányfalu, Mogyoród, Nagytarcsa, "
            "Pécel, Pilisszentlászló, Pócsmegyer, Pomáz, Pusztazámor, Szentendre, "
            "Szigetmonostor, Tahitótfalu vagy Visegrád. Az új naptárakat a forrás "
            "magától megtalálja.\n\n"
            "Budakalászon, Csömörön, Fóton, Kistarcsán, Mogyoródon, Nagytarcsán, "
            "Pécelen, Pomázon és Szentendrén az utcát is add meg, úgy, ahogy a "
            "https://mohubudapest.hu oldalon lévő naptár írja. A körzet csak "
            "Leányfalun kell, és annál az utcánál, amelyik több körzetben is szerepel. "
            "Először hagyd üresen, a hibaüzenet felsorolja a lehetséges értékeket.\n\n"
            "A vegyes hulladék nincs benne, mert ahhoz a naptárak csak a hét napját "
            "írják, dátumokat nem. A „static” forrással veheted fel."
            + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(mohu.settlement_page, pick=mohu.calendar_links),
        targets=lambda source, links: links,
        fetch=retrievers.Request(lambda link, links, **_: link),
    )
    parse = mohu.CalendarParser()
    transform = ICSTransformer(
        type_value_map={
            mohu.SELECTIVE: wt.RECYCLABLES,
            mohu.GREEN: wt.GARDEN_WASTE,
        }
    )
