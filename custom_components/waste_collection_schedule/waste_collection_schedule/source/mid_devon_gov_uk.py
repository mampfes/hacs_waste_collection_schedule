"""Mid Devon District Council - Collection Day Lookup.

Retrieves collection schedules from the council's Collection Day Lookup API.
Gets a session via the standard AchieveForms handshake, then submits the UPRN
to every runLookup behind the form's "Collection Details" page. The form fills
one field per waste stream, each from its own lookup, and each lookup returns
only the *next* collection of its stream (live-verified 2026-12: the
recycling lookup alone, which is all this source used to query, yields food
waste and recycling but never the residual or garden waste round). The
``Combi*`` lookups serve properties on a combined round and come back empty
for the rest. ``AchieveFormsRetriever(collect_all=True)`` runs them all and
``AchieveFormsRowsParser`` merges their rows.

Each row comes in one of two shapes: a "display" (date) + "CollectionItems"
(one or more bin names, joined by "and") row, or a bare "display" +
"CollectionDay" (a weekday name) row with no item breakdown. The two are a
fallback chain over the same row, so AchieveFormsRowFieldsPreprocessor reads
whichever the property has. Several lookups report the same visit (the food
caddy rides along with garden waste and recycling), so identical
(date, item) pairs are emitted once.
"""

import re
from typing import ClassVar, final

from waste_collection_schedule import date_parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import boolean, uprn
from waste_collection_schedule.preprocessors import Compose, RowFilter
from waste_collection_schedule.service.AchieveForms import (
    AchieveFormsRetriever,
    AchieveFormsRowFieldsPreprocessor,
    AchieveFormsRowsParser,
    LookupStep,
)
from waste_collection_schedule.transformers import RowTransformer

HOSTNAME = "my.middevon.gov.uk"
FORM_PAGE_URL = (
    "https://my.middevon.gov.uk/en/AchieveForms/"
    "?form_uri=sandbox-publish://AF-Process-2289dd06-9a12-4202-ba09-857fe756f6bd/"
    "AF-Stage-eb382015-001c-415d-beda-84f796dbb167/definition.json"
    "&redirectlink=%2Fen&cancelRedirectLink=%2Fen&consentMessage=yes"
)

# runLookup ids of the form's "Collection Details" fields, one per stream.
LOOKUP_IDS = {
    "OrganicCollections": "641c7ae9b4c96",
    "ResidualCollections": "6423144f50ec0",
    "foodCollections": "645e13a01dba1",
    "RecyclingCollections": "642315aacb919",
    "CombiResidualCollections": "64231699483cf",
    "CombiRecyclingCollections": "642421bab7478",
    "CombiOrganicCollections": "6424229605d13",
    "combiFoodCollections": "645e14020c9cc",
}

# Live-observed CollectionItems value: "Blue Food Caddy and Black & Green
# Recycling Boxes" -- items are joined by the WORD "and"; the "&" is part of
# a single item's own name ("Black & Green Recycling Boxes"). The legacy
# source's split regex (`\s+(?:and|&)\s+`) also split on that internal "&",
# producing a spurious extra "Black" fragment; this only splits on "and".
_ITEM_SPLIT_RE = re.compile(r"\s+and\s+", re.IGNORECASE)


def _form_values(ctx: dict, source: BaseSource) -> dict:
    return {
        "UPRN": {"name": "UPRN", "value": source.params["uprn"]},
        "listAddress": {"name": "listAddress", "value": source.params["uprn"]},
    }


def _keep_garden_waste(record: tuple, source: "BaseSource | None") -> bool:
    """Garden waste is a paid subscription; drop it when the user opted out."""
    if source is None or source.params.get("garden_waste") is not False:
        return True
    return "garden" not in str(record[1]).lower()


@final
class Source(BaseSource):
    TITLE = "Mid Devon District Council"
    DESCRIPTION = "Source for waste collection services for Mid Devon District Council"
    URL = "https://www.middevon.gov.uk"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list[wt.WasteType]] = [
        wt.FOOD_WASTE,
        wt.RECYCLABLES,
        wt.GENERAL_WASTE,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Bradninch": {"uprn": 100040359199},
        "Bradninch - string": {"uprn": "100040359199"},
        "Cullompton": {"uprn": 100040354099},
        "Cullompton - no garden waste": {"uprn": 100040354099, "garden_waste": False},
    }

    PARAMS = (
        uprn(),
        # Same name and default as the 2.x source (#8300), so its configs carry over.
        boolean("garden_waste", label="Show garden waste", default=True),
    )

    retrieve = AchieveFormsRetriever(
        hostname=HOSTNAME,
        initial_url=FORM_PAGE_URL,
        collect_all=True,
        steps=[
            LookupStep(lookup_id, form_values=_form_values)
            for lookup_id in LOOKUP_IDS.values()
        ],
    )
    parse = AchieveFormsRowsParser()
    # CollectionItems, when present, names every bin collected that day; a row
    # without it falls back to the collection day name.
    preprocess = Compose(
        AchieveFormsRowFieldsPreprocessor(
            date_field="display",
            label_fields=("CollectionItems", "CollectionDay"),
            first_label_only=True,
            split_labels=_ITEM_SPLIT_RE,
            parse_date=date_parsers.for_format("%d-%b-%y"),
            dedupe=True,
        ),
        RowFilter(_keep_garden_waste),
    )
    transform = RowTransformer(
        type_value_map={
            "blue food caddy": wt.FOOD_WASTE,
            "black & green recycling boxes": wt.RECYCLABLES,
            "black and green recycling boxes": wt.RECYCLABLES,
            "green recycling box": wt.RECYCLABLES,
            "black recycling box": wt.RECYCLABLES,
            "garden waste": wt.GARDEN_WASTE,
            "chargeable garden waste": wt.GARDEN_WASTE,
            "domestic refuse": wt.GENERAL_WASTE,
            "residual (black sack) waste": wt.GENERAL_WASTE,
            "black bin": wt.GENERAL_WASTE,
            "rubbish": wt.GENERAL_WASTE,
        },
    )
