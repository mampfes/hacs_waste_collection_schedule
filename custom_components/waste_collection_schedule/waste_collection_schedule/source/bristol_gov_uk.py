import re
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import uprn
from waste_collection_schedule.transformers import RowTransformer

FINDER_URL = "https://waste.bristol.gov.uk/collection-day-finder"


@final
class Source(BaseSource):
    TITLE = "Bristol City Council"
    DESCRIPTION = "Source for bristol.gov.uk services for Bristol City Council, UK."
    URL = "https://bristol.gov.uk"
    TEST_CASES: ClassVar[dict] = {
        "Test_001": {"uprn": "107652"},
        "Test_002": {"uprn": "2987"},
        "Test_003": {"uprn": 17929},
        "Communal bins": {"uprn": "309409"},
    }
    COUNTRY = "uk"
    PARAMS = (uprn(),)
    # An unknown UPRN is answered with the address search page again.
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.FOOD_WASTE,
        wt.GARDEN_WASTE,
        wt.GLASS,
        wt.PAPER,
        wt.PLASTIC,
        wt.METAL,
    ]

    retrieve = retrievers.Request(
        f"{FINDER_URL}/your-collections",
        method="POST",
        before=(
            retrievers.Lookup(
                FINDER_URL,
                pick=lambda response, **_: retrievers.form_inputs(
                    response.text, required=("_csrf",)
                )["_csrf"],
            ),
        ),
        # The empty postcode field must be present, or the request is rejected.
        data=lambda csrf, uprn, **_: {
            "_csrf": csrf,
            "gazId": "UPRN" + str(uprn).zfill(12),
            "postcode": "",
        },
        # Some addresses take close to a minute to answer.
        timeout=90,
    )
    # Each container shows its last and next collection, without a year.
    parse = parsers.HtmlLabelledDates(
        "#containers > div",
        label="h2",
        date=":scope",
        date_pattern=r"day (\d{1,2} [A-Z][a-z]+)",
        all_dates=True,
    )
    transform = RowTransformer(
        parse_date=date_parsers.nearest_year("%d %B"),
        # Drop the container size: "Food waste bin (140 litres)".
        clean=lambda label: re.sub(r"\s*\(\d+ litres\)", "", label),
        type_value_map={
            "black wheelie bin": wt.GENERAL_WASTE,
            "general waste bin": wt.GENERAL_WASTE,
            "black recycling box": wt.RECYCLABLES,
            "green recycling box": wt.RECYCLABLES,
            "blue recycling bag": wt.RECYCLABLES,
            "red recycling bag": wt.RECYCLABLES,
            "brown food waste bin": wt.FOOD_WASTE,
            "food waste bin": wt.FOOD_WASTE,
            "green garden waste bin": wt.GARDEN_WASTE,
            "mixed glass recycling bin": wt.GLASS,
            "paper recycling bin": wt.PAPER,
            "cardboard recycling bin": wt.PAPER,
            "cans, foil and plastic recycling bin": [wt.PLASTIC, wt.METAL],
        },
    )
