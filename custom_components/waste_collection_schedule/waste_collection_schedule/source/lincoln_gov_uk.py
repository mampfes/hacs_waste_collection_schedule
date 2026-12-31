from datetime import date, timedelta
from typing import TYPE_CHECKING, ClassVar, final

from waste_collection_schedule import date_parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import postcode, uprn
from waste_collection_schedule.parsers import HtmlParser
from waste_collection_schedule.service.AchieveForms import (
    AchieveFormsRetriever,
    LookupStep,
)
from waste_collection_schedule.transformers import HtmlTransformer

if TYPE_CHECKING:
    from bs4 import Tag

HOSTNAME = "contact.lincoln.gov.uk"
PROCESS_ID = "d75f39bf-afe9-41b6-be0f-f8038f8e2f20"
STAGE_ID = "15741955-491e-4cc5-97c2-82c09dfbc5c6"
INITIAL_URL = (
    f"https://{HOSTNAME}/AchieveForms/?mode=fill&consentMessage=yes"
    f"&form_uri=sandbox-publish://AF-Process-{PROCESS_ID}/"
    f"AF-Stage-{STAGE_ID}/definition.json&process=1"
    f"&process_uri=sandbox-processes://AF-Process-{PROCESS_ID}"
    f"&process_id=AF-Process-{PROCESS_ID}"
)
LOOKUP_ID = "69372c3785443"


def _form_values(context: dict, source: "BaseSource") -> dict:
    # The form itself asks for two weeks; the lookup answers any range.
    today = date.today()
    return {
        "uprndisplay": {"value": source.params["uprn"]},
        "fromdate": {"value": today.isoformat()},
        "todate": {"value": (today + timedelta(days=365)).isoformat()},
    }


def _bin_name(row: "Tag") -> str:
    """The bin is named in the table row above its "Collection On" row."""
    heading = row.find_previous_sibling("tr")
    return heading.get_text(strip=True) if heading is not None else ""


@final
class Source(BaseSource):
    TITLE = "City Of Lincoln Council"
    DESCRIPTION = "Source for City Of Lincoln Council."
    URL = "https://www.lincoln.gov.uk/"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.FOOD_WASTE,
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "LN5 7SH 000235024846": {"postcode": "LN5 7SH", "uprn": "000235024846"},
        "LN2 4SA, 000235042214": {"postcode": "LN24Sa", "uprn": 235042214},
        "LN2 4EB 000235036597": {"postcode": " Ln 24 eB ", "uprn": 235036597},
    }

    # The lookup needs only the UPRN; the postcode stays so that existing
    # configurations keep loading.
    PARAMS = (postcode(), uprn())

    retrieve = AchieveFormsRetriever(
        hostname=HOSTNAME,
        initial_url=INITIAL_URL,
        auth_test_url=f"https://{HOSTNAME}/apibroker/domain/{HOSTNAME}",
        steps=[LookupStep(LOOKUP_ID, form_values=_form_values)],
    )
    # The schedule is one HTML table: a row naming the bin, then a row reading
    # "Collection On: Thursday 31 December 2026", for every collection.
    parse = HtmlParser(
        'tr:-soup-contains("Collection On:")',
        from_json_key=("integration", "transformed", "rows_data", "0", "entries"),
    )
    transform = HtmlTransformer(
        date_getter=lambda row: row.get_text(strip=True).rpartition(":")[2].strip(),
        type_getter=_bin_name,
        parse_date=date_parsers.for_format("%A %d %B %Y"),
        type_value_map={
            "Black (Refuse)": wt.GENERAL_WASTE,
            "Brown (Recycling)": wt.RECYCLABLES,
            "Green (Garden)": wt.GARDEN_WASTE,
            "Orange (Food)": wt.FOOD_WASTE,
        },
    )

    def __init__(self, postcode: str, uprn: str | int):
        super().__init__(postcode=postcode, uprn=str(uprn).zfill(12))
