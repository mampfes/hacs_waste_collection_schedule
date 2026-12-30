from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.regions import region
from waste_collection_schedule.service.A_region_ch import (
    TYPE_VALUE_MAP,
    ARegionIcsParser,
    ARegionRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

TITLE = "GAF Fricktal"
DESCRIPTION = (
    "Source for the Gemeindeverband Abfallbewirtschaftung Unteres Fricktal (GAF)"
)
URL = "https://www.abfall-gaf.ch"
COUNTRY = "ch"

TEST_CASES = {
    "Arisdorf": {"municipality": "Arisdorf"},
    "Rheinfelden Sektor A": {"municipality": "Rheinfelden", "district": "Sektor A"},
    "Rheinfelden Sektor B": {"municipality": "Rheinfelden", "district": "Sektor B"},
    "Rheinfelden Sektor C": {"municipality": "Rheinfelden", "district": "Sektor C"},
    "Möhlin Nord": {"municipality": "Möhlin", "district": "Nord"},
    "Möhlin Süd": {"municipality": "Möhlin", "district": "Süd"},
    "Wegenstetten": {"municipality": "Wegenstetten"},
}

MUNICIPALITIES = {
    "Arisdorf": "/index.php?apid=41722890&apparentid=1804004575",
    "Augst": "/index.php?apid=1423533326&apparentid=1804004575",
    "Buus": "/index.php?apid=1590349913&apparentid=1804004575",
    "Hellikon": "/index.php?apid=716555970&apparentid=1804004575",
    "Hersberg": "/index.php?apid=4373039&apparentid=1804004575",
    "Kaiseraugst": "/index.php?apid=1295356269&apparentid=1804004575",
    "Magden": "/index.php?apid=85537631&apparentid=1804004575",
    "Maisprach": "/index.php?apid=2014396998&apparentid=1804004575",
    "Möhlin": "/index.php?apid=1451995317&apparentid=1804004575",
    "Olsberg": "/index.php?apid=1550800216&apparentid=1804004575",
    "Rheinfelden": "/index.php?apid=32056794&apparentid=1804004575",
    "Rheinfelden-Augarten": "/index.php?apid=1766604213&apparentid=1804004575",
    "Wallbach": "/index.php?apid=300251078&apparentid=1804004575",
    "Wegenstetten": "/index.php?apid=669908818&apparentid=1804004575",
    "Wintersingen": "/index.php?apid=1810902134&apparentid=1804004575",
    "Zeiningen": "/index.php?apid=498638591&apparentid=1804004575",
    "Zuzgen": "/index.php?apid=373928723&apparentid=1804004575",
}

# Rheinfelden and Möhlin split the household rounds into sectors that are
# separate tours, so the household names its sector as the district.
SECTORS = {
    "Rheinfelden": {
        "Sektor A": r"\bSektor A\b",
        "Sektor B": r"\bSektor B\b",
        "Sektor C": r"\bSektor C\b",
    },
    "Möhlin": {
        "Nord": r"\bNord\b",
        "Süd": r"\bSüd\b",
    },
}


# Tour titles of GAF that the shared A-Region map does not know. A bring day at
# a Werkhof ("Entsorgungstag Werkhof", "Annahmezeiten Werkhof", ...) accepts
# several materials and has no waste type of its own, so it keeps its label.
_GAF_TYPES = {
    "Abholung Häckselmaterial": wt.GARDEN_WASTE,
    "Grünguttour Alle Sektoren": wt.GARDEN_WASTE,
    "Weihnachtsbäume Entsorgung mit Grüngut": wt.GARDEN_WASTE,
    "Weihnachtsbäume Häckseldienst": wt.GARDEN_WASTE,
    "Weihnachtsbäume Häckseldienst Liebrüti": wt.GARDEN_WASTE,
    "Papiersammlung": wt.PAPER,
    "Papiersammlung Süd & Nord": wt.PAPER,
    "Papier- und Kartonsammlung (Holsystem)": wt.PAPER,
    "Papier- und Kartonsammlung (Bringsystem)": wt.PAPER,
    "Kartonsammlung": wt.CARTONS,
    "Altmetallsammlung": wt.RECYCLABLES,
    "Elektroschrott Annahme Werkhof": wt.ELECTRONICS,
}


@final
class Source(BaseSource):
    TITLE = TITLE
    DESCRIPTION = DESCRIPTION
    URL = URL
    COUNTRY = COUNTRY

    TEST_CASES = TEST_CASES

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.GARDEN_WASTE,
        wt.PLASTIC,
        wt.PAPER,
        wt.CARTONS,
        wt.RECYCLABLES,
        wt.ELECTRONICS,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your municipality. In Rheinfelden (`Sektor A`, `Sektor B` "
            "or `Sektor C`) and Möhlin (`Nord` or `Süd`) the household "
            "rounds are split into sectors: enter yours as the district, as "
            "shown on https://m.abfall-gaf.ch. Rheinfelden-Augarten is its own "
            "municipality."
        ),
        "de": (
            "Wählen Sie Ihre Gemeinde. In Rheinfelden (`Sektor A`, `Sektor B` "
            "oder `Sektor C`) und Möhlin (`Nord` oder `Süd`) sind die "
            "Haushaltstouren in Sektoren unterteilt: Geben Sie Ihren Sektor als "
            "Bezirk an, wie auf https://m.abfall-gaf.ch angezeigt. "
            "Rheinfelden-Augarten ist eine eigene Gemeinde."
        ),
    }

    PARAMS = (
        municipality(field="municipality"),
        district(field="district", optional=True),
    )

    REGIONS = tuple(
        region(f"{m} {d}", municipality=m, district=d)
        for m, sectors in SECTORS.items()
        for d in sectors
    ) + tuple(region(m, municipality=m) for m in MUNICIPALITIES if m not in SECTORS)

    # Christmas tree collections ("Weihnachtsbäume") and chipping rounds
    # share GARDEN_WASTE with the regular "Grüntour" and often fall on the same
    # day; merge same-day duplicates in the calendar while keeping the raw
    # tour labels for descriptions and distinct sensor bins.
    IGNORE_DUPLICATES_DEFAULT = True

    retrieve = ARegionRetriever(
        service="gaf", municipalities=MUNICIPALITIES, sectors=SECTORS
    )
    parse = ARegionIcsParser()
    transform = ICSTransformer(
        type_value_map={**TYPE_VALUE_MAP, **_GAF_TYPES},
        carry_raw_label=True,
    )
