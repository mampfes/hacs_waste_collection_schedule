"""AMA Roma, Rome, Italy.

AMA's collection calendar page asks for a street and house number and
shows the weekly emptying (street bins) or put-out (door-to-door)
calendar for the five fractions: plastic and metals, glass, paper,
organic and residual waste. This source reads the same public endpoint
(see ``service/AmaRoma.py``), so the rhythm is the one AMA publishes for
the exact address, not a city-wide table.

AMA publishes only the weekly rhythm: public holidays and strikes are
not included. Glass is collected through street bells in most of Rome
and may not appear for door-to-door addresses.
"""

from typing import ClassVar, TypedDict, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.service.AmaRoma import (
    API_URL,
    DifferenziataPreprocessor,
)
from waste_collection_schedule.transformers import ICSTransformer


class _Payload(TypedDict, total=False):
    result: list


@final
class Source(BaseSource):
    TITLE = "AMA Roma"
    DESCRIPTION = (
        "Waste collection schedule for Rome, Italy, by street and house number (AMA)."
    )
    URL = "https://www.amaroma.it/it/servizi/calendario-svuotamento-contenitori"
    COUNTRY = "it"
    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@ElDany90"]

    TEST_CASES: ClassVar[dict] = {
        "Via Nomentana 44 (porta a porta)": {
            "street": "VIA NOMENTANA",
            "house_number": "44",
        },
        "Via Tuscolana 100 (cassonetti stradali)": {
            "street": "VIA TUSCOLANA",
            "house_number": "100",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown street": {
            "street": "VIA INESISTENTE XYZ",
            "house_number": "1",
        },
    }

    PARAMS = (street(), house_number())

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GLASS,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number in Rome as written on "
            "amaroma.it (for example 'VIA NOMENTANA' and '44'). AMA "
            "publishes only the weekly rhythm, so public holidays and "
            "strikes are not included."
        ),
        "it": (
            "Inserisci via e numero civico a Roma come indicati su "
            "amaroma.it (per esempio 'VIA NOMENTANA' e '44'). AMA "
            "pubblica solo il ritmo settimanale: festività e scioperi "
            "non sono inclusi."
        ),
    }

    retrieve = HttpGetRetriever(
        url=API_URL,
        params=lambda street, house_number, **_: {
            "via": street,
            "civico": house_number,
        },
    )
    parse = parsers.JsonParser(shape=_Payload)
    preprocess = DifferenziataPreprocessor()
    transform = ICSTransformer(
        type_value_map={
            "RIFIUTO INDIFFERENZIATO": wt.GENERAL_WASTE,
            "RIFIUTO RD CARTA": wt.PAPER,
            "RIFIUTO RD MULTIMATERIALE": wt.RECYCLABLES,
            "RIFIUTO RD UMIDO": wt.ORGANIC,
            "RIFIUTO RD VETRO": wt.GLASS,
            "RIFIUTO VETRO": wt.GLASS,
        }
    )
