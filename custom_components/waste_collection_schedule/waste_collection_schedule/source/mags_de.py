"""mags Mönchengladbacher Abfall-, Grün- und Straßenbetriebe AöR (mags.de).

Demonstrates: a year-scoped ICS GET whose raw body needs cleaning before it's
parseable at all — the feed emits non-ASCII characters inside the ``UID``
field (breaks strict ICS UID grammar) and a stray ``// GEM`` comment on data
lines. ``YearlyRetriever`` fetches this year and, from December, next year too;
``_CleanedIcsParser`` does the line-by-line cleanup, then delegates to the same
``service.ICS.ICS`` converter every other ICS source uses (``split_at="/"`` for
the combined rounds). ``ICSTransformer`` does the rest.

The endpoint takes a single ``year`` argument. A year that is not published yet
is answered with the current calendar instead of an error, so the two responses
can repeat each other and are deduplicated.
"""

import datetime
from typing import TYPE_CHECKING, ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street, text_field
from waste_collection_schedule.parsers import EachResponse
from waste_collection_schedule.preprocessors import Deduplicate
from waste_collection_schedule.retrievers import Request, YearlyRetriever
from waste_collection_schedule.service.ICS import ICS
from waste_collection_schedule.transformers import ICSTransformer

if TYPE_CHECKING:
    from waste_collection_schedule.retrievers import Response

_API_URL = "https://mags.de/ics/icscal.php"


class _CleanedIcsParser:
    """Strip mags.de's non-ASCII UIDs and stray "// GEM" comment before parsing.

    Mirrors the legacy ``fetch()``'s line-by-line cleanup exactly: only ``UID``
    lines get the umlaut substitution (the rest of the calendar is fine as
    UTF-8), every line has "// GEM" stripped, then the cleaned body is handed
    to the shared ``ICS`` converter.
    """

    def __init__(self, split_at: str | None = None):
        self._ics = ICS(split_at=split_at)

    def __call__(
        self, response: "Response", source: "BaseSource | None" = None
    ) -> list[tuple[datetime.date, str]]:
        cleaned_lines: list[str] = []
        for line in response.text.splitlines():
            if line.startswith("UID"):
                line = line.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
            cleaned_lines.append(line.replace("// GEM", ""))
        return self._ics.convert("\n".join(cleaned_lines))


@final
class Source(BaseSource):
    TITLE = "mags Mönchengladbacher Abfall-, Grün- und Straßenbetriebe AöR"
    DESCRIPTION = "Source for Stadt Mönchengladbach"
    URL = "https://mags.de"
    COUNTRY = "de"
    # mags.de answers HTTP 200 with an empty VCALENDAR for unknown addresses
    # and during backend hiccups; raise instead of wiping the schedule.
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Schlossacker 43": {"street": "Schlossacker", "number": 43, "turnus": 2},
        "Azaleenweg 24": {"street": "Azaleenweg", "number": 24, "turnus": 2},
    }

    PARAMS = (
        street("street"),
        house_number("number"),
        text_field("turnus", label="Turnus", default="2"),
    )

    retrieve = YearlyRetriever(
        fetch=Request(
            _API_URL,
            params=lambda year, context, street, number, turnus, **_: {
                "building_number": number,
                "building_number_addition": "",
                "street_name": street,
                "turnus": turnus,
                "year": year,
            },
        ),
    )
    parse = EachResponse(_CleanedIcsParser(split_at="/"))
    preprocess = Deduplicate()
    transform = ICSTransformer(
        type_value_map={
            "Restmüll (Grau)": wt.GENERAL_WASTE,
            "Bioabfall (Braun)": wt.ORGANIC,
            "Verpackungen (Gelb)": wt.RECYCLABLES,
            "Altpapier (Blau)": wt.PAPER,
            "Papiermobil": wt.PAPER,
            "Grünschnitt": wt.GARDEN_WASTE,
            "Elektrokleingeräte-Sammlung": wt.ELECTRONICS,
            "Abholung Weihnachtsbäume": wt.GARDEN_WASTE,
            "Frühjahrsputz": None,  # community clean-up day
        }
    )

    def __init__(self, street: str, number: str | int, turnus: str | int = 2):
        super().__init__(street=street, number=number, turnus=turnus)
