"""GFA Lüneburg (gfa-lueneburg.de).

Demonstrates: the Athos "WasteManagementServlet" wizard's plain German
``CITYCHANGED``/``STREETCHANGED``/``forward`` progression (see the
``bmv_at`` docstring). The year is a ``Zeitraum`` radio on the first page;
``iterate_field`` runs the wizard once per offered year. ``Zeitraum`` is dropped
before the final download.

The servlet does not reject an unknown village, street or house number but
answers with the calendar of the first one in its list, so each value is checked
against the ``<select>`` options of the page which lists them.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, house_number, street
from waste_collection_schedule.retrievers import AthosWasteManagementRetriever
from waste_collection_schedule.service.AthosWasteManagement import AthosOptionRequired
from waste_collection_schedule.transformers import ICSTransformer

_SERVLET = "https://portal.gfa-lueneburg.de:8443/WasteManagementLueneburg/WasteManagementServlet"


@final
class Source(BaseSource):
    TITLE = "GFA Lüneburg"
    DESCRIPTION = "Source for GFA Lüneburg."
    URL = "https://www.gfa-lueneburg.de/"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    HOWTO: ClassVar[dict] = {
        "en": (
            "Make sure the address exactly matches the one auto-completed by "
            "the website form: "
            "https://www.gfa-lueneburg.de/service/abfuhrkalender.html"
        ),
        "de": (
            "Stellen Sie sicher, dass die Adresse genau der entspricht, die "
            "vom Website-Formular automatisch vervollständigt wird: "
            "https://www.gfa-lueneburg.de/service/abfuhrkalender.html"
        ),
    }

    TEST_CASES: ClassVar[dict] = {
        "Dahlem Hauptstr. 7": {
            "city": "Dahlem",
            "street": "Hauptstr.",
            "house_number": 7,
        },
        "Wendisch Evern Kükenbrook 5 A": {
            "city": "Wendisch Evern",
            "street": "Kükenbrook",
            "house_number": "5 A",
        },
        "Lüneburg Am Ochsenmarkt 1": {
            "city": "Lüneburg",
            "street": "Am Ochsenmarkt",
            "house_number": 1,
        },
    }

    PARAMS = (
        city(),
        street(),
        house_number(),
    )

    retrieve = AthosWasteManagementRetriever(
        url=_SERVLET,
        iterate_field="Zeitraum",
        initial_validate=AthosOptionRequired("Ort", "city"),
        initial_params={
            "SubmitAction": "wasteDisposalServices",
            "InFrameMode": "FALSE",
        },
        steps=[
            {
                "submit_action": "CITYCHANGED",
                "fields": lambda city, street, house_number, **_: {
                    "Ort": city,
                    "Strasse": street,
                    "Hausnummer": str(house_number),
                    "Method": "POST",
                    "Focus": "Ort",
                },
                "validate": AthosOptionRequired("Strasse", "street"),
            },
            {
                "submit_action": "STREETCHANGED",
                "fields": lambda city, street, house_number, **_: {
                    "Ort": city,
                    "Strasse": street,
                    "Hausnummer": str(house_number),
                    "Method": "POST",
                    "Focus": "Strasse",
                },
                "validate": AthosOptionRequired("Hausnummer", "house_number"),
            },
            {"submit_action": "forward"},
            {
                "submit_action": "filedownload_ICAL",
                "fields": lambda **_: {
                    "ApplicationName": "com.athos.kd.lueneburg.AbfuhrTerminModel",
                    "IsLastPage": "true",
                    "Method": "POST",
                    "PageName": "Terminliste",
                },
                "remove": ("Zeitraum", "Ort", "Strasse", "Hausnummer"),
            },
        ],
    )
    parse = parsers.EachResponse(parsers.IcsParser())
    transform = ICSTransformer(
        type_value_map={
            "Restabfallbehaelter": wt.GENERAL_WASTE,
            "Restmuell": wt.GENERAL_WASTE,
            "Restmuell Grossbeh.": wt.GENERAL_WASTE,
            "Papiertonne": wt.PAPER,
            "Papier Grossbeh.": wt.PAPER,
            "Gelber Sack": wt.RECYCLABLES,
            "Gruenabfall": wt.GARDEN_WASTE,
            "Biotonne": wt.ORGANIC,
            "Sperrmuell Altmetall": wt.BULKY_WASTE,
            "Schadstoffe": wt.HAZARDOUS,
        }
    )
