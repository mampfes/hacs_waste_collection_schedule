"""COGESA S.p.A., Abruzzo, Italy.

COGESA publishes a dated PDF eco-calendar per municipality on
cogesambiente.it (see ``service/Cogesa.py``), split by domestic /
non-domestic users and, for Sulmona, into Zona A and Zona B. Public
holidays are already reflected in the printed dates. Containers are
put out between 22:00 the evening before and 06:00 on collection day.

Verified on 2026-12-22 against the live site: 51 municipalities
publish a calendar this way (``doc/regions/cogesa_it.yaml``). Other
COGESA shareholder municipalities are served by different operators
or publish no calendar file there, and raise an argument error.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, regions
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, dropdown, municipality
from waste_collection_schedule.preprocessors import Compose, Deduplicate
from waste_collection_schedule.service.Cogesa import (
    BASE_URL,
    CogesaGrid,
    CogesaRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer


@final
class Source(BaseSource):
    TITLE = "COGESA S.p.A."
    DESCRIPTION = (
        "Waste collection schedule for the municipalities served by "
        "COGESA in Abruzzo, Italy."
    )
    URL = BASE_URL
    COUNTRY = "it"
    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@ElDany90"]

    TEST_CASES: ClassVar[dict] = {
        "Sulmona (Zona A)": {"municipality": "sulmona", "area": "Zona A"},
        "Sulmona (Zona B, non-domestica)": {
            "municipality": "sulmona",
            "area": "Zona B",
            "user_type": "non-domestica",
        },
        "Cansano": {"municipality": "cansano"},
        "Acciano (Valle Subequana)": {"municipality": "acciano"},
        "Raiano": {"municipality": "raiano"},
        "Pettorano sul Gizio (non-domestica)": {
            "municipality": "pettorano-sul-gizio",
            "user_type": "non-domestica",
        },
        "Corfinio": {"municipality": "corfinio"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Sulmona without area": {"municipality": "sulmona"},
        "Unknown municipality": {"municipality": "comune-inesistente"},
        "Prata d'Ansidonia non-domestica": {
            "municipality": "prata-dansidonia",
            "user_type": "non-domestica",
        },
    }

    PARAMS = (
        municipality(),
        district(field="area", optional=True),
        dropdown(
            "user_type",
            ["domestica", "non-domestica"],
            label="User type",
            default="domestica",
        ),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GLASS,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your municipality as named in the COGESA eco-calendar "
            "list on cogesambiente.it. Only Sulmona is split into "
            "collection zones and needs the area ('Zona A' or 'Zona B', "
            "as printed on its calendar); leave it empty otherwise. "
            "Choose 'non-domestica' for the business calendar where "
            "COGESA publishes one. Put containers out between 22:00 the "
            "evening before and 06:00 on collection day."
        ),
        "it": (
            "Inserisci il comune come indicato nell'elenco degli "
            "eco-calendari COGESA su cogesambiente.it. Solo Sulmona è "
            "divisa in zone di raccolta e richiede la zona ('Zona A' o "
            "'Zona B', come stampata sul suo calendario); altrimenti "
            "lasciala vuota. Scegli 'non-domestica' per il calendario "
            "delle attività dove COGESA lo pubblica. Esporre i "
            "contenitori dalle 22:00 della sera precedente alle 6:00 "
            "del giorno di raccolta."
        ),
    }

    REGIONS = regions.from_yaml("cogesa_it", municipality="municipality", area="area")

    retrieve = CogesaRetriever()
    parse = parsers.EachResponse(
        parsers.PdfTableParser(min_words=200),
        then=CogesaGrid(),
    )
    preprocess = Compose(Deduplicate())
    transform = ICSTransformer(
        type_value_map={
            "SECCO": wt.GENERAL_WASTE,
            "ORGANICO": wt.ORGANIC,
            "CARTA": wt.PAPER,
            "PLASTICA": wt.RECYCLABLES,
            "VETRO": wt.GLASS,
        }
    )
