from typing import ClassVar, final

from waste_collection_schedule import parsers, preprocessors, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    house_number,
    postcode,
    street,
    text_field,
)
from waste_collection_schedule.field_terms import CITY
from waste_collection_schedule.service.MsvaAddressRegister import SelectAddress
from waste_collection_schedule.transformers import JsonTransformer

# The "När kommer sopbilen?" widget on msva.se. It answers with every address and
# its next pickups; the api.sundsvall.se API behind it now requires a login token.
API_URL = (
    "https://msva.se/appresource/4.558e1c7219d9a61701a2b7/"
    "12.558e1c7219d9a61701a2c4/allAddresses"
)


@final
class Source(BaseSource):
    TITLE = "Mittsverige Vatten & Avfall"
    DESCRIPTION = "Source for Mittsverige Vatten & Avfall (MSVA) waste collection schedule, Sundsvall kommun."
    URL = "https://www.msva.se"
    COUNTRY = "se"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.FOOD_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Västra Radiogatan 18, Sundsvall": {
            "street": "Västra Radiogatan",
            "house_number": "18",
            "postal_code": "85461",
            "city": "Sundsvall",
        },
        "Västra Radiogatan 22, Sundsvall": {
            "street": "Västra Radiogatan",
            "house_number": "22",
            "postal_code": "85461",
            "city": "Sundsvall",
        },
    }

    PARAMS = (
        street("street"),
        house_number("house_number"),
        postcode("postal_code"),
        text_field("city", term=CITY, default="Sundsvall"),
        text_field("additional_information", "Additional information", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the street, house number and postal code of your property "
            "as shown in the address search on msva.se (När kommer sopbilen?). "
            "City is optional and not used for the lookup. Additional "
            "information is a house letter or unit identifier, e.g. 'A'; leave "
            "it empty if not applicable."
        ),
        "de": (
            "Geben Sie Straße, Hausnummer und Postleitzahl Ihres Grundstücks "
            "so ein, wie die Adresssuche auf msva.se (När kommer sopbilen?) sie "
            "anzeigt. Stadt ist optional und wird für die Abfrage nicht "
            "verwendet. Zusatzinformation ist eine Hauskennung, z.B. 'A'; leer "
            "lassen, falls nicht zutreffend."
        ),
    }

    retrieve = retrievers.Request(API_URL)
    parse = parsers.JsonParser("allAddresses")
    # One record per facility, each carrying its list of next pickups. ``city``
    # is not matched: it is the postal town, which users often confuse with the
    # municipality (#8209), and the other three arguments identify the property.
    preprocess = preprocessors.Compose(
        SelectAddress(),
        preprocessors.ExplodeList("schedules"),
        preprocessors.Deduplicate(
            key=lambda row: (row["nextPickupDate"], row["wasteType"])
        ),
    )
    transform = JsonTransformer(
        date_key="nextPickupDate",
        type_key="wasteType",
        type_value_map={
            "WASTE": wt.GENERAL_WASTE,
            "FOOD": wt.FOOD_WASTE,
            "PAPER": wt.PAPER,
            "PLASTIC": wt.RECYCLABLES,
        },
    )
