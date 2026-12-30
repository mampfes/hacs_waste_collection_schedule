from typing import ClassVar, final

from waste_collection_schedule import date_parsers, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district
from waste_collection_schedule.transformers import JsonTransformer

API_URL = "https://blauetonne.stkn.org/lk_rosenheim"

# The API answers a bare list of dates; Chiemgau Recycling empties only the
# paper bin ("blaue Tonne"). An unknown district is a 404, and the valid
# districts are listed at API_URL/districts.


@final
class Source(BaseSource):
    TITLE = "Chiemgau Recycling - Landkreis Rosenheim"
    DESCRIPTION = "Source script for paper waste collection in Landkreis Rosenheim area"
    URL = "https://chiemgau-recycling.de"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@cebor"]
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [wt.PAPER]

    TEST_CASES: ClassVar[dict] = {"Bruckmühl 1": {"district": "Bruckmühl 1"}}
    ERROR_TEST_CASES: ClassVar[dict] = {"Bruckmühl 9": {"district": "Bruckmühl 9"}}

    PARAMS = (district(),)

    retrieve = retrievers.HttpGetRetriever(
        url=API_URL,
        params=lambda district, **_: {"district": district},
    )
    parse = parsers.ArgumentGuard(
        parsers.JsonParser(shape=list[str]),
        argument="district",
        matches=lambda response, _source: response.status_code != 404,
        suggestions=retrievers.Suggestions(
            f"{API_URL}/districts", pick=lambda response, **_: response.json()
        ),
    )
    transform = JsonTransformer(
        date_key=lambda record: str(record)[:10],
        type_key=lambda _record: "Papiertonne",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={"Papiertonne": wt.PAPER},
    )
