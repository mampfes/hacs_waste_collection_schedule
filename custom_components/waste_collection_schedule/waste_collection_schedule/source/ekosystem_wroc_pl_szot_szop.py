"""SZOT / SZOP mobile collection stops, Ekosystem Wrocław, Poland.

The vehicles stop for a limited time window, so each collection carries its
start and end time. See service/EkosystemWroc.py for the PDF schedules.
"""

from typing import ClassVar, final

from waste_collection_schedule import config_params, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.service import EkosystemWroc
from waste_collection_schedule.transformers import JsonTransformer


@final
class Source(BaseSource):
    TITLE = "Wrocław SZOT / SZOP (Ekosystem)"
    DESCRIPTION = (
        "Source for the mobile textile (SZOT) and problem waste (SZOP) collection "
        "vehicles of Ekosystem Wrocław, Poland"
    )
    URL = "https://ekosystem.wroc.pl"
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@piogas"]

    TEST_CASES: ClassVar[dict] = {
        "Kozanów, Sielska": {"osiedle": "Kozanów", "street": "Sielska"},
    }

    HOWTO: ClassVar[dict[str, str]] = {
        "en": "Open https://ekosystem.wroc.pl/szot/ or https://ekosystem.wroc.pl/segregacja-odpadow/szop1/ and look up your district (osiedle) and the street of the stop in the schedule PDFs. A characteristic part of the name is enough, e.g. 'Kozanów' and 'Sielska'. Leave the street empty to get all stops in the district.",
        "pl": "Otwórz https://ekosystem.wroc.pl/szot/ lub https://ekosystem.wroc.pl/segregacja-odpadow/szop1/ i znajdź w harmonogramach PDF swoje osiedle oraz ulicę przystanku. Wystarczy charakterystyczna część nazwy, np. 'Kozanów' i 'Sielska'. Bez ulicy zwracane są wszystkie przystanki na osiedlu.",
    }

    PARAMS = (
        config_params.district("osiedle"),
        config_params.street("street", optional=True),
    )

    WASTE_TYPES: ClassVar[list] = [wt.TEXTILES, wt.HAZARDOUS]
    RAISE_ON_EMPTY = True

    retrieve = EkosystemWroc.RETRIEVER
    parse = parsers.EachResponse(
        parsers.PdfTextParser(min_chars=200),
        then=EkosystemWroc.ScheduleRows(),
        skip_failures=True,
    )
    preprocess = EkosystemWroc.StopFilter(district="osiedle", street="street")
    transform = JsonTransformer(
        date_key="date",
        type_key="vehicle",
        type_value_map={"SZOT": wt.TEXTILES, "SZOP": wt.HAZARDOUS},
        location_key="stop",
        description_key=EkosystemWroc.description,
        times_key=lambda r: (r["start_time"], r["end_time"]),
    )
