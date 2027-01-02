"""SMND - Syndicat Mixte Nord Dauphiné, France."""

from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality, street
from waste_collection_schedule.parsers import PdfTextParser
from waste_collection_schedule.preprocessors import Compose, RecurrenceExpander
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.service.SmndStreetCalendar import (
    street_schedules,
)
from waste_collection_schedule.transformers import ICSTransformer

PDF_URL = (
    "https://smnd.fr/wp-content/uploads/2021/12/"
    "secteurs-de-collecte-st-pierre-de-chandieu.pdf"
)


@final
class Source(BaseSource):
    """SMND waste collection source."""

    TITLE = "SMND - Syndicat Mixte Nord Dauphiné"

    DESCRIPTION = "Waste collection schedules for Saint-Pierre-de-Chandieu."

    URL = "https://smnd.fr"
    COUNTRY = "fr"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Saint-Pierre-de-Chandieu - Chemin des Crêtes": {
            "commune": "Saint-Pierre-de-Chandieu",
            "street": "Chemin des Crêtes",
        },
    }

    PARAMS = (
        municipality("commune"),
        street(),
    )

    HOWTO: ClassVar[dict] = {
        "fr": (
            "Saisissez Saint-Pierre-de-Chandieu comme commune et indiquez votre rue."
        ),
    }

    retrieve = HttpGetRetriever(
        url=PDF_URL,
    )

    parse = PdfTextParser(
        min_chars=50,
    )

    preprocess = Compose(
        street_schedules,
        RecurrenceExpander(lambda schedule, source: [schedule]),
    )

    transform = ICSTransformer(
        type_value_map={
            "Ordures ménagères": wt.GENERAL_WASTE,
            "Bac jaune": wt.RECYCLABLES,
        }
    )
