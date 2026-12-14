"""Bonn (bonnorange.de).

Athos "WasteManagementServlet" wizard, the plain German shape (compare
``stadt_bamberg_de``): one field-setting step (``Ort`` is the first letter of
the street; the servlet lists "Ö" and "Ü" as letters of their own), one
``forward`` step to the result list, and the iCal download with the
Bonn-specific ``ApplicationName``. The servlet is embedded as an iframe on
https://www.bonnorange.de/service/privatpersonen/abfuhrtermine/termine.

The calendar lists two yellow series for every address: "alle gelben
Behälter, gelbe Säcke" (ICS "Gelbe Behaelter", monthly) and "nur gelbe
Großbehälter" (ICS "Gelbe Grossbehaelter"), extra pickups that fall midway
between them. A large yellow container (1,100 l) is emptied on both, every
other week. A regular bin or sack only on the first. Most households have no
such container, so the extra series is dropped unless
``large_yellow_container`` is set, and then counts as RECYCLABLES. This is the
same opt-in shape as ``awb_es_de``'s ``restmuell_cadence``.

Residual-waste dates apply to bins up to 240 l. bonnorange's web calendar does
not publish the separate round for 660/1,100 l residual-waste containers. Its
own PDF export says "Die Abfuhrtermine für Restmüllcontainer sind hier nicht
dargestellt". Those dates are only in bonnorange's app, which
``app_abfallplus_de`` reads.

The year is a ``Zeitraum`` radio (``Jahresübersicht <year>``), not a hidden
input, so it is never carried forward on its own and the server's
preselection wins -- next year from December on. ``iterate_field`` runs the
wizard once per offered year instead, covering the rest of the current year
and the next one (same as ``zke_sb_de`` / ``stadt_bamberg_de``).
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, preprocessors
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    boolean,
    house_number,
    street,
    text_field,
)
from waste_collection_schedule.retrievers import AthosWasteManagementRetriever
from waste_collection_schedule.service.AthosWasteManagement import (
    AthosCalendarRequired,
)
from waste_collection_schedule.transformers import ICSTransformer

_SERVLET = "https://www5.bonn.de/WasteManagementBonnOrange/WasteManagementServlet"


_LARGE_YELLOW = "Gelbe Grossbehaelter"


def _ort(street: str) -> str:
    """The servlet's ``Ort`` select holds the street's initial, umlauts included."""
    return street.strip()[0].upper()


def _keep(record, source) -> bool:
    """Drop the large-container-only yellow pickups unless the user has one."""
    if record[1].strip() != _LARGE_YELLOW:
        return True
    params = source.params if source is not None else {}
    # A YAML value may arrive as the string "False", which is truthy.
    return str(params.get("large_yellow_container")).strip().lower() == "true"


@final
class Source(BaseSource):
    TITLE = "Bonn (bonnorange)"
    DESCRIPTION = "Source for bonnorange AöR, Bonn."
    URL = "https://www.bonnorange.de"
    COUNTRY = "de"

    RAISE_ON_EMPTY = True
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@hesral"]

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.BULKY_WASTE,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Berliner Platz 2": {"street": "Berliner Platz", "house_number": 2},
        "Lievelingsweg 110": {"street": "Lievelingsweg", "house_number": 110},
        "Berliner Platz 2, large yellow container": {
            "street": "Berliner Platz",
            "house_number": 2,
            "large_yellow_container": True,
        },
        "Umlaut street initial, Ölbergstr. 1": {
            "street": "Ölbergstr.",
            "house_number": 1,
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown street": {"street": "Nichtvorhanden", "house_number": 1},
    }

    PARAMS = (
        street(),
        house_number(),
        text_field("address_suffix", "Address suffix", default=""),
        boolean(
            "large_yellow_container",
            "Large yellow container (1,100 l)",
            default=False,
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": "Enter your street and house number exactly as listed in the "
        "bonnorange collection calendar: "
        "https://www.bonnorange.de/service/privatpersonen/abfuhrtermine/termine. "
        "Enable `large_yellow_container` if your building has a large yellow "
        "container (1,100 l), which is emptied every other week instead of "
        "monthly. Residual-waste dates apply to bins up to 240 l. For "
        "660/1,100 l residual-waste containers, whose dates the web calendar "
        "does not publish, use `app_abfallplus_de` (Bonn) instead.",
        "de": "Straße und Hausnummer genau so eingeben, wie sie im Abfuhrkalender "
        "von bonnorange erscheinen: "
        "https://www.bonnorange.de/service/privatpersonen/abfuhrtermine/termine. "
        "`large_yellow_container` aktivieren, wenn zum Haus ein gelber "
        "Großbehälter (1.100 l) gehört; er wird alle zwei Wochen statt monatlich "
        "geleert. Die Restmülltermine gelten für Tonnen bis 240 l. Für "
        "Restmüllcontainer (660/1.100 l), deren Termine der Webkalender nicht "
        "veröffentlicht, stattdessen `app_abfallplus_de` (Bonn) verwenden.",
    }

    retrieve = AthosWasteManagementRetriever(
        url=_SERVLET,
        initial_params={"SubmitAction": "wasteDisposalServices", "InFrameMode": "TRUE"},
        iterate_field="Zeitraum",
        steps=[
            {
                "submit_action": "CITYCHANGED",
                "fields": lambda street, house_number, address_suffix="", **_: {
                    "Ort": _ort(street),
                    "Strasse": street.strip(),
                    "Hausnummer": str(house_number),
                    "Hausnummerzusatz": address_suffix,
                },
            },
            {"submit_action": "forward"},
            {
                "submit_action": "filedownload_ICAL",
                "fields": lambda **_: {
                    "ApplicationName": "com.athos.kd.bonn.abfuhrtermine.AbfuhrTerminModel",
                },
                "validate": AthosCalendarRequired(
                    "street", "house_number", "address_suffix"
                ),
            },
        ],
    )
    parse = parsers.EachResponse(parsers.IcsParser())
    preprocess = preprocessors.RowFilter(_keep)
    transform = ICSTransformer(
        type_value_map={
            "Restabfallbehaelter": wt.GENERAL_WASTE,
            "Bioabfallbehaelter": wt.ORGANIC,
            "Papierbehaelter": wt.PAPER,
            "Gelbe Behaelter": wt.RECYCLABLES,
            _LARGE_YELLOW: wt.RECYCLABLES,
            "Sperrmuell": wt.BULKY_WASTE,
            "Weihnachtsbaeume": wt.GARDEN_WASTE,
        }
    )
