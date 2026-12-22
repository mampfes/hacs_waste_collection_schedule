from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.service.MemotriPau import (
    COMPOSTABLES_LABEL,
    GENERAL_WASTE_LABEL,
    RECYCLABLES_LABEL,
    CalendarParser,
    CalendarRetriever,
    CollectionDates,
)
from waste_collection_schedule.transformers import ICSTransformer


@final
class Source(BaseSource):
    TITLE = "Mémotri - Agglomération Pau Béarn Pyrénées"
    DESCRIPTION = "Source script for memotri.agglo-pau.fr"
    URL = "https://memotri.agglo-pau.fr/"
    COUNTRY = "fr"
    TEST_CASES: ClassVar[dict] = {
        "Pau - Avenue Larribau": {"address": "39 avenue larribau 64000 Pau"},
        "Idron - Rue de l'Industrie": {"address": "2 rue de l'Industrie 64320 Idron"},
        "Billère - Mairie": {"address": "39 route de Bayonne 64140 Billère"},
    }
    HOWTO: ClassVar[dict[str, str]] = {
        "en": "Enter your full address as you would on the memotri.agglo-pau.fr website, including street number, street name, postal code, and city.",
        "fr": "Saisissez votre adresse complète comme sur le site memotri.agglo-pau.fr, avec numéro de rue, nom de rue, code postal et ville.",
    }
    PARAMS = (street_address(),)

    retrieve = CalendarRetriever()
    parse = CalendarParser()
    preprocess = CollectionDates()
    transform = ICSTransformer(
        type_value_map={
            GENERAL_WASTE_LABEL: wt.GENERAL_WASTE,
            RECYCLABLES_LABEL: wt.RECYCLABLES,
            COMPOSTABLES_LABEL: wt.ORGANIC,
        },
    )
