from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street
from waste_collection_schedule.service.RiSKommunalAT import (
    RiSKommunalParser,
    RiSKommunalRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.kirchham.at"


@final
class Source(BaseSource):
    TITLE = "Kirchham"
    DESCRIPTION = "Source for Kirchham (Upper Austria), Austria."
    URL = _BASE_URL
    COUNTRY = "at"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Alpenblick 1": {
            "strasse": "Alpenblick",
            "hausnummer": "1",
        },
        "Bergham 1": {
            "strasse": "Bergham",
            "hausnummer": "1",
        },
    }

    PARAMS = (
        street("strasse"),
        house_number("hausnummer"),
    )

    retrieve = RiSKommunalRetriever(
        base_url=_BASE_URL,
        query_params={
            "sprache": "1",
            "menuonr": "226234574",
        },
        strasse_param="strasse",
        hausnummer_param="hausnummer",
        selection_url=(
            "https://www.kirchham.at/system/web/kalender.aspx"
            "?sprache=1&menuonr=226234574"
        ),
    )
    parse = RiSKommunalParser()

    # "Restabfall 4-wöchentlich" is cadence-suffixed and does not match the
    # shared vocabulary's plain "restabfall" alias verbatim; Bioabfall,
    # Altpapier and Gelbe Tonne resolve unmapped.
    transform = ICSTransformer(
        type_value_map={
            "Restabfall 4-wöchentlich": wt.GENERAL_WASTE,
        },
    )
