"""Burgenländischer Müllverband (bmv.at).

Demonstrates: the Athos "WasteManagementServlet" wizard's Austrian
(``udb.at``) variant. Same mechanics as the German deployments (initial GET,
scrape hidden state, a sequence of field-setting POSTs, a final download
POST) but a different step shape: each field is set one at a time behind a
``Focus``/``changedEvent`` pair rather than the German
``CITYCHANGED``/``STREETCHANGED``/``forward`` progression, and the final step
must drop the address fields (``remove=``) rather than resend them.

Some addresses get an extra page asking for the customer number after the house
number; that step is conditional (``when=``).
"""

import re
from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    city,
    customer_number,
    house_number,
    street,
)
from waste_collection_schedule.retrievers import AthosWasteManagementRetriever
from waste_collection_schedule.service.AthosWasteManagement import (
    CUSTOMER_NUMBER_FIELD,
    AthosCustomerNumberAccepted,
    AthosCustomerNumberRequested,
)
from waste_collection_schedule.transformers import ICSTransformer

_SERVLET = "https://webudb.udb.at/WasteManagementUDB/WasteManagementServlet"

# The udb feed labels each bin with a "-behälter" container word and a volume,
# e.g. "Restabfallbehaelter  120 l"; strip both so the base German term resolves
# against the shared vocabulary (Restabfall, Bioabfall, Papier, ...).
_VOLUME_RE = re.compile(r"\s*\d+\s*l\s*$", re.IGNORECASE)


def _clean(label: str) -> str:
    text = _VOLUME_RE.sub("", label).strip()
    for suffix in ("behälter", "behaelter"):
        if text.lower().endswith(suffix):
            return text[: -len(suffix)].strip()
    return text


@final
class Source(BaseSource):
    TITLE = "Burgenländischer Müllverband"
    DESCRIPTION = "Source for BMV, Austria"
    URL = "https://www.bmv.at"
    COUNTRY = "at"
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Allersdorf": {"ort": "ALLERSDORF", "strasse": "HAUSNUMMER", "hausnummer": 9},
        "Bad Sauerbrunn": {
            "ort": "BAD SAUERBRUNN",
            "strasse": "BUCHINGERWEG",
            "hausnummer": 16,
        },
        "Rattersdorf": {
            "ort": "RATTERSDORF",
            "strasse": "SIEBENBRÜNDLGASSE",
            "hausnummer": 30,
        },
    }

    PARAMS = (
        city(field="ort"),
        street(field="strasse"),
        house_number(field="hausnummer"),
        customer_number(field="kundennummer", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": "Select your village, street and house number as listed on "
        "bmv.at. The customer number is only needed if the website asks for it "
        "after you have selected your address.",
        "de": "Ort, Straße und Hausnummer wie auf bmv.at auswählen. Die "
        "Kundennummer ist nur nötig, wenn die Website nach Auswahl der Adresse "
        "danach fragt.",
    }

    retrieve = AthosWasteManagementRetriever(
        url=_SERVLET,
        initial_params={"SubmitAction": "wasteDisposalServices", "InFrameMode": "TRUE"},
        steps=[
            {
                "submit_action": "changedEvent",
                "fields": lambda ort, **_: {
                    "Focus": "Ort",
                    "Ort": ort,
                    "Strasse": "HAUSNUMMER",
                    "Hausnummer": 0,
                },
            },
            {
                "submit_action": "changedEvent",
                "fields": lambda ort, strasse, **_: {
                    "Focus": "Strasse",
                    "Ort": ort,
                    "Strasse": strasse,
                    "Hausnummer": 0,
                },
            },
            {
                "submit_action": "forward",
                "fields": lambda ort, strasse, hausnummer, **_: {
                    "Focus": "Hausnummer",
                    "Ort": ort,
                    "Strasse": strasse,
                    "Hausnummer": hausnummer,
                },
            },
            {
                "submit_action": "forward",
                "when": AthosCustomerNumberRequested("kundennummer"),
                "fields": lambda kundennummer=None, **_: {
                    "Focus": CUSTOMER_NUMBER_FIELD,
                    "FocusPrev": CUSTOMER_NUMBER_FIELD,
                    CUSTOMER_NUMBER_FIELD: str(kundennummer).strip(),
                },
                "validate": AthosCustomerNumberAccepted("kundennummer"),
            },
            {
                "submit_action": "filedownload_ICAL",
                "fields": lambda **_: {
                    "ApplicationName": "com.athos.kd.udb.AbfuhrTerminModel",
                    "Focus": None,
                    "IsLastPage": "true",
                    "Method": "POST",
                    "PageName": "Terminliste",
                },
                "remove": ("Ort", "Strasse", "Hausnummer"),
            },
        ],
    )
    parse = parsers.IcsParser()
    transform = ICSTransformer(clean=_clean)
