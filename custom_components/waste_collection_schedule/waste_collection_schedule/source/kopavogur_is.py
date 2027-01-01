from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district
from waste_collection_schedule.service.KopavogurCalendar import (
    CalendarParser,
    calendar_links,
)
from waste_collection_schedule.transformers import ICSTransformer

_WASTE_PAGE_URL = (
    "https://www.kopavogur.is/thjonusta/umhverfi-og-samgongur/sorp-og-endurvinnsla"
)


@final
class Source(BaseSource):
    TITLE = "Kópavogsbær"
    DESCRIPTION = "Source for Kópavogur, Iceland (Kubbur collection calendar)"
    URL = "https://www.kopavogur.is"
    COUNTRY = "is"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@rhubarbgarden"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]

    TEST_CASES: ClassVar[dict] = {
        "Vesturbær": {"district": "Vesturbær - Smárahverfi"},
        "Austurbær sunnan": {"district": "Austurbær sunnan Álfhólsvegar"},
        "Austurbær norðan": {"district": "Austurbær norðan Álfhólsvegar"},
        "Lindir": {"district": "Lindir, Salir, Kórar, Hvörf og Þing"},
    }

    PARAMS = (district(),)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter the collection district (zone) as shown in the legend of the "
            "calendar: Vesturbær - Smárahverfi, Austurbær sunnan Álfhólsvegar, "
            "Austurbær norðan Álfhólsvegar or Lindir, Salir, Kórar, Hvörf og Þing. "
            "A partial, case-insensitive match is accepted."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_WASTE_PAGE_URL, pick=calendar_links, timeout=30),
        targets=lambda _source, urls: urls,
        fetch=retrievers.Request(lambda url, _urls, **_: url, timeout=30),
    )
    parse = parsers.EachResponse(CalendarParser())
    transform = ICSTransformer(
        type_value_map={
            "Almennt sorp og matarleifar": wt.GENERAL_WASTE,
            "Pappi/pappír og plast": wt.RECYCLABLES,
        }
    )
