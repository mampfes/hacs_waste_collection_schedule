"""Collect Viridis Kft. (Bicske, Hungary).

Collect Viridis collects waste around Bicske, Budakeszi, Pilisvörösvár and, from
2027, Dorog (Fejér, Pest and Komárom-Esztergom county). Every page of its site carries a "Hulladéknaptárak" menu
linking one calendar PDF per settlement, the link text being the settlement
name. The file names (``/storage/pdf/<hash>.pdf``) need not carry a year: the
site links a single calendar per settlement, and its year is read
from the PDF heading ("2026. évi hulladéknaptár - BICSKE"). When next year's
calendar replaces the link, the rest of the current year is kept from the
previous fetch (``KEEP_CURRENT_YEAR``).

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Fifteen of the listed settlements (Baracska, Biatorbágy, Budakeszi, Etyek,
Gyúró, Kajászó, Martonvásár, Nagykovácsi, Páty, Pilisszántó, Pilisvörösvár,
Remeteszőlős, Solymár, Tordas, Üröm) are assigned to DEPÓNIA Nonprofit Kft. in
MOHU's list and name DEPÓNIA in their calendar, so they overlap with the
``deponia_hu`` source; this source serves whatever the Collect Viridis site
lists.

Bicske, Budakeszi, Dorog and Solymár print several mixed-waste weekdays (the day
depends on the street). In Solymár, Tuesday is everyone's and Friday the housing
estate's alone: the 2026 calendar said so ("KEDD, PÉNTEK LAKÓTELEP"), the 2027
one only prints "KEDD, PÉNTEK". ``district`` picks one; without it, Tuesday. In Budakeszi, entering the ``street`` (as printed in
the calendar's street list) adds the mixed-waste and selective dates; without
it only green waste is returned. A street that is split between the town's two
districts is entered with its part, as listed. Bicske and Dorog return no mixed-waste dates.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

from typing import ClassVar, final

from waste_collection_schedule import field_terms, lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import NO_MIXED_DATES, StepHints
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://home.collectviridis.hu/"


_CALENDAR = retrievers.LookupChainRetriever(
    steps=(
        retrievers.Lookup(
            _HOME_URL,
            pick=lookups.link_pick("municipality", href=r"/storage/pdf/"),
        ),
    ),
    url=lambda calendar_url, **_: calendar_url,
)
_PARSER = grid.GridCalendarParser(
    district=None,
    street="street",
    # Tuesday is everyone's day, Friday the housing estate's alone.
    mixed_days={"Solymár": {"Nem lakótelep": {1}, "Lakótelep": {1, 4}}},
    part="district",
)
_SETTLEMENTS = retrievers.Lookup(
    _HOME_URL,
    pick=lambda response, **_: lookups.link_names(response, href=r"/storage/pdf/"),
)


@final
class Source(BaseSource):
    TITLE = "Collect Viridis Kft."
    DESCRIPTION = (
        "Source for Collect Viridis Kft. (Bicske) waste calendars: settlements "
        "around Bicske, Budakeszi and Pilisvörösvár in Fejér and Pest county, "
        "Hungary."
    )
    URL = "https://www.collectviridis.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    # One calendar is linked per settlement; next year's replaces it in place.
    KEEP_CURRENT_YEAR = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Bodmér": {"municipality": "Bodmér"},
        "Pilisszántó": {"municipality": "pilisszanto"},
        "Telki": {"municipality": "Telki"},
        "Óbarok": {"municipality": "Óbarok"},
        "Budakeszi Erkel Ferenc utca": {
            "municipality": "Budakeszi",
            "street": "Erkel Ferenc utca (a Fő utcától keletre eső rész)",
        },
        "Solymár": {"municipality": "Solymár"},
        "Solymár Lakótelep": {"municipality": "Solymár", "district": "Lakótelep"},
        "Páty": {"municipality": "Páty"},
        "Budakeszi Ady Endre utca": {
            "municipality": "Budakeszi",
            "street": "Ady Endre utca",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Street split between districts": {
            "municipality": "Budakeszi",
            "street": "Erkel Ferenc utca",
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
        ),
    )

    STEP_HINTS = StepHints(
        places={
            "Solymár": {
                "district": {
                    "en": "The mixed waste of the housing estate is also collected on Friday.",
                    "hu": "A lakótelepről pénteken is elviszik a vegyes hulladékot.",
                }
            },
            "Budakeszi": {
                "street": {
                    "en": "Without the street, only the garden waste dates are shown here.",
                    "hu": "Utca nélkül itt csak a zöldhulladék dátumai jelennek meg.",
                }
            },
            ("Bicske", "Dorog"): {"confirm": NO_MIXED_DATES},
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your settlement as listed in the 'Hulladéknaptárak' menu of "
            "https://www.collectviridis.hu. The street is only needed in Budakeszi: "
            "without it only green waste is returned there. The district is only "
            "needed in Solymár, where the housing estate ('Lakótelep') has mixed "
            "waste collected on Fridays too. Bicske and Dorog return no mixed waste "
            "dates, because their calendar does not say whose each day is."
        ),
        "hu": (
            "Válaszd ki a településedet úgy, ahogy a https://www.collectviridis.hu "
            "oldal „Hulladéknaptárak” menüjében szerepel. Az utca csak Budakeszin "
            "kell: nélküle ott csak a zöldhulladék dátumai jelennek meg. A "
            "városrész csak Solymáron kell, mert a lakótelepről pénteken is "
            "elviszik a vegyes hulladékot. Bicskén és Dorogon a vegyes hulladék "
            "dátumai nem jelennek meg, mert a naptár nem mondja meg, melyik nap "
            "kié."
        ),
    }

    retrieve = _CALENDAR
    parse = _PARSER
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict[str, str]) -> list[str]:
        """Implements the config_params.cascading_select() contract."""
        if field == "municipality":
            return _SETTLEMENTS(retrievers.detached_source())
        if field == "district":
            return _PARSER.parts(selections.get("municipality"))
        source = retrievers.detached_source(selections)
        return _PARSER.streets(_CALENDAR(source), source)
