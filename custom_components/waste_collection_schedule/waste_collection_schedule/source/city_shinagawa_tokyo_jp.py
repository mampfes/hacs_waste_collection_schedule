import re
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

_URL = "https://www.opendata.metro.tokyo.lg.jp/shinagawa/gomisyusyubi.csv"

_WASTE = ("燃やすごみ", "陶器・ガラス・金属", "資源")


def _days(rows, source) -> list[tuple]:
    # One row can be for more than one chome (2丁目、3丁目、4丁目). A few chome are
    # split, and have the house numbers in the third column.
    areas = {
        re.sub(r"\s+", "", f"{row['町名']}{chome}{row['番地・号']}"): row
        for row in rows
        for chome in row["丁目"].split("、")
    }
    row = pick_area(areas, source.params["area"])
    return sorted((day, name) for name in _WASTE for day in collection_days(row[name]))


@final
class Source(BaseSource):
    TITLE = "Shinagawa City, Tokyo (品川区)"
    DESCRIPTION = "Source for household waste collection in Shinagawa, Tokyo, Japan."
    URL = "https://www.city.shinagawa.tokyo.jp"
    COUNTRY = "jp"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Ebara 3-chome": {"area": "荏原3丁目"},
        "Nishioi 6-chome 1": {"area": "西大井6丁目1番"},
    }

    PARAMS = (text_field("area", "Town and chome"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your town and chome in Japanese, for example 荏原3丁目. Some chome "
            "are split by house number, if you enter only the chome you get the "
            "parts to choose from."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]

    retrieve = retrievers.HttpGetRetriever(_URL)
    parse = staticmethod(read_rows)
    preprocess = staticmethod(_days)

    transform = RowTransformer(
        type_value_map={
            "燃やすごみ": wt.GENERAL_WASTE,
            "陶器・ガラス・金属": wt.GENERAL_WASTE,
            "資源": wt.RECYCLABLES,
        },
        # Burnable and non-burnable share a type, so keep the name of the city.
        carry_raw_label=True,
    )
