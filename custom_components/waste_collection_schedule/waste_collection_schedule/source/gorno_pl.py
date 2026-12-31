"""Gmina Górno, Poland.

The municipality publishes its schedule only as a PDF
(https://www.gorno.pl, "Gospodarka odpadami komunalnymi"), with no calendar
feed or API. https://github.com/adamszalapski/gorno-waste-ics transcribes it
into one ICS file per collection area, each holding every published year. This
source maps a village to its area's file.

Replaces the generic ICS YAML preset ``doc/ics/yaml/gorno_pl.yaml``, which asked
the user to paste the file's URL. Configurations using that URL keep working.
"""

from typing import ClassVar, final

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.transformers import ICSTransformer

_ICS_URL = (
    "https://raw.githubusercontent.com/adamszalapski/gorno-waste-ics/main/ics/{}.ics"
)

# Village -> collection area (ICS file name).
_AREAS = {
    "Bęczków": "beczkow-podmachocice",
    "Cedzyna": "cedzyna",
    "Cedzyna 44A-C": "cedzyna-44",
    "Górno": "gorno-gorno-parcele",
    "Górno Osiedle": "leszczyny-gorno-osiedle",
    "Górno Parcele": "gorno-gorno-parcele",
    "Górno Zawada": "wola-jachowa-gorno-zawada",
    "Krajno I": "krajno",
    "Krajno II": "krajno",
    "Krajno Parcele": "krajno",
    "Krajno Zagórze": "skorzeszyce-krajno-zagorze",
    "Leszczyny": "leszczyny-gorno-osiedle",
    "Podmąchocice": "beczkow-podmachocice",
    "Radlin": "radlin",
    "Skorzeszyce": "skorzeszyce-krajno-zagorze",
    "Wola Jachowa": "wola-jachowa-gorno-zawada",
}

# The calendar's SUMMARY values, as the municipality names the fractions.
_TYPES = {
    "Tworzywa sztuczne i metale": wt.RECYCLABLES,
    "Papier": wt.PAPER,
    "Szkło": wt.GLASS,
    "Odpady zmieszane": wt.GENERAL_WASTE,
    "Bioodpady": wt.ORGANIC,
    "Odpady wielkogabarytowe": wt.BULKY_WASTE,
}


@final
class Source(BaseSource):
    TITLE = "Gmina Górno"
    DESCRIPTION = "Source for Gmina Górno, Poland."
    URL = "https://www.gorno.pl"
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adamszalapski"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = list(_TYPES.values())

    TEST_CASES: ClassVar[dict] = {
        "Cedzyna": {"village": "Cedzyna"},
        "Radlin": {"village": "Radlin"},
        "Krajno Parcele": {"village": "Krajno Parcele"},
        "Wola Jachowa": {"village": "Wola Jachowa"},
    }

    PARAMS = (dropdown("village", list(_AREAS), label=field_terms.VILLAGE),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Select your village. The dates are transcribed from the schedule "
            "the municipality publishes on https://www.gorno.pl; if they differ, "
            "the municipality's schedule is authoritative."
        ),
        "pl": (
            "Wybierz swoją miejscowość z listy. Terminy są przepisane z "
            "harmonogramu, który gmina publikuje na https://www.gorno.pl; w razie "
            "różnic obowiązuje harmonogram gminy."
        ),
    }

    retrieve = retrievers.HttpGetRetriever(
        url=lambda village, **_: _ICS_URL.format(
            lookups.resolve(_AREAS, village, argument="village")
        )
    )
    parse = parsers.IcsParser()
    transform = ICSTransformer(type_value_map=_TYPES, carry_raw_label=True)
