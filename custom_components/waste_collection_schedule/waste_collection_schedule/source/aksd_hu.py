from typing import ClassVar, final

from waste_collection_schedule import field_terms
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service.AksdCalendar import (
    ZIP_CODES,
    CalendarParser,
    CalendarRetriever,
)
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import RowTransformer


@final
class Source(BaseSource):
    TITLE = "AKSD Debrecen"
    DESCRIPTION = (
        "Source for waste collection in Debrecen and 19 settlements around it, "
        "Hungary, provided by A.K.S.D. Kft."
    )
    URL = "https://www.aksd.hu"
    COUNTRY = "hu"
    TEST_CASES: ClassVar[dict] = {
        "Kinizsi utca": {"street": "Kinizsi utca"},
        "Ábel utca": {"street": "Ábel utca"},
        "Abigél utca (no accents)": {"street": "abigel utca"},
        "Hosszúpályi": {"municipality": "Hosszúpályi", "street": "Ady Endre utca"},
        "Hajdúbagos": {"municipality": "Hajdúbagos", "street": "Ady Endre utca"},
        "Nyíradony": {"municipality": "nyiradony", "street": "Zrínyi utca"},
    }
    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your settlement (Debrecen if you leave it empty) and your street "
            "as the street search at https://www.aksd.hu/hulladeknaptar writes it, "
            "e.g. `Kinizsi utca`. Upper/lower case and accents are ignored."
        ),
        "de": (
            "Wählen Sie Ihren Ort (Debrecen, wenn das Feld leer bleibt) und Ihre "
            "Straße, wie sie in der Straßensuche auf "
            "https://www.aksd.hu/hulladeknaptar erscheint, z. B. `Kinizsi utca`. "
            "Groß-/Kleinschreibung und Akzente werden ignoriert."
        ),
        "hu": (
            "Add meg a települést (ha üresen hagyod, Debrecen) és az utcát úgy, ahogy "
            "a https://www.aksd.hu/hulladeknaptar oldal utcakeresőjében szerepel, "
            "például „Kinizsi utca”. A kis- és nagybetű, illetve az ékezet nem "
            "számít."
        ),
    }
    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY), ("street", field_terms.STREET)
        ),
    )
    get_choices = SuggestedChoices(municipality=lambda _source: list(ZIP_CODES))
    STEP_HINTS = StepHints()

    retrieve = CalendarRetriever()
    parse = CalendarParser()
    transform = RowTransformer(
        type_value_map={
            "General waste": wt.GENERAL_WASTE,
            "Recycling": wt.RECYCLABLES,
            "Garden waste (bin)": wt.GARDEN_WASTE,
            "Garden waste (bag)": wt.GARDEN_WASTE,
            "Food waste": wt.FOOD_WASTE,
        },
    )
