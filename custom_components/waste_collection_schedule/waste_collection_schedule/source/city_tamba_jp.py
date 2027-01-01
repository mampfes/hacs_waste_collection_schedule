import csv
import io
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.transformers import RowTransformer

_DATASET_URL = "https://data.bodik.jp/api/3/action/package_show"
_DATASET_ID = "64b953ba-1ec0-44ac-b02e-6a936348f6f7"

# The number of the area in the calendar files.
_AREAS = {
    "Kaibara (柏原地域)": "1",
    "Hikami (氷上地域)": "2",
    "Aogaki (青垣地域)": "3",
    "Kasuga (春日地域)": "4",
    "Sannan (山南地域)": "5",
    "Ichijima (市島地域)": "6",
}


def _calendars(response, *_, **__) -> list[str]:
    # A calendar runs from April to March and gets a new file every year. The
    # files of past years stay online, so only read the last two.
    return [
        resource["url"]
        for resource in response.json()["result"]["resources"]
        if "ゴミ収集カレンダー" in resource["name"]
    ][-2:]


def _text(content: bytes) -> str:
    # Some years are UTF-8 and others are Shift-JIS.
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp932")


def _rows(responses, source) -> list[tuple[str, str]]:
    area = _AREAS[source.params["area"]]
    days = set()
    for response in responses:
        # Some years have an extra column in front, so go by the names.
        for row in csv.DictReader(io.StringIO(_text(response.content))):
            name = "、".join((row["収集品目"] or "").split())
            if row["地域コード"] == area and name:
                days.add((row["年月日"], name))
    return sorted(days)


@final
class Source(BaseSource):
    TITLE = "Tamba City (丹波市)"
    DESCRIPTION = "Source for household waste collection in Tamba, Hyogo, Japan."
    URL = "https://www.city.tamba.lg.jp"
    COUNTRY = "jp"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Kaibara": {"area": "Kaibara (柏原地域)"},
    }

    PARAMS = (dropdown("area", list(_AREAS), "Area"),)

    HOWTO: ClassVar[dict] = {
        "en": "Pick the part of the city you live in. These are the six former towns.",
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.GLASS,
        wt.METAL,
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
            "燃やすごみ": wt.GENERAL_WASTE,
            "ガラス陶器類": wt.GLASS,
            "プラスチックごみ": wt.PLASTIC,
            "ペットボトル": wt.PLASTIC,
            "かん": wt.METAL,
            "金属類": wt.METAL,
            "びん": wt.GLASS,
            "かん、びん": wt.RECYCLABLES,
            "新聞、雑誌・雑がみ、段ボール、古着類": wt.PAPER,
            "紙製容器包装": wt.PAPER,
            "紙パック、蛍光灯、電池類": wt.RECYCLABLES,
            "電池類、紙パック、蛍光灯": wt.RECYCLABLES,
        },
        # Some of these share a type, so keep the name of the city.
        carry_raw_label=True,
    )
