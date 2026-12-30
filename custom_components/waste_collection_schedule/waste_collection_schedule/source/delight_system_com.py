import re
from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    dropdown,
    municipality,
    text_field,
)
from waste_collection_schedule.service.ThreeR import (
    LANGUAGE_CODES,
    ThreeRCalendarParser,
    ThreeRRetriever,
)
from waste_collection_schedule.transformers import RowTransformer

# The ThreeR app's whole conversation (municipality, area tree, throwaway user,
# calendar) is the platform's, in ``service/ThreeR.py``.


_TYPE_VALUE_MAP = {
    # Shinjuku (English)
    "Burning garbage": wt.GENERAL_WASTE,
    "Metal, pottery, glass garbage": wt.GENERAL_WASTE,  # non-burnable
    "Bottle, can, PET bottles": wt.RECYCLABLES,
    "Recyclable Plastic": wt.PLASTIC,
    "Spray can, cassette gas cylinders, batteries": wt.HAZARDOUS,
    "used paper": wt.PAPER,
    # Osaka (Japanese)
    "普通ごみ": wt.GENERAL_WASTE,
    "資源ごみ": wt.RECYCLABLES,  # cans, bottles, PET bottles
    "プラスチック資源": wt.PLASTIC,
}


@final
class Source(BaseSource):
    TITLE = "ThreeR"
    DESCRIPTION = (
        "Source for Japanese municipalities using the ThreeR garbage collection app."
    )
    URL = "https://threer1.delight-system.com"
    COUNTRY = "jp"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Shinjuku Aizumi-cho (by municipality id)": {
            "municipality": "shinjukuku",
            "area_name": "Aizumi-cho",
            "language_code": "en",
        },
        "Shinjuku Aizumi-cho (by municipality name)": {
            "municipality": "Shinjuku City",
            "area_name": "Aizumi-cho",
            "language_code": "en",
        },
        "Shinjuku Okubo 1 chome (town / chome)": {
            "municipality": "shinjukuku",
            "area_name": "Okubo / 1 chome",
            "language_code": "en",
        },
        "Osaka Kita ward Ukita 1-chome 2-ban 2-5 go (ward / chome / ban / go)": {
            "municipality": "大阪市",
            "area_name": "北区 / 浮田1丁目 / 2番 / 2～5号",
            "language_code": "ja",
        },
    }

    PARAMS = (
        dropdown("language_code", LANGUAGE_CODES, "Language"),
        municipality(),
        # Let the retriever offer the top-level areas when this is empty.
        text_field("area_name", "Area name", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your municipality and neighbourhood exactly as shown in the "
            "ThreeR garbage app (e.g. municipality `Shinjuku City`, area "
            "`Aizumi-cho`). Where the app asks for several levels, enter all of "
            "them, separated by ` / ` (e.g. `Okubo / 1 chome`). If a value is not "
            "recognised, the setup form will offer matching options from the "
            "live API."
        ),
    }

    retrieve = ThreeRRetriever()
    parse = ThreeRCalendarParser()
    transform = RowTransformer(
        type_value_map=_TYPE_VALUE_MAP,
        # Osaka appends the time window: "普通ごみ（8:30～10:30）".
        clean=lambda label: re.sub(r"（[\d:～]+）$", "", label.strip()),
        carry_raw_label=True,
    )
