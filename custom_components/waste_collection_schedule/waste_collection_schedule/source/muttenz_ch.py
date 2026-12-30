from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.service.IWeb import (
    AbfalldatenRows,
    abfalldaten_parser,
)
from waste_collection_schedule.transformers import ICSTransformer

# Muttenz runs on the Swiss "i-web" municipal CMS and publishes its dated
# collections on the shared /abfalldaten page (see service/IWeb.py).


@final
class Source(BaseSource):
    TITLE = "Gemeinde Muttenz"
    DESCRIPTION = "Source for the municipality of Muttenz, Switzerland."
    URL = "https://www.muttenz.ch"
    COUNTRY = "ch"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@markvp"]
    API_URL = "https://www.muttenz.ch/abfalldaten"

    TEST_CASES: ClassVar[dict] = {"Muttenz": {}}

    PARAMS = ()

    HOWTO: ClassVar[dict] = {
        "en": (
            "Muttenz publishes a single municipality-wide collection calendar, "
            "so no address or other argument is required."
        ),
        "de": (
            "Muttenz veröffentlicht einen einzigen gemeindeweiten Abfallkalender, "
            "daher ist kein Argument erforderlich."
        ),
    }

    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
    ]

    parse = abfalldaten_parser()
    preprocess = AbfalldatenRows()
    # A label missing from the map is resolved against the shared vocabulary or
    # kept verbatim, so a renamed collection is never silently dropped. The
    # provider's label is carried along because paper is collected on different
    # days in the south and the north of the municipality.
    transform = ICSTransformer(
        carry_raw_label=True,
        type_value_map={
            "Papiersammlung": wt.PAPER,
            "Papiersammlung Muttenz Süd": wt.PAPER,
            "Papiersammlung Muttenz Nord": wt.PAPER,
            "Kunststoffsammlung": wt.RECYCLABLES,
            "Altmetallabfuhr": wt.RECYCLABLES,
            # The provider's former spelling (a missing "f").
            "Altmetallabuhr": wt.RECYCLABLES,
            "Grünabfuhr": wt.GARDEN_WASTE,
            "Häckseltag": wt.GARDEN_WASTE,
            "Weihnachtsbaumabfuhr": wt.GARDEN_WASTE,
            "Sonderabfallsammlung": wt.HAZARDOUS,
        },
    )
