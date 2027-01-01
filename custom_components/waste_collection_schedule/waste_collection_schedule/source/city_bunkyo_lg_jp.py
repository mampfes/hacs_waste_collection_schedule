from collections.abc import Iterator
from typing import ClassVar, final

from waste_collection_schedule import retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.service.TokyoWardCsv import (
    collection_days,
    pick_area,
    read_rows,
)
from waste_collection_schedule.transformers import RowTransformer

_URL = "https://www.city.bunkyo.lg.jp/documents/6059/syusyubi.csv"


def _chome(text: str) -> Iterator[str]:
    """The parts of 2・3丁目, 1~4丁目 or 1丁目17~28番, one for each chome."""
    numbers, rest = text.split("丁目")
    for part in numbers.split("・"):
        first, _, last = part.partition("~")
        for number in range(int(first), int(last or first) + 1):
            yield f"{number}丁目{rest}"


def _days(rows, source) -> list[tuple]:
    areas = {
        f"{row['町名']}{chome}": row for row in rows for chome in _chome(row["丁目"])
    }
    row = pick_area(areas, source.params["area"])
    result = []
    for column, text in row.items():
        if "曜" not in text:
            continue
        # The names have the items and how often behind them: 可燃ごみ(週2回).
        name = "プラスチック" if "プラスチック" in column else column.split("(")[0]
        result += [(day, name) for day in collection_days(text)]
    return sorted(result)


@final
class Source(BaseSource):
    TITLE = "Bunkyo City, Tokyo (文京区)"
    DESCRIPTION = "Source for household waste collection in Bunkyo, Tokyo, Japan."
    URL = "https://www.city.bunkyo.lg.jp"
    COUNTRY = "jp"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Hongo 3-chome": {"area": "本郷3丁目"},
        "Koishikawa 1-chome 17-28": {"area": "小石川1丁目17~28番"},
    }

    PARAMS = (text_field("area", "Town and chome"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your town and chome in Japanese, for example 本郷3丁目. Koishikawa "
            "1 and 4 are split by house number, if you enter only the chome you get "
            "the parts to choose from."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.PLASTIC, wt.RECYCLABLES]

    retrieve = retrievers.HttpGetRetriever(_URL)
    parse = staticmethod(read_rows)
    preprocess = staticmethod(_days)

    transform = RowTransformer(
        type_value_map={
            "可燃ごみ": wt.GENERAL_WASTE,
            "不燃ごみ": wt.GENERAL_WASTE,
            "資源": wt.RECYCLABLES,
            "プラスチック": wt.PLASTIC,
        },
        # Burnable and non-burnable share a type, so keep the name of the city.
        carry_raw_label=True,
    )
