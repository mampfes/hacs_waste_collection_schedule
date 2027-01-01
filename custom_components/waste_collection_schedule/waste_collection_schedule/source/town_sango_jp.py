import csv
import io
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.transformers import RowTransformer

_DATASET_URL = "https://data.bodik.jp/api/3/action/package_show"
_DATASET_ID = "35c5dbff-5ffd-4796-a74f-1172c824640b"

_DISTRICTS = [
    "勢野",
    "信貴山",
    "信貴ケ丘",
    "美松ヶ丘",
    "三室",
    "城山台",
    "立野",
    "夕陽ケ丘",
    "東信貴ケ丘",
]


def _calendars(response, *_, **__) -> list[str]:
    # The same calendar is there as Excel and as CSV.
    return [
        resource["url"]
        for resource in response.json()["result"]["resources"]
        if "UTF-8" in resource["name"]
    ]


def _rows(responses, source) -> list[tuple[str, str]]:
    # One row per day, one column per district.
    return [
        (row["収集日"], row[source.params["district"]])
        for response in responses
        for row in csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
        if row["収集日"] and row[source.params["district"]]
    ]


@final
class Source(BaseSource):
    TITLE = "Sango Town (三郷町)"
    DESCRIPTION = "Source for household waste collection in Sango, Nara, Japan."
    URL = "https://www.town.sango.nara.jp"
    COUNTRY = "jp"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Tatsuno": {"district": "立野"},
    }

    PARAMS = (dropdown("district", _DISTRICTS, "District"),)

    HOWTO: ClassVar[dict] = {
        "en": "Pick your district, as it is written on the calendar of the town.",
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.GLASS,
        wt.HAZARDOUS,
        wt.PAPER,
        wt.PLASTIC,
        wt.RECYCLABLES,
    ]

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _DATASET_URL, params={"id": _DATASET_ID}, pick=_calendars
        ),
        targets=lambda source, calendars: calendars,
        fetch=retrievers.Request(lambda url, *_, **__: url),
    )

    parse = staticmethod(_rows)

    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y/%m/%d"),
        type_value_map={
            "可燃ごみ": wt.GENERAL_WASTE,
            "可燃ごみ・ガス缶スプレー缶": wt.GENERAL_WASTE,
            "不燃ごみ": wt.GENERAL_WASTE,
            "不燃ごみ・ビン類": wt.GENERAL_WASTE,
            "ビン類": wt.GLASS,
            "廃プラスチック": wt.PLASTIC,
            "古紙・古布類": wt.PAPER,
            "資源ごみ": wt.RECYCLABLES,
            "ガス缶スプレー缶": wt.HAZARDOUS,
            "有害ごみ": wt.HAZARDOUS,
        },
        # Some of these share a type, so keep the name of the town.
        carry_raw_label=True,
    )
