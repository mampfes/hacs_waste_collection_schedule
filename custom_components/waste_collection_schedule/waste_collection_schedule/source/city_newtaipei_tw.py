from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, text_field
from waste_collection_schedule.service.TaiwanGarbageTruck import (
    clean,
    collection_days,
    pick_stop,
)
from waste_collection_schedule.transformers import RowTransformer

_URL = "https://data.ntpc.gov.tw/api/datasets/edc3ad26-8ae7-4916-a00b-bc6048d19bf8/csv/file"

_DISTRICTS = {
    "Bali (八里區)": "八里區",
    "Banqiao (板橋區)": "板橋區",
    "Gongliao (貢寮區)": "貢寮區",
    "Jinshan (金山區)": "金山區",
    "Linkou (林口區)": "林口區",
    "Luzhou (蘆洲區)": "蘆洲區",
    "Pinglin (坪林區)": "坪林區",
    "Pingxi (平溪區)": "平溪區",
    "Ruifang (瑞芳區)": "瑞芳區",
    "Sanchong (三重區)": "三重區",
    "Sanxia (三峽區)": "三峽區",
    "Sanzhi (三芝區)": "三芝區",
    "Shenkeng (深坑區)": "深坑區",
    "Shiding (石碇區)": "石碇區",
    "Shimen (石門區)": "石門區",
    "Shuangxi (雙溪區)": "雙溪區",
    "Shulin (樹林區)": "樹林區",
    "Taishan (泰山區)": "泰山區",
    "Tamsui (淡水區)": "淡水區",
    "Tucheng (土城區)": "土城區",
    "Wanli (萬里區)": "萬里區",
    "Wugu (五股區)": "五股區",
    "Wulai (烏來區)": "烏來區",
    "Xindian (新店區)": "新店區",
    "Xinzhuang (新莊區)": "新莊區",
    "Xizhi (汐止區)": "汐止區",
    "Yingge (鶯歌區)": "鶯歌區",
    "Yonghe (永和區)": "永和區",
    "Zhonghe (中和區)": "中和區",
}

# One column per kind of waste and weekday, with a Y if the truck takes it.
_WASTE = {"garbage": "一般垃圾", "foodscraps": "廚餘", "recycling": "資源回收"}
_WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


def _days(rows, source) -> list[tuple]:
    district = _DISTRICTS[source.params["district"]]
    rows = [row for row in rows if row["city"] == district]
    stop = clean(pick_stop((row["name"] for row in rows), source.params["stop"]))
    # Several trucks can use the same stop, sometimes written a bit differently.
    return sorted(
        {
            (day, name)
            for row in rows
            if clean(row["name"]) == stop
            for waste, name in _WASTE.items()
            for number, weekday in enumerate(_WEEKDAYS)
            if row[f"{waste}{weekday}"] == "Y"
            for day in collection_days(number)
        }
    )


@final
class Source(BaseSource):
    TITLE = "New Taipei City (新北市)"
    DESCRIPTION = "Source for the garbage truck stops in New Taipei City, Taiwan."
    URL = "https://www.epd.ntpc.gov.tw"
    COUNTRY = "tw"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Zhonghe, Min'an Street": {
            "district": "Zhonghe (中和區)",
            "stop": "民安街25巷口",
        },
        "Wanli, Shitou Road": {
            "district": "Wanli (萬里區)",
            "stop": "獅頭路15-1號(海巡)",
        },
    }

    PARAMS = (
        dropdown("district", list(_DISTRICTS), "District"),
        text_field("stop", "Stop"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Pick your district and enter the stop where you bring your waste, as it "
            "is written on https://crd-rubbish.epd.ntpc.gov.tw. With only a street you "
            "get the stops in that street. No trucks run on the first three days of "
            "Chinese New Year."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [wt.FOOD_WASTE, wt.GENERAL_WASTE, wt.RECYCLABLES]

    # The list of the whole city is one file, and the server can be slow.
    retrieve = retrievers.HttpGetRetriever(_URL, timeout=120)
    parse = parsers.CsvParser(require=["city", "name", "garbagemonday"])
    preprocess = staticmethod(_days)

    transform = RowTransformer(
        type_value_map={
            "一般垃圾": wt.GENERAL_WASTE,
            "廚餘": wt.FOOD_WASTE,
            "資源回收": wt.RECYCLABLES,
        },
    )
