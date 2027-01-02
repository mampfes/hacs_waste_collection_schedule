from typing import Any, ClassVar, final
from urllib.parse import urlsplit

from waste_collection_schedule import field_terms, lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select, municipality
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.regions import region
from waste_collection_schedule.service import MieszkaniecInfo
from waste_collection_schedule.transformers import ICSTransformer

# Each municipality names its own waste types; these are the names in use.
_TYPES: dict[str, wt.WasteType | list[wt.WasteType]] = {
    "Zmieszane": wt.GENERAL_WASTE,
    "Zmieszane / komunalne": wt.GENERAL_WASTE,
    "BIO": wt.ORGANIC,
    "Odpady biodegradowalne": wt.ORGANIC,
    "Papier": wt.PAPER,
    "Papier i tektura": wt.PAPER,
    "Szkło": wt.GLASS,
    "Szkło kolorowe": wt.GLASS,
    "Szkło bezbarwne": wt.GLASS,
    "Tworzywo sztuczne": wt.PLASTIC,
    "Tworzywa sztuczne": wt.PLASTIC,
    "Metale i tworzywa sztuczne": [wt.PLASTIC, wt.METAL],
    "Tekstylia i obuwie": wt.TEXTILES,
    "Gabaryty": wt.BULKY_WASTE,
    "Odpady wielkogabarytowe": wt.BULKY_WASTE,
    "Wielkogabarytowe i elektrosprzęt": [wt.BULKY_WASTE, wt.ELECTRONICS],
    "Popiół": wt.OTHER,
}


def _page_url(municipality: str, **_: Any) -> str:
    """The schedule page for "marklowice.pl", also when pasted as a full URL."""
    value = municipality.strip()
    host = urlsplit(value if "://" in value else f"https://{value}").netloc.lower()
    return f"https://{host}{MieszkaniecInfo.SCHEDULE_PATH}"


_PAGE = MieszkaniecInfo.page(_page_url)


def _option_id(
    response: Any, *, municipality: str, address: str | None = None, **_: Any
) -> str:
    options = MieszkaniecInfo.address_options(response)
    if not options:
        raise SourceArgumentNotFound(
            "municipality", municipality, "this website has no collection schedule."
        )
    if not address:
        raise SourceArgumentRequiredWithSuggestions(
            "address", "Select your address from the list.", sorted(options)
        )
    return lookups.resolve(
        options, address, argument="address", normalize=lookups.normalize_loose
    )


@final
class Source(BaseSource):
    TITLE = "MieszkaniecINFO"
    DESCRIPTION = (
        "Source for Polish municipalities using the MieszkaniecINFO "
        "(mieszkaniec.info) portal."
    )
    URL = "https://mieszkaniec.info"
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@btaczala"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Marklowice, Bławatkowa": {
            "municipality": "marklowice.pl",
            "address": "Marklowice ul. Bławatkowa",
        },
        "Dobiegniew, Szkolna": {
            "municipality": "dobiegniew.pl",
            "address": "Dobiegniew, Szkolna",
        },
        "Dobra, Bezrzecze Aloesowa": {
            "municipality": "dobraszczecinska.pl",
            "address": "Bezrzecze ul. Aloesowa",
        },
        "Góra, Piastów": {
            "municipality": "gora.com.pl",
            "address": "Piastów",
        },
        "Kołczygłowy, Barkocin": {
            "municipality": "kolczyglowy.pl",
            "address": "Barkocin",
        },
    }

    PARAMS = (
        municipality(),
        cascading_select(("address", field_terms.ADDRESS)),
    )

    REGIONS = (
        region(
            "Gmina Dobiegniew",
            url="https://dobiegniew.pl",
            municipality="dobiegniew.pl",
        ),
        region(
            "Gmina Dobra Szczecińska",
            url="https://dobraszczecinska.pl",
            municipality="dobraszczecinska.pl",
        ),
        region(
            "Gmina Góra",
            url="https://gora.com.pl",
            municipality="gora.com.pl",
        ),
        region(
            "Gmina Kołczygłowy",
            url="https://kolczyglowy.pl",
            municipality="kolczyglowy.pl",
        ),
        region(
            "Gmina Marklowice",
            url="https://marklowice.pl",
            municipality="marklowice.pl",
        ),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.GLASS,
        wt.PLASTIC,
        wt.METAL,
        wt.TEXTILES,
        wt.BULKY_WASTE,
        wt.ELECTRONICS,
        wt.OTHER,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "The municipality is the domain of its website, e.g. marklowice.pl. "
            "Another municipality works too if its website has the page "
            "https://<domain>/harmonogram-wywozu-odpadow/ with an address "
            "drop-down list. Select the address exactly as shown in that list. "
            "No house number is needed."
        ),
        "pl": (
            "Gmina to domena jej strony internetowej, np. marklowice.pl. Inna gmina "
            "też zadziała, jeśli jej strona ma podstronę "
            "https://<domena>/harmonogram-wywozu-odpadow/ z rozwijaną listą "
            "adresów. Wybierz pozycję dokładnie tak, jak na tej liście. Numer domu "
            "nie jest potrzebny."
        ),
    }

    retrieve = MieszkaniecInfo.schedule(_PAGE, pick=_option_id)
    parse = MieszkaniecInfo.schedule_parser()
    transform = ICSTransformer(type_value_map=_TYPES, carry_raw_label=True)

    @classmethod
    def get_choices(cls, field: str, selections: dict[str, str]) -> list[str]:
        domain = selections.get("municipality")
        if field != "address" or not domain:
            return []
        page = _PAGE(retrievers.detached_source({"municipality": domain}))
        return sorted(MieszkaniecInfo.address_options(page))
