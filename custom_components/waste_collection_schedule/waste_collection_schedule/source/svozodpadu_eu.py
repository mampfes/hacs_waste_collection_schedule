"""Collection schedules published by KTS Ekologie."""

from typing import ClassVar, TypedDict, final

from waste_collection_schedule import date_parsers, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.field_terms import CITY_ID
from waste_collection_schedule.transformers import JsonTransformer

API = "https://svozodpadu.eu/api"
# The API author requires an integration-specific User-Agent.
_HEADERS = {"User-Agent": "ha-kts-wcs/1.0"}
_AREAS = retrievers.Request(f"{API}/cities", headers=_HEADERS)

_TYPE_MAP = {
    "1": wt.PLASTIC,
    "2": wt.PAPER,
    "3": wt.GENERAL_WASTE,
    "4": wt.ORGANIC,
}


class _Collection(TypedDict):
    date: str
    typeId: int
    type: str
    note: str | None


def _area_choices(response) -> list[tuple[str, str]]:
    return [
        (
            f"{city['name']} — {city['note']}" if city.get("note") else city["name"],
            str(city["id"]),
        )
        for city in response.json()
    ]


def _area_ids(response, **_) -> list[str]:
    return [
        f"{label} (city_id={identifier})"
        for label, identifier in _area_choices(response)
    ]


def _schedule_url(city_id: str | None = None, **_) -> str:
    try:
        area = int(city_id)
    except (TypeError, ValueError):
        raise SourceArgumentNotFound("city_id", city_id) from None
    if area < 1:
        raise SourceArgumentNotFound("city_id", city_id)
    return f"{API}/cities/{area}/collections"


def _waste_type(record: _Collection) -> str:
    identifier = str(record["typeId"])
    return identifier if identifier in _TYPE_MAP else record["type"]


@final
class Source(BaseSource):
    TITLE = "KTS Ekologie"
    DESCRIPTION = "Waste collection schedules for areas served by KTS Ekologie."
    URL = "https://svozodpadu.eu"
    COUNTRY = "cz"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@kordys"]
    RAISE_ON_EMPTY = True

    PARAMS = (cascading_select(("city_id", CITY_ID)),)
    TEST_CASES: ClassVar[dict] = {
        "Holasice": {"city_id": "15"},
        "Blučina": {"city_id": "5"},
    }
    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown area": {"city_id": "999999"},
    }
    HOWTO: ClassVar[dict] = {
        "en": (
            "Select your collection area. For YAML configuration, find its ID in the public "
            "[KTS area list](https://svozodpadu.eu/api/cities). "
            "For example, enter 15 for Holasice."
        ),
    }
    WASTE_TYPES: ClassVar[list] = [
        wt.PLASTIC,
        wt.PAPER,
        wt.GENERAL_WASTE,
        wt.ORGANIC,
    ]

    @classmethod
    def get_choices(
        cls, field: str, selections: dict[str, str]
    ) -> list[tuple[str, str]]:
        """Populate the area selector from the public KTS area list."""
        return (
            _area_choices(_AREAS(retrievers.detached_source()))
            if field == "city_id"
            else []
        )

    retrieve = retrievers.HttpGetRetriever(_schedule_url, headers=_HEADERS)
    parse = parsers.ArgumentGuard(
        parsers.JsonParser(
            "collections", shape=list[_Collection], raise_for_status=False
        ),
        argument="city_id",
        contains='"collections"',
        suggestions=retrievers.Suggestions(
            f"{API}/cities", pick=_area_ids, headers=_HEADERS
        ),
    )
    transform = JsonTransformer(
        date_key="date",
        type_key=_waste_type,
        type_value_map=_TYPE_MAP,
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        description_key="note",
    )
