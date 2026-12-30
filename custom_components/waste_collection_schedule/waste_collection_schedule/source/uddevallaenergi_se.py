import re
from typing import ClassVar, final

from waste_collection_schedule import parsers, preprocessors
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever
from waste_collection_schedule.transformers import JsonTransformer

_API = "https://sign.uddevallaenergi.se/sophamtning"
# The provider's (Swedish) name for the street field and endpoint.
_STREET = "adress"  # codespell:ignore

# Labels carry the bin volume in front, e.g. "370 l kärl 2".
_SIZE_PREFIX = re.compile(r"^\s*\d+\s*l\s+", re.IGNORECASE)


def _full_address(hit) -> str:
    """The address as the provider's search box shows it: "Street 1, Town"."""
    return f"{hit[_STREET].strip()}, {hit['postort'].strip()}"


def _address_hit(response, *, address: str, **_) -> dict:
    """The search hit whose "street, town" equals the configured address."""
    hits = response.json()
    wanted = address.strip().casefold()
    for hit in hits:
        if _full_address(hit).casefold() == wanted:
            return hit
    raise SourceArgumentNotFoundWithSuggestions(
        "address", address, [_full_address(hit) for hit in hits]
    )


def _note(record) -> str | None:
    """Name the round where the provider adds a remark to a date.

    A normal pickup's label only repeats the date; ``None`` leaves the raw round
    name as the description. A remark ("Kund beställer själv, ...") would
    replace that name, so it is prefixed with it.
    """
    name, entry = record
    label = entry.get("label")
    return f"{name}: {label}" if label and label != entry["date"] else None


@final
class Source(BaseSource):
    TITLE = "Uddevalla Energi"
    DESCRIPTION = "Source for Uddevalla Energi waste collection schedules."
    URL = "https://www.uddevallaenergi.se/privat/sophamtning.html"
    COUNTRY = "se"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.OTHER]

    TEST_CASES: ClassVar[dict] = {
        "Fjällvägen 11, Ljungskile": {"address": "Fjällvägen 11, Ljungskile"},
    }

    PARAMS = (street_address("address"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Search for your address on the Uddevalla Energi waste collection "
            "webpage and enter it exactly as shown, including the town, e.g. "
            "`Fjällvägen 11, Ljungskile`."
        ),
    }

    # The search only matches on the street part; the schedule also wants the
    # town and postal code, which the matching hit supplies.
    retrieve = LookupChainRetriever(
        steps=(
            Lookup(
                f"{_API}/{_STREET}.php",
                params=lambda address, **_: {_STREET: address.split(",")[0].strip()},
                pick=_address_hit,
                raise_for_status=True,
            ),
        ),
        url=f"{_API}/bfus.php",
        params=lambda hit, **_: {
            _STREET: hit[_STREET],
            "stad": hit["postort"],
            "postnummer": hit["postnr"],
        },
        raise_for_status=True,
    )
    parse = parsers.JsonParser()
    # The schedule is {"370 l kärl 1": [{"date": ..., "label": ...}], ...}.
    preprocess = preprocessors.FlattenGroups(with_key=True)
    # "Kärl 1" / "Kärl 2" are the two compartment bins of a multi-compartment
    # container; their contents are not published, so they stay OTHER with the
    # raw label kept as the description. "BDT" (greywater) and "Sluten tank"
    # (holding tank) are sewage emptyings with estimated dates.
    transform = JsonTransformer(
        date_key=lambda record: record[1]["date"],
        type_key=lambda record: record[0],
        description_key=_note,
        clean=lambda label: _SIZE_PREFIX.sub("", label),
        carry_raw_label=True,
        type_value_map={
            "kärl 1": wt.OTHER,
            "kärl 2": wt.OTHER,
            "bdt": wt.OTHER,
            "sluten tank": wt.OTHER,
        },
    )
