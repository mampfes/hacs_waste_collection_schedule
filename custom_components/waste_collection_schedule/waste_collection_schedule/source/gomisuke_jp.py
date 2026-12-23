"""Source for the Gomisuke (ゴミスケ) garbage separation app of G-Place."""

from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.regions import region
from waste_collection_schedule.service.Gomisuke import (
    GomisukeCalendarParser,
    GomisukeRetriever,
    fetch_area_choices,
)
from waste_collection_schedule.transformers import RowTransformer

# Verified active Gomisuke apps: the numeric id from the app's package name
# (jp.gomisuke.app.Gomisuke<NNNN>) paired with its municipality.
APPS = {
    "0034": "武蔵村山市 / Musashimurayama",
    "0013": "小金井市 / Koganei",
    "0027": "長岡京市 / Nagaokakyo",
}


# Waste categories seen in files/type.plist across Gomisuke apps, mapped to
# canonical types. Japanese is not a shared vocabulary language, so the labels
# are mapped here rather than through the vocabulary resolver.
TYPE_VALUE_MAP = {
    # Musashimurayama (0034) labels
    "可燃ごみ": wt.GENERAL_WASTE,  # burnable waste
    # Non-burnable waste: left UNMAPPED on purpose. The canonical vocabulary
    # has no "non-combustible" type, and folding it into GENERAL_WASTE hides
    # its monthly cadence (2nd Wednesday in Musashimurayama) behind the same
    # label as the twice-weekly burnable stream. Under its own name it can
    # still be customized/iconed distinctly.
    # "不燃ごみ": wt.GENERAL_WASTE,
    "容器包装プラスチック": wt.PLASTIC,  # plastic containers and packaging
    "かん・金属(スプレー缶を含む)": wt.METAL,  # cans and metal incl. spray cans
    "ペットボトル": wt.PLASTIC,  # PET bottles
    "ライター・びん・有害物": wt.HAZARDOUS,  # lighters, glass, hazardous items
    "古紙・布・枝・ぬいぐるみ・かばん・ベルト": wt.PAPER,  # paper, cloth, branches...
    # Koganei (0013) labels
    "燃やすごみ": wt.GENERAL_WASTE,
    "燃やさないごみ": wt.GENERAL_WASTE,
    "不燃ごみ": wt.GENERAL_WASTE,
    "プラスチックごみ": wt.PLASTIC,
    "びん": wt.GLASS,
    "有害ごみ": wt.HAZARDOUS,
    "スプレー缶": wt.HAZARDOUS,  # spray cans (pierced, collected as hazardous)
    "空き缶": wt.METAL,
    "金属": wt.METAL,
    "古紙": wt.PAPER,
    "布": wt.TEXTILES,
    "枝木・雑草類・落ち葉": wt.GARDEN_WASTE,
    # Nagaokakyo (0027) labels
    "アルミ缶": wt.METAL,
    "スチール缶": wt.METAL,
    "スプレー缶・カセットボンベ": wt.HAZARDOUS,
    "その他不燃物": wt.GENERAL_WASTE,
    "その他プラスチック": wt.PLASTIC,
    "空きビン・無色": wt.GLASS,
    "空きビン・茶色": wt.GLASS,
    "空きビン・その他の色": wt.GLASS,
    "筒型乾電池": wt.HAZARDOUS,
    "蛍光灯": wt.HAZARDOUS,
    "古紙等": wt.PAPER,
}


@final
class Source(BaseSource):
    TITLE = "Gomisuke (ゴミスケ)"
    DESCRIPTION = (
        "Source for Japanese municipalities using the Gomisuke garbage "
        "separation app of G-Place Corporation."
    )
    URL = "https://gomisuke.jp"
    COUNTRY = "jp"
    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list] = ["@newb23"]
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.GLASS,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
        wt.TEXTILES,
        wt.METAL,
        wt.PLASTIC,
    ]
    REGIONS = tuple(region(name, app_id=app_id) for app_id, name in APPS.items())

    TEST_CASES: ClassVar[dict] = {
        "Musashimurayama Area 1 (Honmachi, Nakato, Chu-o, Shimei)": {
            "app_id": "0034",
            "area": "1",
        },
        "Musashimurayama Area 2 (Inadaira, Zanbori, Mitsufuji)": {
            "app_id": "0034",
            "area": "2",
        },
        "Koganei Area 1 (Nukui-kitamachi)": {
            "app_id": "0013",
            "area": "1",
        },
        "Nagaokakyo Area 2 (Ichimonbashi, Ichizuka, Kaida)": {
            "app_id": "0027",
            "area": "2",
        },
    }

    PARAMS = (
        cascading_select(
            ("app_id", "Municipality"),
            ("area", "Area"),
        ),
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> "list[tuple[str, str]]":
        """Options for one cascade level given the levels chosen so far."""
        if field == "app_id":
            # (visible municipality name, stored app id) pairs.
            return [(name, app_id) for app_id, name in APPS.items()]
        if field != "area":
            return []
        app_id = selections.get("app_id")
        if not app_id:
            return []
        return fetch_area_choices(str(app_id))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Select your municipality and then your collection area. The area "
            "is shown in the municipality's Gomisuke app after selecting your "
            "neighbourhood (e.g. `1` for the first area, or the neighbourhood "
            "name like `本町、中藤、中央、神明、学園3丁目`)."
        ),
    }

    retrieve = GomisukeRetriever()
    parse = GomisukeCalendarParser()
    transform = RowTransformer(
        type_value_map=TYPE_VALUE_MAP,
        # Several categories share a type and a day (e.g. Nagaokakyo's three
        # glass colours), so keep the provider's label to tell them apart.
        carry_raw_label=True,
    )
