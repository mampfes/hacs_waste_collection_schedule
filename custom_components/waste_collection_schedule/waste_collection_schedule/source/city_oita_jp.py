import csv
import io
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.transformers import RowTransformer

_DATASET_URL = "https://data.bodik.jp/api/3/action/package_show"
_DATASET_ID = "1365d0e4-d7aa-4a3c-85a5-172d1cdd910c"


def _calendars(response, *_, **__) -> list[str]:
    # A calendar runs from April to March and gets a new file every year.
    return [
        resource["url"]
        for resource in response.json()["result"]["resources"]
        if "ごみ収集カレンダー" in resource["name"]
    ]


def _rows(responses, source) -> list[tuple[str, str]]:
    number = str(source.params["calendar"]).strip()
    # year, calendar number, waste code, waste name, date
    rows = [
        row
        for response in responses
        for row in list(csv.reader(io.StringIO(response.content.decode("cp932"))))[1:]
        if len(row) == 5
    ]
    days = {
        (date, name)
        for _year, calendar, _code, name, date in rows
        if calendar == number
    }
    if not days:
        raise SourceArgumentNotFoundWithSuggestions(
            "calendar", number, sorted({row[1] for row in rows}, key=int)
        )
    return sorted(days)


@final
class Source(BaseSource):
    TITLE = "Oita City (大分市)"
    DESCRIPTION = "Source for household waste collection in Oita, Japan."
    URL = "https://www.city.oita.oita.jp"
    COUNTRY = "jp"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Calendar 1": {"calendar": "1"},
    }

    PARAMS = (text_field("calendar", "Calendar number"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the number of your calendar. It is the big number on the "
            "calendar you got from the city. You can also look it up by address: "
            "https://www.city.oita.oita.jp/kurashi/gomi/shushunitte/index.html"
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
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
            "可燃物": wt.GENERAL_WASTE,
            "不燃物": wt.GENERAL_WASTE,
            "ﾌﾟﾗｽﾁｯｸ製容器包装": wt.PLASTIC,
            "缶・びん": wt.RECYCLABLES,
            "ペットボトル": wt.PLASTIC,
            "古紙・布類": wt.PAPER,
            "蛍光管等": wt.HAZARDOUS,
        },
        # Some of these share a type, so keep the name of the city.
        carry_raw_label=True,
    )
