import re
from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, text_field
from waste_collection_schedule.service.TaiwanGarbageTruck import (
    collection_days,
    pick_stop,
)
from waste_collection_schedule.transformers import RowTransformer

_URL = (
    "https://data.taipei/api/dataset/6bb3304b-4f46-4bb0-8cd1-60c66dcd1cae"
    "/resource/a6e90031-7ec4-4089-afb5-361a4efe7202/download"
)

_DISTRICTS = {
    "Beitou (北投區)": "北投區",
    "Da'an (大安區)": "大安區",
    "Datong (大同區)": "大同區",
    "Nangang (南港區)": "南港區",
    "Neihu (內湖區)": "內湖區",
    "Shilin (士林區)": "士林區",
    "Songshan (松山區)": "松山區",
    "Wanhua (萬華區)": "萬華區",
    "Wenshan (文山區)": "文山區",
    "Xinyi (信義區)": "信義區",
    "Zhongshan (中山區)": "中山區",
    "Zhongzheng (中正區)": "中正區",
}

# The file has no weekdays, they are the same for the whole city: nothing on
# Wednesday and Sunday, flat recyclables (paper, clothes, plastic bags) on Monday
# and Friday, the others (bottles, cans) on Tuesday, Thursday and Saturday.
_RECYCLING = {
    0: "平面類回收",
    1: "立體類回收",
    3: "立體類回收",
    4: "平面類回收",
    5: "立體類回收",
}

# A few stops have days of their own, in the name: (週一、週四收運) or, for the days
# without a truck, (週二、週五無收運).
_OWN_DAYS = re.compile(
    r"(?:週|星期)[一二三四五六日](?:[、,.]?(?:週|星期)?[一二三四五六日])*([^)]*)"
)


def _weekdays(stop: str) -> set[int]:
    own = _OWN_DAYS.search(stop)
    if not own:
        return set(_RECYCLING)
    days = {"一二三四五六日".index(c) for c in own[0] if c in "一二三四五六日"}
    return set(_RECYCLING) - days if "無" in own[1] else set(_RECYCLING) & days


def _stop(row: dict, district: str) -> str:
    return re.sub(f"^臺*北市{district}", "", row["地點"].strip())


def _days(rows, source) -> list[tuple]:
    district = _DISTRICTS[source.params["district"]]
    # 回收車 is a separate truck for recyclables only, the file does not say when
    # the garbage truck comes there.
    stops = {
        _stop(row, district)
        for row in rows
        if row["行政區"] == district and "回收車" not in row["地點"]
    }
    stop = pick_stop(stops, source.params["stop"])
    result = []
    for weekday in _weekdays(stop):
        names = ["一般垃圾", _RECYCLING[weekday]]
        if "廚餘車不停" not in stop:
            names.append("廚餘")
        result += [(day, name) for day in collection_days(weekday) for name in names]
    return sorted(result)


@final
class Source(BaseSource):
    TITLE = "Taipei City (臺北市)"
    DESCRIPTION = "Source for the garbage truck stops in Taipei City, Taiwan."
    URL = "https://www.dep.gov.taipei"
    COUNTRY = "tw"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Shilin, Tianmu West Road": {
            "district": "Shilin (士林區)",
            "stop": "天母西路48號",
        },
        "Wenshan, Wanshou Road (own days)": {
            "district": "Wenshan (文山區)",
            "stop": "萬壽路61巷56號(週一、週五收運)",
        },
    }

    PARAMS = (
        dropdown("district", list(_DISTRICTS), "District"),
        text_field("stop", "Stop"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Pick your district and enter the stop where you bring your waste, as it "
            "is written on https://data.taipei (臺北市垃圾車點位路線資訊). With only a "
            "street you get the stops in that street. No trucks run on the first "
            "three days of Chinese New Year."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [wt.FOOD_WASTE, wt.GENERAL_WASTE, wt.RECYCLABLES]

    retrieve = retrievers.HttpGetRetriever(_URL, timeout=60)
    parse = parsers.CsvParser(require=["行政區", "地點"])
    preprocess = staticmethod(_days)

    transform = RowTransformer(
        type_value_map={
            "一般垃圾": wt.GENERAL_WASTE,
            "廚餘": wt.FOOD_WASTE,
            "平面類回收": wt.RECYCLABLES,
            "立體類回收": wt.RECYCLABLES,
        },
        # Both kinds of recyclables share a type, so keep the name of the city.
        carry_raw_label=True,
    )
