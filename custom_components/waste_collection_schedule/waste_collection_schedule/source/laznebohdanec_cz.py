from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.preprocessors import Deduplicate
from waste_collection_schedule.service.BohdanecXlsxCalendar import (
    CalendarParser,
    CalendarRetriever,
)
from waste_collection_schedule.transformers import JsonTransformer


@final
class Source(BaseSource):
    TITLE = "Lázně Bohdaneč"
    DESCRIPTION = "Source of city waste collection calendar (paper/plastic/mixed) of Lázně Bohdaneč."
    URL = "https://lazne.bohdanec.cz/svozovy%2Dkalendar/ms-2523"
    TEST_CASES: ClassVar[dict] = {"Lázně Bohdaneč": {}}
    HOWTO: ClassVar[dict] = {
        "en": (
            "By default no arguments are required. The integration automatically retrieves "
            "and combines available XLSX calendars for the current and upcoming years from "
            'the official city page ("Odpady" -> "Svozový kalendář"), including its confirmation page.\n'
            "* To use only one calendar, copy its direct XLSX download URL and set `url`.\n"
            "* Alternatively, download the XLSX file, upload it to Home Assistant and set `file` to its local path.\n"
            "* If you enable dedicated calendars per waste type, set colors per calendar in the HA calendar UI."
        )
    }
    COUNTRY = "cz"
    PARAMS = (
        text_field("url", "Direct XLSX URL", optional=True),
        text_field("file", "Local XLSX file", optional=True),
    )

    retrieve = CalendarRetriever()
    parse = CalendarParser()
    preprocess = Deduplicate(key=lambda row: (row["date"], row["type"]))
    transform = JsonTransformer(
        date_key="date",
        type_key="type",
        type_value_map={
            "Komunální odpad": wt.GENERAL_WASTE,
            "Plast": wt.PLASTIC,
            "Papír": wt.PAPER,
        },
    )
