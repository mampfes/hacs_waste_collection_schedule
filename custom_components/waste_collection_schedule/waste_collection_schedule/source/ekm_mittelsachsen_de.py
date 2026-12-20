from datetime import date
from typing import ClassVar, final

from waste_collection_schedule import field_terms
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.retrievers import Request, detached_source
from waste_collection_schedule.service.EkmMittelsachsen import (
    URL,
    build_parser,
    build_retriever,
    city_params,
    normalize_name,
    parse_cities,
    parse_streets,
    resolve_name,
    street_params,
)
from waste_collection_schedule.transformers import RowTransformer


@final
class Source(BaseSource):
    TITLE = "EKM Mittelsachsen"
    DESCRIPTION = "Entsorgungsdienste Kreis Mittelsachsen GmbH"
    URL = URL
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    SELECT_WASTE_TYPES = True
    # These are API codes, not names of separate bins or collection services.
    TECHNICAL_WASTE_TYPE_LABELS = frozenset({"r", "p", "l", "b"})
    STANDALONE_DEDICATED_CALENDARS = True
    CALENDAR_COLORS: ClassVar[dict[str, str]] = {
        wt.GENERAL_WASTE.id: "#757575",
        wt.PAPER.id: "#2196F3",
        wt.RECYCLABLES.id: "#FBC02D",
        wt.ORGANIC.id: "#795548",
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.ORGANIC,
    ]
    TEST_CASES: ClassVar[dict] = {
        "Flöha OT Falkenau": {"city": "Flöha OT Falkenau"},
        "Flöha Adlerstraße": {"city": "Flöha", "street": "Adlerstraße"},
    }
    PARAMS = (
        cascading_select(("city", field_terms.CITY), ("street", field_terms.STREET)),
    )
    HOWTO: ClassVar[dict] = {
        "en": "Select the full locality name and, if requested, the street. The calendar year and provider IDs are resolved automatically.",
        "de": "Wähle den vollständigen Ortsnamen und, falls erforderlich, die Straße. Kalenderjahr und Anbieter-IDs werden automatisch ermittelt.",
    }

    retrieve = build_retriever()
    parse = build_parser()
    transform = RowTransformer(
        type_value_map={
            "r": wt.GENERAL_WASTE,
            "p": wt.PAPER,
            "l": wt.RECYCLABLES,
            "b": wt.ORGANIC,
        }
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[str]:
        if field not in {"city", "street"}:
            return []
        year = date.today().year
        walker = detached_source()
        cities = parse_cities(Request(URL, params=city_params)(walker, year).json())
        if field == "city":
            return sorted({row.name for row in cities}, key=normalize_name)
        if not selections.get("city"):
            return []
        city = resolve_name(cities, "city", selections["city"])
        if not city.has_streets:
            return []
        streets = parse_streets(
            Request(URL, params=street_params)(walker, year, None, city).json()
        )
        return sorted({row.name for row in streets}, key=normalize_name)
