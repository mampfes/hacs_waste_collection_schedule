"""Landkreis Erlangen-Höchstadt."""

from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, street
from waste_collection_schedule.service.ErlangenHoechstadtRetriever import (
    ErlangenHoechstadtRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://www.erlangen-hoechstadt.de/Aktuelles/Abfallkalender/index.php"
_BASE_URL = "https://www.erlangen-hoechstadt.de"


@final
class Source(BaseSource):
    TITLE = "Landkreis Erlangen-Höchstadt"
    DESCRIPTION = "Source for Landkreis Erlangen-Höchstadt"
    URL = "https://www.erlangen-hoechstadt.de/"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Höchstadt": {"city": "Höchstadt", "street": "Böhmerwaldstraße"},
        "Brand": {"city": "Eckental", "street": "Eckenhaid, Amselweg"},
        "Ortsteile": {"city": "Wachenroth", "street": "Ort inkl. aller Ortsteile"},
        "Legacy uppercase": {"city": "HEMHOFEN", "street": "HEMHOFEN"},
        "Full street label": {
            "city": "Baiersdorf",
            "street": "Baiersdorf, Ort (Baiersdorf)",
        },
    }

    PARAMS = (city(), street())

    retrieve = ErlangenHoechstadtRetriever(
        _BASE_URL,
        refid_page_url=_URL,
    )

    parse = parsers.IcsParser(split_at=" / ")

    WASTE_TYPES: ClassVar[list] = [
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.HAZARDOUS,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]
    transform = ICSTransformer(
        type_value_map={
            "Restmüllcontainer": wt.GENERAL_WASTE,
            "Problemabfall": wt.HAZARDOUS,
        },
        clean=lambda summary: summary.split(" , ")[0],
    )
