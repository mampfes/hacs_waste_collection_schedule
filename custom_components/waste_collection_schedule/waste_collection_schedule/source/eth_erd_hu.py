from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, street
from waste_collection_schedule.service.EthErdCalendar import (
    CalendarParser,
    CalendarRetriever,
)
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import JsonTransformer


@final
class Source(BaseSource):
    TITLE = "ÉTH Érd és Térsége Nonprofit Kft."
    DESCRIPTION = "Source script for www.eth-erd.hu"
    URL = "https://www.eth-erd.hu"
    COUNTRY = "hu"
    TEST_CASES: ClassVar[dict] = {
        "Test_Erd_Hordo": {"city": "Érd", "street": "Hordó utca"},
        "Test_Diosd_Diofasor": {"city": "Diósd", "street": "Diófasor utca"},
        "Test_Soskut_Ady": {"city": "Sóskút", "street": "Ady Endre utca"},
        "Test_Tarnok_Amur": {"city": "Tárnok", "street": "Amur utca"},
        "Test_Rackeresztur_Ady": {"city": "Ráckeresztúr", "street": "Ady Endre utca"},
    }
    PARAMS = (
        city(),
        street(),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your town (Érd, Diósd, Ráckeresztúr, Sóskút or Tárnok) and your "
            "street exactly as the provider writes it, with accents and capital "
            "letters (e.g. 'Hordó utca'). Where the provider splits a street by house "
            "number, enter the full name with the numbers (e.g. 'Áfonya utca (1-15, "
            "2-24)'). If the street is not found, the error message lists the valid "
            "names. The calendars are at https://eth-erd.hu/hulladeknaptar/."
            + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Írd be a várost vagy települést (Érd, Diósd, Ráckeresztúr, Sóskút vagy "
            "Tárnok), az utcát pedig pontosan úgy, ahogy a szolgáltató írja, "
            "ékezetekkel és nagybetűkkel, például „Hordó utca”. Ahol a szolgáltató "
            "házszám szerint megosztja az utcát, a teljes nevet írd be a számokkal "
            "együtt, például „Áfonya utca (1-15, 2-24)”. Ha az utca nem található, a "
            "hibaüzenet felsorolja a jó neveket. A naptárak itt vannak: "
            "https://eth-erd.hu/hulladeknaptar/." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = CalendarRetriever()
    parse = CalendarParser()
    transform = JsonTransformer(
        date_key="date",
        type_key="type",
        type_value_map={
            "Communal": wt.GENERAL_WASTE,
            "Selective": wt.RECYCLABLES,
            "Green": wt.GARDEN_WASTE,
            "Glass": wt.GLASS,
        },
    )
