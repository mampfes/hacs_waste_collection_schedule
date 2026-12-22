"""Idealservice "Rifiuto Zero", Italy.

Idealservice's public portal (serviziambientali.idealservice.it) shows
a dated collection calendar per municipality, split by zone and user
type; this source reads the same undocumented data endpoint the
calendar page uses (see ``service/Idealservice.py``), one week per
request, eight weeks per fetch. Public holidays are already reflected
in the published dates.

Verified on 2026-12-22 against all 172 municipalities listed on the
portal: 60 publish a real dated calendar (see
``doc/regions/idealservice_it.yaml``). The rest answer no active
calendar, only a placeholder "Base" tab (including the Genoa-province
municipalities), or only street sweeping; those raise an argument
error instead of returning invented dates, and will start working if
Idealservice publishes real calendars for them.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, regions, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, dropdown, municipality
from waste_collection_schedule.service.Idealservice import (
    BASE_URL,
    CalendarioParser,
    CalendarioPreprocessor,
    slugify,
    week_starts,
)
from waste_collection_schedule.transformers import ICSTransformer


@final
class Source(BaseSource):
    TITLE = "Idealservice Rifiuto Zero"
    DESCRIPTION = (
        "Waste collection schedule for the municipalities served by "
        "Idealservice in Italy."
    )
    URL = BASE_URL
    COUNTRY = "it"
    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@ElDany90"]

    TEST_CASES: ClassVar[dict] = {
        "Arco (Utenze Domestiche Zona A)": {
            "municipality": "arco",
            "area": "Utenze Domestiche Zona A",
        },
        "Corbetta (Zona B)": {"municipality": "corbetta", "area": "Zona B"},
        "Acquapendente": {"municipality": "acquapendente"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Arco without area": {"municipality": "arco"},
        "Camogli placeholder calendar": {"municipality": "camogli"},
        "Udine no active calendar": {"municipality": "udine"},
        "Unknown municipality": {"municipality": "comune-inesistente"},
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
        wt.PLASTIC,
        wt.RECYCLABLES,
        wt.GLASS,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
        wt.ELECTRONICS,
        wt.OTHER,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your municipality as named on "
            "serviziambientali.idealservice.it. Only municipalities "
            "split into collection zones need the area, exactly as the "
            "portal names it (for example 'Zona A'); leave it empty "
            "otherwise. Many municipalities on the portal have no real "
            "calendar published yet and will report an error."
        ),
        "it": (
            "Inserisci il comune come indicato su "
            "serviziambientali.idealservice.it. La zona serve solo per "
            "i comuni divisi in aree di raccolta, con il nome esatto "
            "usato dal portale (per esempio 'Zona A'); altrimenti "
            "lasciala vuota. Molti comuni sul portale non hanno ancora "
            "un calendario reale pubblicato e daranno errore."
        ),
    }

    REGIONS = regions.from_yaml(
        "idealservice_it", municipality="municipality", area="area"
    )

    retrieve = retrievers.FanOutRetriever(
        targets=lambda _source, _context: week_starts(),
        fetch=retrievers.Request(
            lambda week, _context, municipality, **_: (
                f"{BASE_URL}/comuni/{slugify(municipality)}/calendario.data"
            ),
            params=lambda week, _context, user_type, **_: {
                "settimana": week,
                "tipologiaUtenza": user_type,
            },
            raise_for_status=False,
        ),
    )
    parse = parsers.EachResponse(CalendarioParser())
    preprocess = CalendarioPreprocessor()
    transform = ICSTransformer(
        type_value_map={
            "SECCO_RESIDUO": wt.GENERAL_WASTE,
            "ORGANICO": wt.ORGANIC,
            "CARTA_E_CARTONE": wt.PAPER,
            "PLASTICA": wt.PLASTIC,
            "PLASTICA_E_LATTINE": wt.RECYCLABLES,
            "VETRO": wt.GLASS,
            "VETRO_E_LATTINE": wt.GLASS,
            "VERDE_E_SFALCI": wt.GARDEN_WASTE,
            "INGOMBRANTI_E_RAEE": wt.BULKY_WASTE,
            "NYLON": wt.OTHER,
            "NYLON_E_POLISTIROLO": wt.OTHER,
            "PANNOLINI": wt.OTHER,
        }
    )
