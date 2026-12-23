from typing import ClassVar, final

from waste_collection_schedule import date_parsers, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.transformers import JsonTransformer

API_URL = "https://blauetonne.stkn.org/rosenheim"

# The API answers a bare list of dates; Chiemgau Recycling empties only the
# paper bin ("blaue Tonne"). An unknown zone is a 404, and the valid zones are
# listed at API_URL/zones.


@final
class Source(BaseSource):
    TITLE = "Chiemgau Recycling - Stadt Rosenheim"
    DESCRIPTION = "Source script for paper waste collection in the city of Rosenheim"
    URL = "https://chiemgau-recycling.de"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@cebor"]
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [wt.PAPER]

    TEST_CASES: ClassVar[dict] = {"Zone 1": {"zone": "1"}}
    ERROR_TEST_CASES: ClassVar[dict] = {"Zone 99": {"zone": "99"}}

    PARAMS = (text_field("zone", "Zone", coerce=str),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Look up your street in 'Zonen nach Straßen' for Stadt Rosenheim at "
            "https://chiemgau-recycling.de/#abfuhrplaene and enter the zone "
            "number, e.g. 1."
        ),
        "de": (
            "Suchen Sie Ihre Straße in 'Zonen nach Straßen' für die Stadt "
            "Rosenheim unter https://chiemgau-recycling.de/#abfuhrplaene und "
            "geben Sie die Nummer der Zone ein, z.B. 1."
        ),
    }

    retrieve = retrievers.HttpGetRetriever(
        url=API_URL,
        params=lambda zone, **_: {"zone": zone},
    )
    parse = parsers.ArgumentGuard(
        parsers.JsonParser(shape=list[str]),
        argument="zone",
        matches=lambda response, _source: response.status_code != 404,
        suggestions=retrievers.Suggestions(
            f"{API_URL}/zones", pick=lambda response, **_: response.json()
        ),
    )
    transform = JsonTransformer(
        date_key=lambda record: str(record)[:10],
        type_key=lambda _record: "Papiertonne",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={"Papiertonne": wt.PAPER},
    )
