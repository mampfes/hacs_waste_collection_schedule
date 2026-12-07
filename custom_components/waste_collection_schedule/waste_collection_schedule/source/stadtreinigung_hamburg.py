from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.transformers import ICSTransformer

# Demonstrates: a plain ICS feed (parsers.IcsParser + ICSTransformer) keyed by a
# property id (hnId) carried in the query string. A configured HttpGetRetriever
# supplies the static query params plus the user's hnId; no custom retrieve/parse
# method and no per-source date or icon handling. The feed labels each pickup
# "Abfuhr <colour> <bin>tonne", which the shared vocabulary does not match, so a
# small clean reduces the label to its core bin term for the type_value_map.
# The legacy asId argument was never used for the fetch and is accepted only for
# back-compat with existing configurations.


def _clean(label: str) -> str:
    text = label.lower()
    if "biotonne" in text or "bioabfall" in text:
        return "bioabfall"
    if "wertstoff" in text:
        return "wertstoff"
    if "restmüll" in text or "restabfall" in text:
        return "restmüll"
    if "papier" in text:
        return "papier"
    return label


_TYPE_VALUE_MAP = {
    "bioabfall": wt.ORGANIC,
    "wertstoff": wt.RECYCLABLES,
    "restmüll": wt.GENERAL_WASTE,
    "papier": wt.PAPER,
}

API_URL = "https://backend.stadtreinigung.hamburg/kalender/abholtermine.ics"


@final
class Source(BaseSource):
    TITLE = "Stadtreinigung Hamburg"
    DESCRIPTION = "Source for Stadtreinigung Hamburg waste collection."
    URL = "https://www.stadtreinigung.hamburg"
    COUNTRY = "de"

    # Declared explicitly: the seasonal "Abfuhr Laubsäcke" and "Abfuhr
    # Weihnachtsbäume" pickups resolve to GARDEN_WASTE through the shared
    # vocabulary, not type_value_map, so the auto-derived set would miss it.
    WASTE_TYPES: ClassVar[list] = [
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Zabelweg 1B": {"hnId": 53814},
    }

    PARAMS = (text_field("hnId", "House Number ID"), text_field("asId", optional=True))

    # hnId identifies a property; an unknown id yields a feed with no events, so
    # surface that as a bad-argument error rather than a silently-empty calendar.
    RAISE_ON_EMPTY = True

    retrieve = HttpGetRetriever(
        url=API_URL,
        params=lambda hnId, **_: {"hnIds": hnId, "adresse": "MeineAdresse"},
    )
    parse = parsers.IcsParser()
    transform = ICSTransformer(clean=_clean, type_value_map=_TYPE_VALUE_MAP)
