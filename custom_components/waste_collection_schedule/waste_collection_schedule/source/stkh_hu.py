"""STKH Sopron és Térsége Nonprofit Kft. (Sopron, Hungary).

STKH serves Sopron and about 225 settlements in north-western Hungary.
Each has a page under https://stkh.hu/hulladeknaptar/ with its calendars as PDFs:
one a half-year or year, and in the towns one per waste type or a street list
beside it. The settlements come from the site's own index (WordPress' REST
interface, a hundred to a page), so nothing has to be updated here when a new
calendar or settlement is added. Next year's calendars are read as soon as they
are linked.

:mod:`~waste_collection_schedule.service.StkhCalendar` describes the layouts.

The bulky waste day is read from the settlement's notice beside them, by
:mod:`~waste_collection_schedule.service.StkhBulky`.

The selective and the green waste have printed dates. Most calendars name nothing but a
weekday for the mixed waste: it is given every week on that day, and left out where the
day depends on a street that is not given or not listed.
"""

from typing import ClassVar, final

from waste_collection_schedule import retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    district,
    municipality,
    street,
    text_field,
)
from waste_collection_schedule.service import StkhBulky as bulky
from waste_collection_schedule.service import StkhCalendar as stkh
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.HuCalendarGrid import GREEN, MIXED, SELECTIVE
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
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

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Újkér": {"municipality": "Újkér"},
        "Újkér 2027": {
            "url": "https://stkh.hu/wp-content/uploads/2026/12/9472_Ujker_Hulladeknaptar2027.pdf"
        },
        "Répcelak": {"municipality": "repcelak"},
        "Sárvár Bocskai u.": {"municipality": "Sárvár", "street": "Bocskai u."},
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
        "Unknown street": {"municipality": "Kőszeg", "street": "Nincsilyen utca"},
    }

    PARAMS = (
        municipality(optional=True),
        street(optional=True),
        district(optional=True),
        # The only parameter there was; still read where it is set.
        text_field("url", "Calendar PDF URL", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed on https://stkh.hu/hulladeknaptar/ "
            "(accents optional). New calendars are found by themselves.\n\n"
            "In the towns enter your street too, as the calendar's street list writes "
            "it: Bük, Celldömölk, Ják, Kapuvár, Körmend, Kőszeg, Sárvár, "
            "Sopron, Szentgotthárd and Vép. If a waste type's list does not name your "
            "street, that waste type has no dates.\n\n"
            "'District' is only needed where a street is in several rounds: the round's "
            "code ('V2' mixed, 'SZ1' selective, 'Z1' garden waste), several separated "
            "by ';'. Leave it empty at first; the error message lists the codes.\n\n"
            "Mixed waste has printed dates in Bük, Celldömölk, Ják, Körmend, Kőszeg, "
            "Sárvár, Szentgotthárd and Vép. Elsewhere the calendar names a weekday only, "
            "and the mixed waste is shown every week on that day, public holidays "
            "included. In Csepreg, Fertőboz, Fertőszentmiklós and Répcelak the day "
            "depends on the street: enter yours, or there is no mixed waste. It is also "
            "left out for a street the list does not name or gives two days.\n\n"
            "The bulky waste day of the settlement's notice is returned too. Where it "
            "differs by district, enter your 'Street' (Celldömölk, Csepreg, Kőszeg, "
            "Répcelak, Sárvár). A street split by house numbers or between two days "
            "gets none; if yours is missing, try it as the district list writes it. "
            "Bük, Fertőd, Fertőszentmiklós and Körmend give no day.\n\n"
            "The link to the calendar PDF is not needed any more. A link set earlier is still "
            "read, but only has the dates of its own year." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://stkh.hu/hulladeknaptar/ oldalon "
            "szerepel (az ékezetek elhagyhatók). Az új naptárakat a forrás magától "
            "megtalálja.\n\n"
            "A városokban az utcát is add meg, úgy, ahogy a naptár utcalistája írja: "
            "Bük, Celldömölk, Ják, Kapuvár, Körmend, Kőszeg, Sárvár, Sopron, "
            "Szentgotthárd és Vép. Ha valamelyik hulladékfajta listájában nincs benne "
            "az utcád, annak a hulladékfajtának nem lesznek dátumai.\n\n"
            "A „Körzet” csak annál az utcánál kell, amelyik több körzetben is szerepel: "
            "ilyenkor a körzet jelét írd be („V2” vegyes, „SZ1” szelektív, „Z1” "
            "zöldhulladék), több esetén pontosvesszővel elválasztva. Először hagyd "
            "üresen, a hibaüzenet felsorolja a lehetséges jeleket.\n\n"
            "A vegyes hulladék dátumait Bükön, Celldömölkön, Jákon, Körmenden, "
            "Kőszegen, Sárváron, Szentgotthárdon és Vépen kiírja a naptár. Máshol csak "
            "a hét napját, ott a vegyes hulladék hetente azon a napon jelenik meg, "
            "ünnepnapokon is. Csepregen, Fertőbozon, Fertőszentmiklóson és Répcelakon a "
            "nap utcánként eltér: add meg az utcád, különben nem lesz vegyes hulladék. "
            "Akkor is kimarad, ha a lista nem tartalmazza az utcád, vagy két napot ad "
            "hozzá.\n\n"
            "A település lomtalanítási tájékoztatójában szereplő napot is megkapod. "
            "Ahol körzetenként eltér, ott add meg az utcádat (Celldömölk, Csepreg, "
            "Kőszeg, Répcelak, Sárvár). Ha az utcád házszám szerint vagy két napra "
            "van megosztva, nem jelenik meg nap; ha hiányzik, próbáld úgy beírni, "
            "ahogy a körzetbeosztás írja. Bükön, Fertődön, Fertőszentmiklóson és "
            "Körmenden nem kapsz napot.\n\n"
            "A naptár PDF-jének linkjére már nincs szükség. A korábban beállított "
            "link továbbra is működik, de csak a saját évének dátumai vannak benne."
            + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            *(_index_page(number) for number in range(1, 5)),
            retrievers.Lookup(
                stkh.settlement_page,
                when=lambda *_, url=None, **__: not url,
                pick=bulky.links,
            ),
        ),
        targets=lambda source, context: context[-1] or [source.params["url"]],
        fetch=retrievers.Request(
            lambda link, context, **_: link,
            optional=lambda link, context, **_: bulky.is_notice(link),
        ),
    )
    parse = bulky.WithNotices(stkh.SettlementCalendarParser())
    transform = ICSTransformer(
        type_value_map={
            MIXED: wt.GENERAL_WASTE,
            SELECTIVE: wt.RECYCLABLES,
            GREEN: wt.GARDEN_WASTE,
            BULKY: wt.BULKY_WASTE,
        }
    )
