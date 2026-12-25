from typing import Any, ClassVar, final

from waste_collection_schedule import date_parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.service.ArcGis import (
    ArcGisFeatureParser,
    ArcGisTwoStepFeatureRetriever,
)
from waste_collection_schedule.transformers import JsonTransformer

# The city publishes one polygon layer of collection sectors and one table of
# dated collections keyed by the sector name. A point query finds the sector the
# address is in, and an attribute query reads that sector's dates. Holiday moves
# are already applied to the dates in the table.

SERVER = "https://cartes.shawinigan.ca/server/rest/services"
SECTORS_URL = f"{SERVER}/GMR_Secteurs_de_collecte/FeatureServer/0"
# The service name carries the calendar year.
CALENDAR_URL = f"{SERVER}/Hosted/2027calendrier_collectes_normalise/FeatureServer/0"


def _calendar_where(sector: str, **_: Any) -> str:
    escaped = sector.replace("'", "''")
    return f"anciennomsecteur='{escaped}'"


@final
class Source(BaseSource):
    TITLE = "Shawinigan"
    DESCRIPTION = "Source for Shawinigan, Canada waste collection schedule."
    URL = "https://cartes.shawinigan.ca/portal/apps/experiencebuilder/experience/?id=6db74a72365d4251b4cfa98eb8163cce"
    COUNTRY = "ca"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Shawinigan": {"address": "1760 Avenue de la Paix, Shawinigan, QC G9N 6H7"},
        "Hotel de Ville": {
            "address": "550 Avenue de l'Hôtel-de-Ville, Shawinigan, QC G9N 1M6"
        },
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.BULKY_WASTE,
    ]

    PARAMS = (street_address(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street address including city and postal code "
            "(e.g. '1760 Avenue de la Paix, Shawinigan, QC G9N 6H7')."
        ),
    }

    retrieve = ArcGisTwoStepFeatureRetriever(
        CALENDAR_URL,
        lookup_url=SECTORS_URL,
        schedule_where=_calendar_where,
        id_field="secteur",
        lookup_fields="secteur",
        out_fields="typecollecte,datecollecte",
    )
    parse = ArcGisFeatureParser()
    transform = JsonTransformer(
        date_key="datecollecte",
        type_key="typecollecte",
        type_value_map={
            "Déchets": wt.GENERAL_WASTE,
            "Recyclage": wt.RECYCLABLES,
            "Organique": wt.ORGANIC,
            "Encombrants": wt.BULKY_WASTE,
        },
        parse_date=date_parsers.for_format("%Y-%m-%d"),
    )
