"""Contarina S.p.A, Priula basin (province of Treviso), Italy.

Contarina publishes a dated ICS calendar per collection zone (54 zones
for 49 municipalities, holidays already reflected) from the endpoint
behind its ecocalendario. This dedicated source replaces the generic
ICS preset, where users had to hand-edit the zone id into the URL:
here the zone is picked by name from a dropdown.

Event summaries look like "Treviso - cintura urbana: Carta, Umido";
the parser trims the zone prefix and splits combined rounds.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, regions
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.transformers import ICSTransformer

API_URL = "https://contarina.it/ajax/moduli/appbugfixapi/genera_ics_calendari"

ZONES: dict[str, int] = {
    "Treviso - cintura urbana": 1,
    "Treviso - fuori mura": 2,
    "Treviso - centro storico": 3,
    "Arcade": 4,
    "Breda di Piave": 5,
    "Carbonera": 6,
    "Casale sul Sile": 7,
    "Casier": 8,
    "Giavera del Montello": 9,
    "Maserada sul Piave": 10,
    "Monastier di Treviso": 11,
    "Morgano": 12,
    "Nervesa della Battaglia": 13,
    "Paese": 14,
    "Ponzano Veneto": 15,
    "Povegliano": 16,
    "Preganziol": 17,
    "Quinto di Treviso": 18,
    "Roncade": 19,
    "San Biagio di Callalta": 20,
    "Silea": 21,
    "Spresiano": 22,
    "Susegana": 23,
    "Villorba": 24,
    "Volpago del Montello": 25,
    "Zenson di Piave": 26,
    "Zero Branco": 27,
    "Altivole": 28,
    "Asolo - centro storico": 29,
    "Asolo - fuori centro storico": 30,
    "Borso del Grappa": 31,
    "Caerano di San Marco": 32,
    "Castelcucco": 33,
    "Castelfranco Veneto - centro storico": 34,
    "Castelfranco Veneto - fuori centro storico": 35,
    "Castello di Godego": 36,
    "Cavaso del Tomba": 37,
    "Cornuda": 38,
    "Crocetta del Montello": 40,
    "Fonte": 41,
    "Istrana": 42,
    "Loria": 43,
    "Maser": 44,
    "Monfumo": 45,
    "Montebelluna - centro storico": 46,
    "Montebelluna - fuori centro storico": 47,
    "Pederobba": 49,
    "Possagno": 50,
    "Resana": 51,
    "Riese Pio X": 52,
    "San Zenone degli Ezzelini": 53,
    "Trevignano": 54,
    "Vedelago": 55,
    "Pieve del Grappa": 56,
}


@final
class Source(BaseSource):
    TITLE = "Contarina S.p.A"
    DESCRIPTION = (
        "Waste collection schedule for the 49 municipalities served by "
        "Contarina in the Priula basin, province of Treviso, Italy."
    )
    URL = "https://contarina.it"
    COUNTRY = "it"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@ElDany90"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Treviso - cintura urbana": {"zone": "Treviso - cintura urbana"},
        "Montebelluna - centro storico": {"zone": "Montebelluna - centro storico"},
    }

    PARAMS = (dropdown("zone", list(ZONES)),)

    WASTE_TYPES: ClassVar[list] = [
        wt.PAPER,
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.GARDEN_WASTE,
        wt.RECYCLABLES,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Select your municipality or collection zone as named on "
            "contarina.it. Treviso, Asolo, Castelfranco Veneto and "
            "Montebelluna are split into zones; every other municipality "
            "is a single zone."
        ),
        "it": (
            "Seleziona il comune o la zona di raccolta come indicato su "
            "contarina.it. Treviso, Asolo, Castelfranco Veneto e "
            "Montebelluna sono divisi in zone; gli altri comuni sono una "
            "zona unica."
        ),
    }

    REGIONS = regions.from_yaml("contarina_it", zone="zone")

    retrieve = HttpGetRetriever(
        url=API_URL,
        params=lambda zone, **_: {"id_zona": ZONES[zone]},
    )
    parse = parsers.IcsParser(regex=r".*: (.*)", split_at=", ")
    transform = ICSTransformer(
        type_value_map={
            "Carta": wt.PAPER,
            "Secco": wt.GENERAL_WASTE,
            "Umido": wt.ORGANIC,
            "Vegetale": wt.GARDEN_WASTE,
            "VPL": wt.RECYCLABLES,
        }
    )
