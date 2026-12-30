"""SAT Servizi Ambientali Territoriali, province of Savona, Italy.

SAT serves 65 municipalities in the province of Savona. The calendar on
satservizi.org reads dated put-out rules from a public endpoint (see
``service/SatServizi.py``); this source reads the same endpoint, so every
municipality SAT publishes a calendar for works, not just the ones listed
in ``doc/regions/satservizi_it.yaml``.

At the time of writing 58 of the 65 municipalities have a published
calendar. Borghetto Santo Spirito, Casanova Lerrone, Castelvecchio di
Rocca Barbena, Massimino, Piana Crixia, Tovo San Giacomo and Villanova
d'Albenga answer with no usable rules yet; they will start working if SAT publishes their
calendars under those names. Fifteen municipalities split the schedule
into collection areas (the API's ``type_id``); for those, ``area`` must
name one of the published areas, and the error lists them when it is
missing or wrong.

The dates are the put-out days the SAT calendar shows (for Cisano sul
Neva, for example, waste is put out between 20:00 and 24:00 and collected
the following day).
"""

from typing import ClassVar, NotRequired, TypedDict, final

from waste_collection_schedule import parsers, regions
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.service.SatServizi import (
    API_URL,
    ConnectionsPreprocessor,
)
from waste_collection_schedule.transformers import ICSTransformer


class _Connection(TypedDict):
    """One dated put-out rule from the SAT connections endpoint."""

    type_id: str
    garbage: str
    day_type: str
    days: list[str]
    day_from: str
    day_to: str
    time_from: NotRequired[str]
    time_to: NotRequired[str]
    notes: NotRequired[str]


def _has_calendar(response, source) -> bool:
    """True when SAT published rules for the municipality.

    A municipality without a published calendar (or a misspelt name)
    answers 404 with a ``no_connections`` body; an empty list is handled
    by the preprocessor with the same argument error.
    """
    return response.status_code == 200


@final
class Source(BaseSource):
    TITLE = "SAT Servizi Ambientali Territoriali"
    DESCRIPTION = (
        "Waste collection schedule for the municipalities served by SAT "
        "in the province of Savona, Italy."
    )
    URL = "https://www.satservizi.org"
    COUNTRY = "it"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Cisano sul Neva": {"municipality": "Cisano sul Neva"},
        "Albenga (UD porta a porta frazioni)": {
            "municipality": "Albenga",
            "area": "UD porta a porta frazioni",
        },
        "Bergeggi": {"municipality": "Bergeggi"},
        "Arnasco": {"municipality": "Arnasco"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Albenga without area": {"municipality": "Albenga"},
        "Unknown municipality": {"municipality": "Comune Inesistente"},
    }

    PARAMS = (
        municipality(),
        district(field="area", optional=True),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GLASS,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
        wt.ELECTRONICS,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your municipality as named on satservizi.org. Only "
            "municipalities split into collection areas need the area, "
            "exactly as SAT names it (for example 'UD centro storico'); "
            "leave it empty otherwise. The dates are the days waste is "
            "put out. Borghetto Santo Spirito, Casanova Lerrone, "
            "Castelvecchio di Rocca Barbena, Massimino, Piana Crixia, "
            "Tovo San Giacomo and Villanova d'Albenga have no calendar "
            "published "
            "by SAT yet."
        ),
        "it": (
            "Inserisci il comune come indicato su satservizi.org. La zona "
            "serve solo per i comuni divisi in aree di raccolta, con il "
            "nome esatto usato da SAT (per esempio 'UD centro storico'); "
            "altrimenti lasciala vuota. Le date sono i giorni di "
            "esposizione dei rifiuti. Borghetto Santo Spirito, Casanova "
            "Lerrone, Castelvecchio di Rocca Barbena, Massimino, Piana "
            "Crixia, Tovo San Giacomo e Villanova d'Albenga non hanno "
            "ancora un "
            "calendario pubblicato da SAT."
        ),
    }

    REGIONS = regions.from_yaml(
        "satservizi_it", municipality="municipality", area="area"
    )

    retrieve = HttpGetRetriever(
        url=API_URL,
        params=lambda municipality, **_: {"location_id": municipality},
    )
    parse = parsers.ArgumentGuard(
        parsers.JsonParser(shape=list[_Connection]),
        argument="municipality",
        matches=_has_calendar,
        hint=(
            "SAT has not published a collection calendar for this "
            "municipality yet, or the name does not match the one on "
            "satservizi.org."
        ),
    )
    preprocess = ConnectionsPreprocessor()
    transform = ICSTransformer(
        type_value_map={
            "Carta": wt.PAPER,
            "Frazione vegetale": wt.GARDEN_WASTE,
            "Imballaggi plastica e metalli": wt.RECYCLABLES,
            "Ingombranti e RAEE": [wt.BULKY_WASTE, wt.ELECTRONICS],
            "Residuo secco": wt.GENERAL_WASTE,
            "Rifiuto secco": wt.GENERAL_WASTE,
            "Sfalci e potature": wt.GARDEN_WASTE,
            "Umido": wt.ORGANIC,
            "Vetro": wt.GLASS,
            "vetro": wt.GLASS,
        }
    )
