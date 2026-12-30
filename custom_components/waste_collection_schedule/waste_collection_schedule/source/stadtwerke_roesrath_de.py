from typing import Any, ClassVar, final

from bs4 import BeautifulSoup
from waste_collection_schedule import date_parsers, lookups, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever
from waste_collection_schedule.transformers import JsonTransformer

_CALENDAR_URL = "https://www.stadtwerke-roesrath.de/service/abfuhrkalender/"


def _street_value(response: Any, *, street: str, **_: Any) -> str:
    """The drop-down value of the street.

    The calendar request returns the dates of all streets for any other text,
    including the displayed name.
    """
    options = BeautifulSoup(response.text, "html.parser").select(
        'select[name="street"] option[value]'
    )
    values = {o.get_text(strip=True): str(o["value"]) for o in options if o["value"]}
    # The provider ignores the case of the value.
    if street.lower() in values.values():
        return street.lower()
    return lookups.resolve(
        values, street, argument="street", normalize=lookups.normalize_loose
    )


@final
class Source(BaseSource):
    TITLE = "Stadtwerke Rösrath"
    DESCRIPTION = "Source for 'Stadtwerke Rösrath'."
    URL = _CALENDAR_URL
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.PAPER,
        wt.GENERAL_WASTE,
        wt.HAZARDOUS,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Ahornweg": {"street": "Ahornweg"},
        "Arnold-Schönberg-Str.": {"street": "Arnold-Schönberg-Str."},
    }

    PARAMS = (street(),)

    retrieve = LookupChainRetriever(
        steps=(Lookup(_CALENDAR_URL, pick=_street_value),),
        url="https://www.stadtwerke-roesrath.de/wp-admin/admin-ajax.php",
        params=lambda *_, **__: {"action": "binalarm_filter"},
        method="POST",
        data=lambda street_value, **_: {"street": street_value},
        headers={"referer": _CALENDAR_URL},
    )
    parse = parsers.JsonParser()
    transform = JsonTransformer(
        date_key="start",
        type_key="title",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={
            "Restmülltonne": wt.GENERAL_WASTE,
            "Restmülltonne 60l": wt.GENERAL_WASTE,
            "Biotonne": wt.ORGANIC,
            "Gelbe Tonne": wt.RECYCLABLES,
            "Papiertonne": wt.PAPER,
            "Schadstoffmobil": wt.HAZARDOUS,
        },
    )
