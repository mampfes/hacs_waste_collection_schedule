"""MOHU BUDAPEST Zrt.: the settlements it serves around Budapest, Hungary.

Every settlement has a page on https://mohubudapest.hu with its calendars as PDFs,
one a year. Next year's calendar is read as soon as it is linked, together with
this year's. :mod:`~waste_collection_schedule.service.MohuBpCalendar` describes the
layouts. Budapest itself has a source of its own (``mohu_bp_hu``).

The dates of the selective and the green waste are printed; the mixed waste is
collected every week on the weekday the calendar names for the address.

Where the provider's yearly bulky waste page gives a whole settlement one day
(Pusztazámor), it is returned too, see
:mod:`~waste_collection_schedule.service.HuBulkyPages`; elsewhere bulky waste is
collected on request.
"""

import dataclasses
from typing import ClassVar, final

from waste_collection_schedule import field_terms, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    district,
    dropdown,
    municipality,
    street,
)
from waste_collection_schedule.service import HuBulkyPages as bulky
from waste_collection_schedule.service import MohuBpCalendar as mohu
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

# The standard help text ("the default sector") does not apply: the HOWTO explains it.
_SECTOR = dataclasses.replace(field_terms.WASTE_SECTOR, descriptions={})


@final
class Source(BaseSource):
    TITLE = "MOHU BUDAPEST Zrt. (Szentendre, Csömör, Fót, Pécel, ...)"
    DESCRIPTION = (
        "Source for MOHU BUDAPEST waste calendars: 21 settlements around Budapest."
    )
    URL = "https://mohubudapest.hu"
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
        "Szentendre street under two weekdays": {
            "municipality": "Szentendre",
            "street": "Hajnal utca",
            "waste_sector": "Hétfő",
        },
        "Mogyoród": {"municipality": "Mogyoród", "street": "Ady Endre utca"},
        "Fót": {"municipality": "Fót", "street": "Dózsa György utca"},
        "Pusztazámor": {"municipality": "Pusztazámor"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Szeged"},
        "Unknown street": {"municipality": "Fót", "street": "Nincsilyen utca"},
        "Street in two districts": {
            "municipality": "Csömör",
            "street": "Középhegy utca",
        },
    }

    PARAMS = (
        municipality(),
        street(optional=True),
        district(optional=True),
        dropdown("waste_sector", list(mohu.WEEKDAYS), label=_SECTOR, optional=True),
    )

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
            "The mixed waste's weekday is found from your street. Some streets, mostly "
            "in Pomáz and Szentendre, are missing from the provider's list or stand "
            "under two weekdays. If your calendar has no mixed waste, choose its "
            "weekday as the waste sector (Hétfő is Monday, Kedd Tuesday, Szerda "
            "Wednesday, Csütörtök Thursday, Péntek Friday).\n\n"
            "A bulky waste day is only given where the provider publishes one for "
            "the whole settlement (Pusztazámor); elsewhere it is collected on "
            "request." + PROVIDER_FINDER["en"]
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
            "A vegyes hulladék napját a forrás az utcádból találja meg. Néhány utca, "
            "főleg Pomázon és Szentendrén, nincs benne a szolgáltató listájában, vagy "
            "két naphoz is be van írva. Ha a naptáradból hiányzik a vegyes, válaszd ki "
            "a napját a vegyes hulladék körzeténél.\n\n"
            "Lomtalanítási nap csak ott jelenik meg, ahol a szolgáltató az egész "
            "településnek egy közös napot hirdet (Pusztazámor); máshol "
            "bejelentésre viszik el a lomot." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.Together(
        retrievers.FanOutRetriever(
            prepare=retrievers.Lookup(mohu.settlement_page, pick=mohu.calendar_links),
            targets=lambda source, links: links,
            fetch=retrievers.Request(
                lambda link, links, **_: link,
                optional=lambda link, links, **_: mohu.has_only_old_lists(link),
            ),
        ),
        bulky.MOHU_PAGE,
    )
    parse = bulky.WithBulkyPages(
        mohu.CalendarParser(),
        is_bulky=bulky.is_mohu_page,
        days=bulky.mohu_days(mohu.SETTLEMENTS),
    )
    transform = ICSTransformer(
        type_value_map={
            mohu.MIXED: wt.GENERAL_WASTE,
            mohu.SELECTIVE: wt.RECYCLABLES,
            mohu.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
