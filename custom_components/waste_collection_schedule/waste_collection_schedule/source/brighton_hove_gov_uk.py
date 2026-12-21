from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import boolean, postcode, uprn
from waste_collection_schedule.service.BrightonHoveCollections import (
    NOT_SUBSCRIBED_SUFFIX,
    SHOW_UNSUBSCRIBED,
    BrightonHoveParser,
    BrightonHoveRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

# Only with show_unsubscribed_garden_waste: the garden waste round the council
# lists for a property with no subscription. A type of its own, so it never
# merges with the collections of a subscribed property.
GARDEN_WASTE_NOT_SUBSCRIBED = wt.WasteType(
    id="brighton_hove_gov_uk:garden_waste_not_subscribed",
    icon=wt.GARDEN_WASTE.icon,
    color=wt.GARDEN_WASTE.color,
    names={"en": f"Garden Waste{NOT_SUBSCRIBED_SUFFIX}"},
    auto_resolve=False,
)


@final
class Source(BaseSource):
    TITLE = "Brighton & Hove City Council"
    DESCRIPTION = "Source for Brighton & Hove City Council."
    URL = "https://www.brighton-hove.gov.uk/"
    COUNTRY = "uk"
    # A matched property can legitimately have nothing in the council's short
    # window. An unknown postcode or UPRN is raised by the retriever.
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.FOOD_WASTE,
        GARDEN_WASTE_NOT_SUBSCRIBED,
    ]

    TEST_CASES: ClassVar[dict] = {
        "11 West Drive": {"postcode": "BN2 0GD", "uprn": "000022064770"},
        "11 West Drive, garden waste without a subscription": {
            "postcode": "BN2 0GD",
            "uprn": "000022064770",
            SHOW_UNSUBSCRIBED: True,
        },
    }

    PARAMS = (
        postcode(),
        uprn(),
        boolean(
            SHOW_UNSUBSCRIBED,
            "Show garden waste without a subscription",
            default=False,
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your postcode and your property's UPRN "
            "(https://www.findmyaddress.co.uk/). The council only publishes "
            "the next couple of weeks. Garden waste is listed only when the "
            "property is subscribed. Turn on show_unsubscribed_garden_waste to "
            "also get its dates as Garden Waste (not subscribed) when it is not, "
            "for example to notice a subscription that has lapsed."
        ),
    }

    retrieve = BrightonHoveRetriever("https://enviroservices.brighton-hove.gov.uk/")
    parse = BrightonHoveParser()
    transform = ICSTransformer(
        type_value_map={
            "Refuse": wt.GENERAL_WASTE,
            "Recycling": wt.RECYCLABLES,
            "Food waste": wt.FOOD_WASTE,
            "Garden Waste": wt.GARDEN_WASTE,
            f"Garden Waste{NOT_SUBSCRIBED_SUFFIX}": GARDEN_WASTE_NOT_SUBSCRIBED,
        },
    )
