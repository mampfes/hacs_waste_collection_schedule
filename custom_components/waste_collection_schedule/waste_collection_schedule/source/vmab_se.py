from typing import ClassVar, final

from bs4 import BeautifulSoup
from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, street_address
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.preprocessors import TextDatedBlocks
from waste_collection_schedule.regions import region
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever
from waste_collection_schedule.transformers import ICSTransformer

# The public page https://vmab.se/privat/vmabs-tomningskalender embeds the
# calendar service at https://cal.vmab.se/. The address is searched first; the
# id in the list of hits is what the calendar request needs. The schedule comes
# back injected into a script tag as the events of a browsable calendar:
#
#   { title: 'Max 1, Fyrfackskärl', start: '2026-01-07' },
#
# Houses have two "fyrfack" (four-slot) bins, Max 1 and Max 2, each holding
# several waste types, so neither has a single canonical type. Apartment
# buildings and municipal properties are not covered by this service.
#
# Bromölla runs the same calendar software on its own host,
# https://cal-bromolla.vmab.se/. Its houses have the same two fyrfack bins,
# titled "Kärl 1, Fyrfack 1" and "Kärl 2, Fyrfack 2", and it also lists
# single-stream and multi-bin properties with titles such as
# "Restavfall, 140 l kärl" (bin size after the comma).

APIS = {
    "vmab": "https://cal.vmab.se",
    "bromolla": "https://cal-bromolla.vmab.se",
}

_HEADERS = {
    "Accept-Encoding": "identity",
    "Accept": "*/*",
    "Accept-Language": "sv-SE,sv;q=0.9",
}


def _split(street_address: str) -> tuple[str, str]:
    """ "Street 1, City" -> ("Street 1", "City")."""
    street, _, city = street_address.partition(",")
    return street.strip(), city.strip()


def _pickup_id(response, street_address: str, **_) -> str:
    """The id of the search hit matching both street and city."""
    street, city = _split(street_address)
    hits = BeautifulSoup(response.text, "html.parser").select("li[id]")
    for hit in hits:
        street_el = hit.select_one("span.address")
        city_el = hit.select_one("span.city")
        if (
            street_el is not None
            and city_el is not None
            and street_el.get_text() == street
            and city_el.get_text() == city
        ):
            return str(hit["id"])
    raise SourceArgumentNotFound("street_address", street_address)


@final
class Source(BaseSource):
    TITLE = "VMAB"
    DESCRIPTION = "Source for Västblekinge Miljö AB and Bromölla waste collection."
    URL = "https://vmab.se"
    COUNTRY = "se"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.OTHER,
        wt.GENERAL_WASTE,
        wt.FOOD_WASTE,
        wt.GARDEN_WASTE,
        wt.GLASS,
        wt.METAL,
        wt.PAPER,
        wt.PLASTIC,
    ]

    REGIONS = (
        region("VMAB", url="https://vmab.se", region="vmab"),
        region("Bromölla", url="https://cal-bromolla.vmab.se", region="bromolla"),
    )

    TEST_CASES: ClassVar[dict] = {
        "Home": {"street_address": "Rosenborgsvägen 35, Karlshamn"},
        "Bromölla four-slot bins": {
            "street_address": "Bergsvägen 34, Sölvesborg",
            "region": "bromolla",
        },
        "Bromölla food and residual waste": {
            "street_address": "Storgatan 1, Bromölla",
            "region": "bromolla",
        },
        "Bromölla four-slot bins and garden waste": {
            "street_address": "Blåbärsstigen 8, Bromölla",
            "region": "bromolla",
        },
    }

    PARAMS = (
        street_address("street_address"),
        dropdown("region", list(APIS), default="vmab"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street address and city, separated by a comma, exactly "
            "as they appear when you search for your address on "
            "https://vmab.se/privat/vmabs-tomningskalender, "
            "e.g. `Rosenborgsvägen 35, Karlshamn`. For VMAB, only houses with "
            "the four-slot bins (Max 1 and Max 2) are covered, not apartment "
            "buildings. For Bromölla, choose `bromolla` as the region and use "
            "the address as listed on https://cal-bromolla.vmab.se, e.g. "
            "`Bergsvägen 34, Sölvesborg`."
        ),
    }

    retrieve = LookupChainRetriever(
        steps=(
            Lookup(
                lambda region, **_: f"{APIS[region]}/search_suggestions.php",
                method="POST",
                data=lambda street_address, **_: {
                    "search_address": _split(street_address)[0]
                },
                headers=_HEADERS,
                pick=_pickup_id,
            ),
        ),
        url=lambda pickup_id, region, **_: f"{APIS[region]}/get_data.php",
        method="POST",
        data=lambda pickup_id, street_address, **_: {
            "chosen_address": " ".join(_split(street_address)),
            "chosen_address_pickupid": pickup_id,
        },
        headers=_HEADERS,
    )
    parse = parsers.TextParser()
    # Only the bin name ("Max 1", "Kärl 1", "Restavfall") is kept, as before;
    # a template example in a comment of the page has a time in its date and
    # does not match.
    preprocess = TextDatedBlocks(
        block_pattern=(
            r"title:\s*'(?P<labels>[^',]*)[^']*',\s*"
            r"start:\s*'(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})'"
        ),
    )
    # Max 1 / Kärl 1: food, burnable, coloured glass, newspapers; Max 2 /
    # Kärl 2: plastic, paper packaging, clear glass, metal. Each mixes several
    # types. The single-stream bins of Bromölla are named by their material;
    # "Matavfall", "Restavfall" and "Trädgårdsavfall" resolve on their own.
    transform = ICSTransformer(
        type_value_map={
            "Max 1": wt.OTHER,
            "Max 2": wt.OTHER,
            "Kärl 1": wt.OTHER,
            "Kärl 2": wt.OTHER,
            "Färgat glas": wt.GLASS,
            "Ofärgat glas": wt.GLASS,
            "Metallförp": wt.METAL,
            "Pappförp": wt.PAPER,
            "Plastförp": wt.PLASTIC,
            "Tidningar": wt.PAPER,
        },
        carry_raw_label=True,
    )
