"""Collection schedules published by KTS Ekologie."""

from typing import ClassVar, TypedDict, final

from waste_collection_schedule import date_parsers, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city_id
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.transformers import JsonTransformer

_API = "https://svozodpadu.eu/api"
_TYPE_MAP = {
    "1": wt.PLASTIC,
    "2": wt.PAPER,
    "3": wt.GENERAL_WASTE,
    "4": wt.ORGANIC,
    "5": wt.GLASS,
    "6": wt.PLASTIC,
    "7": wt.PAPER,
    "8": wt.BULKY_WASTE,
    "9": wt.HAZARDOUS,
}


class _Collection(TypedDict):
    date: str
    typeId: int
    type: str
    note: str | None


def _schedule_url(city_id: str, **_) -> str:
    try:
        area = int(city_id)
    except (TypeError, ValueError):
        raise SourceArgumentNotFound("city_id", city_id) from None
    if area < 1:
        raise SourceArgumentNotFound("city_id", city_id)
    return f"{_API}/cities/{area}/collections"


def _waste_type(record: _Collection) -> str:
    identifier = str(record["typeId"])
    return identifier if identifier in _TYPE_MAP else record["type"]


@final
class Source(BaseSource):
    TITLE = "KTS Ekologie"
    DESCRIPTION = "Waste collection schedules for areas served by KTS Ekologie."
    URL = "https://svozodpadu.eu"
    COUNTRY = "cz"

    PARAMS = (city_id(),)
    TEST_CASES: ClassVar[dict] = {
        "Holasice": {"city_id": "15"},
        "Blučina": {"city_id": "5"},
    }
    HOWTO: ClassVar[dict] = {
        "en": (
            "Find the numeric ID of your collection area in the public "
            "[KTS area list](https://svozodpadu.eu/api/cities). "
            "For example, enter 15 for Holasice."
        ),
    }
    WASTE_TYPES: ClassVar[list] = [
        wt.PLASTIC,
        wt.PAPER,
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.GLASS,
        wt.BULKY_WASTE,
        wt.HAZARDOUS,
    ]

    retrieve = retrievers.HttpGetRetriever(
        url=_schedule_url,
        headers={"User-Agent": "ha-kts-wcs/1.0"},
        timeout=15,
    )
    parse = parsers.JsonParser(
        "collections", shape=list[_Collection], raise_for_status=True
    )
    transform = JsonTransformer(
        date_key="date",
        type_key=_waste_type,
        type_value_map=_TYPE_MAP,
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        description_key="note",
    )
