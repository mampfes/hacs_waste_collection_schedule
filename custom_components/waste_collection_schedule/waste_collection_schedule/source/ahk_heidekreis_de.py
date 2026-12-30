"""AHK Heidekreis (ahk-heidekreis.de).

The provider replaced its waste management software at the turn of 2026/2027.
The former JSON API (``ahkwebapi.heidekreis.de``) still answers, but holds no
collection dates after 2026. The calendar now comes from an Athos
"WasteManagementServlet" wizard with the plain German
``CITYCHANGED``/``STREETCHANGED``/``forward`` progression (see ``gfa_lueneburg_de``).
The year is a ``Zeitraum`` radio on the first page; ``iterate_field`` runs the
wizard once per offered year.

The host sends its certificate without the issuing intermediate, hence
``verify=tls.AIA``.

``postcode`` is no longer needed to find an address. It stays an argument so
that entries configured for the former API keep loading.
"""

import re
from typing import ClassVar, final

from waste_collection_schedule import parsers, tls
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, house_number, postcode, street
from waste_collection_schedule.retrievers import AthosWasteManagementRetriever
from waste_collection_schedule.service.AthosWasteManagement import (
    AthosCalendarRequired,
    AthosOptionRequired,
)
from waste_collection_schedule.transformers import ICSTransformer

_SERVLET = (
    "https://netgateway.heidekreis.de/WasteManagementHeidekreis/WasteManagementServlet"
)

# Summaries of wheeled bins carry the bin kind and the collection rhythm, e.g.
# "Restmüll 2-Rad 04-wöchentl." or "Gelbe Tonne 4-Rad 02-wöchentl.".
_BIN_SUFFIX = re.compile(r"\s+\d-Rad\b.*$")


def _clean(label: str) -> str:
    return _BIN_SUFFIX.sub("", label).strip()


def _address(city, street, house_number, **_):
    return {
        "Ort": city,
        "Strasse": street,
        "Hausnummer": str(house_number),
        "Method": "POST",
    }


@final
class Source(BaseSource):
    TITLE = "AHK Heidekreis"
    DESCRIPTION = "Source for AHK Heidekreis, Germany (ahk-heidekreis.de)"
    URL = "https://www.ahk-heidekreis.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    HOWTO: ClassVar[dict] = {
        "en": (
            "Make sure that city, street and house number exactly match the "
            "entries offered by the form on "
            "https://www.ahk-heidekreis.de/fuer-privatkunden/abfuhrzeiten.html. "
            "The postcode is not used any more."
        ),
        "de": (
            "Ort, Straße und Hausnummer müssen genau den Einträgen entsprechen, "
            "die das Formular auf "
            "https://www.ahk-heidekreis.de/fuer-privatkunden/abfuhrzeiten.html "
            "anbietet. Die Postleitzahl wird nicht mehr verwendet."
        ),
    }

    TEST_CASES: ClassVar[dict] = {
        "Munster, Wagnerstr. 10": {
            "city": "Munster",
            "postcode": "29633",
            "street": "Wagnerstr.",
            "house_number": 10,
        },
        "Bad Fallingbostel, Konrad-Zuse-Str. 4": {
            "city": "Bad Fallingbostel",
            "postcode": 29683,
            "street": "Konrad-Zuse-Str.",
            "house_number": "4",
        },
    }

    PARAMS = (
        city(),
        postcode(),
        street(),
        house_number(),
    )

    retrieve = AthosWasteManagementRetriever(
        url=_SERVLET,
        verify=tls.AIA,
        iterate_field="Zeitraum",
        initial_validate=AthosOptionRequired("Ort", "city"),
        initial_params={
            "SubmitAction": "wasteDisposalServices",
            "InFrameMode": "FALSE",
        },
        steps=[
            {
                "submit_action": "CITYCHANGED",
                "fields": lambda **params: {**_address(**params), "Focus": "Ort"},
                "validate": AthosOptionRequired("Strasse", "street"),
            },
            {
                "submit_action": "STREETCHANGED",
                "fields": lambda **params: {**_address(**params), "Focus": "Strasse"},
                "validate": AthosOptionRequired("Hausnummer", "house_number"),
            },
            {"submit_action": "forward"},
            {
                "submit_action": "filedownload_ICAL",
                "fields": lambda **_: {
                    "ApplicationName": "com.athos.nl.mvc.abfterm.AbfuhrTerminModel",
                    "IsLastPage": "true",
                    "Method": "POST",
                    "PageName": "Terminliste",
                },
                "remove": ("Zeitraum", "Ort", "Strasse", "Hausnummer"),
                "validate": AthosCalendarRequired("city", "street", "house_number"),
            },
        ],
    )
    parse = parsers.EachResponse(parsers.IcsParser())
    transform = ICSTransformer(
        clean=_clean,
        type_value_map={
            "Restmüll": wt.GENERAL_WASTE,
            "Gelbe Tonne": wt.RECYCLABLES,
            "Papier": wt.PAPER,
            "Bioenergie": wt.ORGANIC,
            "Gartentonne": wt.GARDEN_WASTE,
            "Strauchschnitt": wt.GARDEN_WASTE,
            "Schadstoffmobil": wt.HAZARDOUS,
        },
    )
