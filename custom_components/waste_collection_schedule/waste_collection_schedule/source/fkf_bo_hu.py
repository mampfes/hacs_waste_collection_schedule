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
from waste_collection_schedule.config_params import boolean, cascading_select
from waste_collection_schedule.service.OctoberCms import handler
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import RowTransformer

# The page lives on the bare host: "www." redirects to it, and a redirected POST
# turns into a GET that answers the whole page instead of the handler's JSON.
_URL = "https://mohubudapest.hu/hulladeknaptar-budaors"
_PARTIAL = "ajax/budaorsResults"


def _streets(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    options = parsers.HtmlParser('select[name="publicPlace"] option')(response)
    # The first option is "please choose".
    return [str(option["value"]) for option in options[1:]]


@final
class Source(BaseSource):
    TITLE = "FKF Budaörs"
    DESCRIPTION = "Source script for www.fkf.hu"
    URL = "https://www.fkf.hu"
    COUNTRY = "hu"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Test_1": {"street": "Templom tér"},
        "Test_2": {"street": "Völgy utca"},
        "Test_3": {"street": "Zombori utca"},
    }

    PARAMS = (
        cascading_select(("street", field_terms.STREET)),
        # Kept so configurations that set it keep loading; certificates are
        # always verified now.
        boolean("ssl_verify", default=True, term=field_terms.VERIFY_SSL),
    )

    get_choices = SuggestedChoices(street=retrievers.Lookup(_URL, pick=_streets))
    STEP_HINTS = StepHints()

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the street as the calendar's street list at "
            "https://www.mohubudapest.hu/hulladeknaptar-budaors writes it. "
            "`ssl_verify` is no longer used."
        ),
        "hu": (
            "Az utcát úgy írd be, ahogy a "
            "https://www.mohubudapest.hu/hulladeknaptar-budaors oldalon lévő naptár "
            "utcalistájában szerepel. Az `ssl_verify` beállítást a forrás már nem "
            "használja."
        ),
    }

    retrieve = handler(
        _URL, "onSearch", _PARTIAL, lambda street, **_: {"publicPlace": street}
    )
    # A row per day: weekday, date, and a div per service collected that day.
    parse = parsers.HtmlLabelledDates(
        "tr",
        label="td div",
        date="td:nth-of-type(2)",
        date_pattern=r"(\d{4}\.\d{2}\.\d{2})",
        all_labels=True,
        from_json_key=_PARTIAL,
    )
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y.%m.%d"),
        type_value_map={
            "Kommunális": wt.GENERAL_WASTE,
            "Szelektív": wt.RECYCLABLES,
            "Zöld": wt.GARDEN_WASTE,
        },
    )
