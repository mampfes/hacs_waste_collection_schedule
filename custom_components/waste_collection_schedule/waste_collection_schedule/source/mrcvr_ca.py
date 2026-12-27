"""MRC de La Vallée-du-Richelieu citizen portal collection calendars."""

from typing import ClassVar, final

from waste_collection_schedule import config_params, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://www.mrcvr.ca"
_ICS_URL = "https://citoyen.mrcvr.ca/avis/collectes/v2/calendrier.ics"
# Collection IDs returned by the citizen portal for these municipalities.
_ICS_COLLECTS = {
    "Beloeil": "2,37",
    "Carignan": "3,36",
    "McMasterville": "1,35",
    "Mont-Saint-Hilaire": "4,34",
    "Otterburn Park": "5,33",
    "Saint-Antoine-sur-Richelieu": "6,32",
    "Saint-Basile-le-Grand": "7,31",
    "Saint-Charles-sur-Richelieu": "8,30",
    "Saint-Denis-sur-Richelieu": "9,29",
    "Saint-Jean-Baptiste": "10,28",
    "Saint-Marc-sur-Richelieu": "11,27",
    "Saint-Mathieu-de-Beloeil": "12,26",
}


def _calendar_params(municipalite: str) -> dict[str, str]:
    collects = lookups.resolve(
        _ICS_COLLECTS,
        municipalite,
        argument="municipalite",
        normalize=lookups.normalize_loose,
    )
    return {"collects": collects}


class _IcsParser(parsers.IcsParser):
    def __call__(self, response, source=None):
        response.raise_for_status()
        return super().__call__(response, source)


@final
class Source(BaseSource):
    TITLE = "MRC de La Vallée-du-Richelieu"
    DESCRIPTION = (
        "Source for the MRC de La Vallée-du-Richelieu (Québec) collection calendars."
    )
    URL = _URL
    COUNTRY = "ca"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.BULKY_WASTE,
        wt.FOOD_WASTE,
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Otterburn Park": {"municipalite": "Otterburn Park"},
        "Saint-Basile-le-Grand": {"municipalite": "Saint-Basile-le-Grand"},
    }

    PARAMS = (config_params.municipality("municipalite"),)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter your municipality as listed on "
            "https://citoyen.mrcvr.ca/calendrier-de-collectes, "
            "for example `Otterburn Park`."
        ),
        "fr": (
            "Indiquez votre municipalité telle qu'elle figure sur "
            "https://citoyen.mrcvr.ca/calendrier-de-collectes, "
            "par exemple `Otterburn Park`."  # codespell:ignore exemple
        ),
    }

    retrieve = retrievers.HttpGetRetriever(
        _ICS_URL, params=_calendar_params, timeout=60
    )
    parse = _IcsParser(min_events=1)
    transform = ICSTransformer(
        type_value_map={
            "Résidus alimentaires": wt.FOOD_WASTE,
            "Récupération": wt.RECYCLABLES,
            "Ordures": wt.GENERAL_WASTE,
            "Résidus verts": wt.GARDEN_WASTE,
            "Encombrants": wt.BULKY_WASTE,
            "Arbre de Noël": wt.GARDEN_WASTE,
        }
    )
