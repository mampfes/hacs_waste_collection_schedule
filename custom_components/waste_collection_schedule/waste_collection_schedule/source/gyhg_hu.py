from typing import Any, ClassVar, final

from waste_collection_schedule import (
    date_parsers,
    field_terms,
    parsers,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import RowTransformer

_API = "https://gyhg.bluespot.hu/api"

_TYPE_MAP = {
    "leftover": wt.GENERAL_WASTE,
    # At a business address, in place of the others.
    "mixed": wt.GENERAL_WASTE,
    "recycle": wt.RECYCLABLES,
    "bio": wt.ORGANIC,
}


def _names(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    return response.json()["data"]


@final
class Source(BaseSource):
    TITLE = "Győri Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = "Source script using GYHG API at https://gyhg.bluespot.hu/api"
    URL = "https://www.gyhg.hu"
    COUNTRY = "hu"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Test_1": {"city": "Écs", "street": "Ady Endre utca", "house_number": "1/A"},
        "Test_2": {
            "city": "Mosonszentmiklós-Mosonújhely",
            "street": "Radnóti Miklós utca",
            "house_number": 25,
        },
        "Test_3": {
            "city": "Veszprémvarsány",
            "street": "Zrínyi utca",
            "house_number": 34,
        },
        "Győr, business address": {
            "city": "Győr",
            "street": "Aba Sámuel út",
            "house_number": 1,
        },
    }

    PARAMS = (
        cascading_select(
            ("city", field_terms.CITY),
            ("street", field_terms.STREET),
            ("house_number", field_terms.HOUSE_NUMBER),
        ),
    )
    # The schedule's own answer does not say which value was wrong.
    get_choices = SuggestedChoices(
        city=retrievers.Lookup(f"{_API}/cities", pick=_names),
        street=retrievers.Lookup(
            f"{_API}/streets",
            method="POST",
            json=lambda city, **_: {"city_name": city},
            pick=_names,
        ),
        house_number=retrievers.Lookup(
            f"{_API}/house_numbers",
            method="POST",
            json=lambda city, street, **_: {"city_name": city, "street": street},
            pick=_names,
        ),
    )
    STEP_HINTS = StepHints()

    HOWTO: ClassVar[dict] = {
        "en": "Select the desired address on the https://www.gyhg.hu/hulladeknaptar#/ website. The town, street name, and house number must be entered in this integration in the exact same format as they appear there.",
        "hu": (
            "Keresd meg a címedet a https://www.gyhg.hu/hulladeknaptar#/ oldalon. A "
            "várost, az utcát és a házszámot pontosan úgy írd be, ahogy ott szerepel."
        ),
    }

    retrieve = retrievers.HttpGetRetriever(
        url=f"{_API}/get_schedule",
        params=lambda city, street, house_number, **_: {
            "city_name": city,
            "street": street,
            "house_number": str(house_number),
        },
    )
    parse = parsers.KeyedDateListsParser("data", fields=_TYPE_MAP)
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map=_TYPE_MAP,
    )
