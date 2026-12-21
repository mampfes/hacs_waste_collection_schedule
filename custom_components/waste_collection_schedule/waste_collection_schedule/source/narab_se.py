import datetime
from typing import Any, ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.collection import Collection
from waste_collection_schedule.config_params import (
    customer_number,
    street_address,
)
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFound,
)
from waste_collection_schedule.parsers import HtmlCalendarGrid
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever

# Composes: LookupChainRetriever (NÅRAB's calendar lives on a separate service,
# narabtomningskalender.se, reached in two GET steps: an address autocomplete
# yielding the opaque ids hsG/hsO/knR/abK/nrA, then the calendar endpoint) and
# parsers.HtmlCalendarGrid (that endpoint answers with an HTML month grid whose
# day cells carry one class-marked span per collection). classify() maps each
# provider code to its Swedish label, then onto a canonical WasteType via the
# shared vocabulary (falling back to the verbatim label when Swedish has no
# canonical match).

API_URL_FETCH_ADDRESS = (
    "https://www.narabtomningskalender.se/basfiler/system_ladda_adresser.php"
)
API_URL_FETCH_COLLECTIONS = (
    "https://www.narabtomningskalender.se/basfiler/online_kalender_skapa.php"
)

# Map collection codes to their Swedish trash-type label.
_COLLECTION_LABELS = {
    "B1": "BEDA Kärl 1 - Förpackningar av Papper, Plast, Metall och Ofärgat glas",
    "B2": "BEDA Kärl 2 - Matavfall, Restavfall, Tidningar och Färgat glas",
    "LB": "LILLBEDA (endast Kärl 2) - Matavfall, Restavfall, Tidningar och Färgat glas",
    "KK": "Restavfallskärl",
    "HAS": "Restavfallskärl",
    "HASD": "Mat- & Restavfall delat kärl",
    "HAO": "Restavfallskärl",
    "HAX": "Restavfallskärl",  # codespell:ignore hax
    "FG": "Färgat glas",
    "OFG": "Ofärgat glas",
    "HPL": "Hårdplast",
    "PLF": "Plastförpackningar",
    "MAT": "Matavfall",
    "MET": "Metallförpackningar",
    "MPL": "Mjukplast",
    "ORG": "Matavfall",
    "PAPP": "Pappersförpackningar",
    "TIDN": "Tidningar",
    "WELL": "Wellpapp",
    "TRG": "Trädgårdskärl",
    "LAT": "Latrin",
    "BATT": "Batterier",
    "FETT": "Fett",
    "OLJA": "Olja",
    "SLAM": "Slam",
    "FA": "FA",
}

# The divided bin 2: food waste, residual waste, newspapers and coloured glass.
_KARL_2 = [wt.ORGANIC, wt.GENERAL_WASTE, wt.PAPER, wt.GLASS]

# Canonical type per collection code. The shared vocabulary does not read
# Swedish, so map the codes directly; a divided bin yields one collection per
# fraction. The genuinely ambiguous codes (latrin, sludge, fat) are intentionally
# left out: they fall through to preserved(), keeping their descriptive label.
# A Swedish speaker should sanity-check these.
_CODE_TYPES: dict[str, wt.WasteType | list[wt.WasteType]] = {
    "B2": _KARL_2,
    "LB": _KARL_2,
    "HASD": [wt.GENERAL_WASTE, wt.ORGANIC],
    "KK": wt.GENERAL_WASTE,
    "HAS": wt.GENERAL_WASTE,
    "HAO": wt.GENERAL_WASTE,
    "HAX": wt.GENERAL_WASTE,  # codespell:ignore hax
    "MAT": wt.ORGANIC,
    "ORG": wt.ORGANIC,
    "WELL": wt.PAPER,
    "TIDN": wt.PAPER,
    "PAPP": wt.PAPER,
    "B1": wt.RECYCLABLES,
    "PLF": wt.RECYCLABLES,
    "MET": wt.RECYCLABLES,
    "MPL": wt.RECYCLABLES,
    "HPL": wt.RECYCLABLES,
    "FG": wt.GLASS,
    "OFG": wt.GLASS,
    "TRG": wt.GARDEN_WASTE,
    "BATT": wt.HAZARDOUS,
    "OLJA": wt.HAZARDOUS,
    "FA": wt.HAZARDOUS,
}


# Map Swedish month names to month numbers.
def _autocomplete_params(address: str, **_: Any) -> dict:
    return {
        "svar": address,
        "limit": "500",
        "timestamp": str(int(datetime.datetime.now().timestamp() * 1000)),
    }


def _pick_address(response, address: str, kundNr=0, **_: Any) -> tuple:
    """The opaque ids of the autocompleted address the calendar endpoint needs."""
    kund_nr = kundNr or 0

    addresses = _parse_address_list(response.text)
    if len(addresses) == 1:
        return tuple(addresses[0].values())
    if not addresses:
        raise SourceArgumentNotFound(argument="address", value=address)

    if int(kund_nr) == 0:
        raise SourceArgumentException(
            argument="address",
            message=f"Multiple values found for the argument 'address' with the value '{address}'",
        )
    for addr in addresses:
        if addr["knR"] == str(kund_nr):
            return tuple(addr.values())
    raise SourceArgumentException(
        argument="kundNr",
        message=f"No results found for the argument 'kundNr' with the value '{kund_nr}'. Please check the value and verify the address.",
    )


def _parse_address_list(text: str) -> list[dict[str, str]]:
    addresses = []
    for line in text.strip().splitlines():
        parts = line.split("|")
        if len(parts) != 5:
            raise ValueError(f"Expected 5 parts in line, got {len(parts)}: {line}")
        hsG, hsO, knR, abK, nrA = (p.strip() for p in parts)
        addresses.append({"hsG": hsG, "hsO": hsO, "knR": knR, "abK": abK, "nrA": nrA})
    return addresses


def _calendar_params(resolved: tuple, **params: Any) -> dict:
    """clid is a static value; it may need updating if the API ever changes it."""
    hsG, hsO, knR, abK, nrA = resolved
    return {
        "hsG": hsG,
        "hsO": hsO,
        "knR": knR,
        "abK": abK,
        "nrA": nrA,
        "lang": "sv",
        "clid": "e97828682dc80c2b36df990778fb41a1",
    }


@final
class Source(BaseSource):
    TITLE = "Nårab - Norra Åsbo Renhållnings AB"
    DESCRIPTION = "Source script for narab.se"
    URL = "https://narab.se"
    COUNTRY = "se"
    # classify() maps each collection code to a canonical type via _CODE_TYPES;
    # mixed/ambiguous codes stay as preserved: labels (see the map's note).
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GLASS,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Residential - Villa": {"address": "Helsingborgsvägen 31", "kundNr": 25494},
        "Residential - Apartment": {"address": "Hallandsvägen 9", "kundNr": 13726},
        "Commercial": {"address": "Hallandsvägen 9", "kundNr": 33159},
    }

    PARAMS = (
        street_address(),
        customer_number(field="kundNr", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": "Enter your address. If more than one collection shares the "
        "address, also provide your customer number (kundNr). Fetch your "
        "calendar at narabtomningskalender.se and run narabKUNDNRData.value in "
        "the browser console to read it.",
    }

    def __init__(self, address: str, kundNr: int = 0):
        super().__init__(address=address, kundNr=kundNr)
        self._address = address
        self._kundNr = kundNr

    retrieve = LookupChainRetriever(
        steps=(
            Lookup(
                API_URL_FETCH_ADDRESS,
                params=_autocomplete_params,
                pick=_pick_address,
            ),
        ),
        url=API_URL_FETCH_COLLECTIONS,
        params=_calendar_params,
    )

    parse = HtmlCalendarGrid(
        table="#mainKalender table",
        header='td[colspan="7"]',
    )

    def classify(self, record: tuple) -> Collection | list[Collection] | None:
        collection_date, marker = record

        # The class is e.g. "MAT", "MAT-F" or "MAT-H" (moved/holiday markers);
        # the base code before the suffix identifies the waste type.
        base_code = marker.split("-")[0]
        label = _COLLECTION_LABELS.get(base_code)
        if label is None:
            return None

        waste_type = (
            _CODE_TYPES.get(base_code) or wt.resolve(label) or wt.preserved(label)
        )
        if isinstance(waste_type, list):
            return [Collection(date=collection_date, waste_type=t) for t in waste_type]
        return Collection(date=collection_date, waste_type=waste_type)
