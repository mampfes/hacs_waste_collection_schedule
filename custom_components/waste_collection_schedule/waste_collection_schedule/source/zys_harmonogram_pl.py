from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    city,
    house_number,
    street,
    text_field,
)
from waste_collection_schedule.service.Sepan import SepanReportParser, SepanRetriever
from waste_collection_schedule.transformers import ICSTransformer

# PUK ZYS runs the shared SEPAN/ICHI System platform (service/Sepan.py) with one
# folder per commune. The folder is no longer suffixed with the year: `/years`
# lists the published years and each report needs the address's token.
_API_URL = "https://zys-harmonogram.smok.net.pl/{commune}"

# The Polish column headers map onto canonical waste types. Any other column
# (Kostrzyn's "Choinki", the Christmas tree round) keeps the provider's name.
_TYPE_MAP = {
    "zmieszane odpady komunalne": wt.GENERAL_WASTE,
    "papier": wt.PAPER,
    "metale i tworzywa sztuczne": wt.RECYCLABLES,
    "szkło": wt.GLASS,
    "bioodpady": wt.ORGANIC,
}


@final
class Source(BaseSource):
    TITLE = "Kleszczewo/Kostrzyn"
    DESCRIPTION = "Source for Kleszczewo/Kostrzyn commune garbage collection"
    URL = "https://www.puk-zys.pl/index.php"
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@markvp"]
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GLASS,
        wt.ORGANIC,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Street Name": {
            "city": "Komorniki",
            "street_name": "Komorniki",
            "street_number": "93/2",
            "commune_name": "Kleszczewo",
        },
        "Kostrzyn commune": {
            "city": "Antonin",
            "street_name": "Antonin",
            "street_number": "1",
            "commune_name": "Kostrzyn",
        },
    }

    PARAMS = (
        text_field("commune_name", label="Commune"),
        city(),
        street(field="street_name"),
        house_number(field="street_number"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the commune (e.g. 'Kleszczewo'), then your city, street and "
            "house number exactly as they appear in the lookup at "
            "https://www.puk-zys.pl/index.php. Matching is case-insensitive."
        ),
    }

    retrieve = SepanRetriever(
        base_urls=[_API_URL],
        city="city",
        street="street_name",
        number="street_number",
        commune="commune_name",
    )

    parse = SepanReportParser()

    transform = ICSTransformer(type_value_map=_TYPE_MAP)
