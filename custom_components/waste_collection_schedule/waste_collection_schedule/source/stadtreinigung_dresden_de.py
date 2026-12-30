"""Stadtreinigung Dresden iCalendar feed from the municipal AbfallApp."""

from typing import ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import location_id
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.service.ICS import IcsFeedsParser
from waste_collection_schedule.transformers import ICSTransformer

# Housekeeping VEVENT the feed emits once the published window nears its end;
# it carries no waste type and must be dropped rather than surfaced.
_END_OF_CALENDAR_NOTICE = r"^Abfallkalender endet bald$"


@final
class Source(BaseSource):
    TITLE = "Stadtreinigung Dresden"
    DESCRIPTION = "Source for Stadtreinigung Dresden waste collection."
    URL = "https://www.dresden.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Neumarkt 6": {"standort": 80542},
    }

    PARAMS = (location_id("standort"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Open https://www.dresden.de/apps_ext/AbfallApp/wastebins and search "
            "for your address. Copy the iCal subscription link and use the number "
            "after '/stand/' as the location ID (e.g. 80542 for Neumarkt 6)."
        ),
        "de": (
            "Öffne https://www.dresden.de/apps_ext/AbfallApp/wastebins und suche "
            "deine Adresse. Kopiere den Link zum iCal-Abonnement und verwende die "
            "Zahl hinter '/stand/' als Standort-ID (z. B. 80542 für Neumarkt 6)."
        ),
    }

    retrieve = HttpGetRetriever(
        url=lambda standort, **_: (
            f"https://www.dresden.de/apps_ext/AbfallApp/rest/collection-calendar/v1/stand/{standort}"
        )
    )

    parse = IcsFeedsParser(
        parsers.IcsParser(regex=r"^Leerung (.*)", split_at=r", "),
        exclude=_END_OF_CALENDAR_NOTICE,
        argument="standort",
        require_calendar=True,
    )

    transform = ICSTransformer(
        type_value_map={
            "bio-tonne": wt.ORGANIC,
            "blaue tonne": wt.PAPER,
            "gelbe tonne": wt.RECYCLABLES,
            "restabfall": wt.GENERAL_WASTE,
        }
    )
