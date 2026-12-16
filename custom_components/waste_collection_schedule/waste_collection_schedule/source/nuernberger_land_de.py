"""Abfallwirtschaft Nürnberger Land (nuernberger-land.de).

From 2027 onwards the district moved its collection calendar from the legacy
Bisping & Bisping portal (``abfuhrkalender.nuernberger-land.de``) to the Athos
``WasteManagementServlet`` wizard at ``abfall.nuernberger-land.de``.

Flow (walked live): GET the servlet, POST ``CITYCHANGED`` with ``Ort``,
``STREETCHANGED`` with ``Strasse``, ``forward`` with ``Hausnummer`` and all five
``ContainerGewaehlt_1..5`` checkboxes, then ``filedownload_ICAL`` with
``ApplicationName=com.athos.kd.nuernbergerland.abfuhrtermine.AbfuhrTerminModel``.
Plain spaces in ``Ort`` (e.g. ``Altdorf b. Nürnberg``) are accepted even though
the ``<select>`` options use non-breaking spaces. House-number additions are
part of ``Hausnummer`` separated by a space (e.g. ``5 a``).

An unknown city, street, or house number is not rejected by HTTP status: the
final POST answers 200 with the HTML form instead of an ICS, which
``AthosCalendarRequired`` turns into an argument error.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, house_number, street
from waste_collection_schedule.retrievers import AthosWasteManagementRetriever
from waste_collection_schedule.service.AthosWasteManagement import (
    AthosCalendarRequired,
)
from waste_collection_schedule.transformers import ICSTransformer

_SERVLET = (
    "https://abfall.nuernberger-land.de/"
    "WasteManagementNuernbergerLand/WasteManagementServlet"
)


@final
class Source(BaseSource):
    TITLE = "Abfallwirtschaft Nürnberger Land"
    DESCRIPTION = "Source for Nürnberger Land"
    URL = "https://nuernberger-land.de"
    COUNTRY = "de"

    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.HAZARDOUS,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Schwarzenbruck, Mühlbergstr. 1": {
            "city": "Schwarzenbruck",
            "street": "Mühlbergstr.",
            "house_number": 1,
        },
        "Schwarzenbruck, Mühlbergstr. 5 a": {
            "city": "Schwarzenbruck",
            "street": "Mühlbergstr.",
            "house_number": "5 a",
        },
        "Burgthann, Brunhildstr. 1": {
            "city": "Burgthann",
            "street": "Brunhildstr.",
            "house_number": "1",
        },
        "Kirchensittenbach, Erlenweg 1": {
            "city": "Kirchensittenbach",
            "street": "Erlenweg",
            "house_number": 1,
        },
        "Altdorf b. Nürnberg, Nürnberger Str. 1": {
            "city": "Altdorf b. Nürnberg",
            "street": "Nürnberger Str.",
            "house_number": "1",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown street": {
            "city": "Schwarzenbruck",
            "street": "Nichtvorhanden",
            "house_number": "1",
        },
    }

    HOWTO: ClassVar[dict[str, str]] = {
        "de": (
            "Ort, Straße und Hausnummer genau wie im Abfuhrkalender unter "
            "https://abfall.nuernberger-land.de/WasteManagementNuernbergerLand/WasteManagementServlet?SubmitAction=wasteDisposalServices&InFrameMode=TRUE "
            "angeben. Straßennamen können abgekürzt sein (z. B. 'Mühlbergstr.'); "
            "Hausnummernzusätze werden mit Leerzeichen direkt in der Hausnummer "
            "angegeben (z. B. '5 a'). "
            "Umstieg von 2.x: Die frühere Kalender-ID (`id`) gibt es im neuen "
            "Portal nicht mehr und lässt sich nicht automatisch umrechnen. Eine "
            "Konfiguration mit `id` muss mit Ort, Straße und Hausnummer neu "
            "eingerichtet werden."
        ),
        "en": (
            "Enter city, street, and house number exactly as listed in the "
            "calendar at "
            "https://abfall.nuernberger-land.de/WasteManagementNuernbergerLand/WasteManagementServlet?SubmitAction=wasteDisposalServices&InFrameMode=TRUE. "
            "Street names may be abbreviated (e.g. 'Mühlbergstr.'); house number "
            "additions are entered directly in the house number with a space "
            "(e.g. '5 a'). "
            "Upgrading from 2.x: the former calendar id (`id`) no longer exists "
            "in the new portal and cannot be converted automatically. A "
            "configuration using `id` has to be set up again with city, street "
            "and house number."
        ),
    }

    PARAMS = (
        city(),
        street(),
        house_number(),
    )

    retrieve = AthosWasteManagementRetriever(
        url=_SERVLET,
        initial_params={"SubmitAction": "wasteDisposalServices", "InFrameMode": "TRUE"},
        iterate_field="Zeitraum",
        steps=[
            {
                "submit_action": "CITYCHANGED",
                "fields": lambda city, **_: {"Ort": city},
            },
            {
                "submit_action": "STREETCHANGED",
                "fields": lambda street, **_: {"Strasse": street},
            },
            {
                "submit_action": "forward",
                "fields": lambda house_number, **_: {
                    "Hausnummer": str(house_number),
                    **{f"ContainerGewaehlt_{i}": "on" for i in range(1, 6)},
                },
            },
            {
                "submit_action": "filedownload_ICAL",
                "fields": lambda **_: {
                    "ApplicationName": "com.athos.kd.nuernbergerland.abfuhrtermine.AbfuhrTerminModel",
                },
                "validate": AthosCalendarRequired("city", "street", "house_number"),
            },
        ],
    )
    parse = parsers.EachResponse(parsers.IcsParser())
    transform = ICSTransformer(
        type_value_map={
            "Restmülltonne 2-Rad": wt.GENERAL_WASTE,
            "Biotonne": wt.ORGANIC,
            "Papiertonne 2-Rad": wt.PAPER,
            "Gelber Sack": wt.RECYCLABLES,
            "Giftmobil": wt.HAZARDOUS,
        },
    )
