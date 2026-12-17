"""RSAG Rhein-Sieg Abfallwirtschaftsgesellschaft (rsag.de).

A JSON id cascade feeding an ICS download: the city id narrows the street
list, the street id addresses the calendar, and the calendar path also carries
every waste-type id and the months wanted. Each level needs the one above it,
so the shared ``LookupChainRetriever`` runs the lookups in order and builds
the download URL from them, with the indices of the months that have a
calendar from ``activemonths``. Each lookup is a declared
``retrievers.Lookup``; the source only says which field holds the id.

The waste-type labels returned (e.g. "Restmülltonne 4-wö.",
"Bio-Container Regelabfuhr für Wohnanlagen") don't match the canonical
vocabulary exactly, so ``clean`` normalises each label to the short generic
term the legacy substring-matching ICON_MAP effectively grouped it under
(Restmüll / Biotonne / Papier / Wertstoff / Weihnachtsbaum) before mapping.
"""

from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, street
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.parsers import IcsParser
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever
from waste_collection_schedule.transformers import ICSTransformer

_API_BASE = "https://www.rsag.de/api"


def _normalise(s: str) -> str:
    """Lowercase and strip for fuzzy matching."""
    return s.strip().lower()


def _clean_type(label: str) -> str:
    """Group a verbose RSAG label under the short term it belongs to.

    Mirrors the legacy substring-matching ICON_MAP: the API returns labels
    like "Restmülltonne 4-wö." or "Bio-Container Regelabfuhr für
    Wohnanlagen" for what is, for icon/type purposes, plain Restmüll/Biotonne.
    """
    lower = label.lower()
    if "restmüll" in lower:
        return "Restmüll"
    if "bio" in lower:
        return "Biotonne"
    if "papier" in lower:
        return "Papier"
    if "wertstoff" in lower:
        return "Wertstoff"
    if "weihnachtsbaum" in lower:
        return "Weihnachtsbaum"
    return label


def _pick_id(entries: list[dict], wanted: str, id_key: str, argument: str) -> int:
    """Return the id of the entry whose ``name`` matches ``wanted``."""
    names = []
    for entry in entries:
        names.append(entry["name"])
        if _normalise(entry["name"]) == _normalise(wanted):
            return entry[id_key]
    raise SourceArgumentNotFoundWithSuggestions(argument, wanted, names)


def _all_waste_type_ids(response, *keys, **params) -> str:
    """Every waste-type id, comma-joined for the calendar path.

    Not a lookup against a user argument: the download URL has to name the
    types wanted, and the source asks for all of them.
    """
    return ",".join(str(entry["wastetype_id"]) for entry in response.json())


def _month_indices(response, *keys, **params) -> str:
    """The numeric indices of the months that have a calendar, comma-joined.

    The calendar path takes these ``index`` values from ``activemonths``, not
    ``YYYY-MM``: with ``YYYY-MM`` the API returns the current month only.
    """
    return ",".join(str(entry["index"]) for entry in response.json())


@final
class Source(BaseSource):
    TITLE = "RSAG Rhein-Sieg Abfallwirtschaftsgesellschaft"
    DESCRIPTION = "Source for RSAG waste collection in the Rhein-Sieg-Kreis, Germany."
    URL = "https://www.rsag.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Königswinter, Winzerstraße": {
            "city": "Königswinter",
            "street": "Winzerstraße",
        },
        "Siegburg, Annostraße": {
            "city": "Siegburg",
            "street": "Annostraße",
        },
    }

    HOWTO: ClassVar[dict] = {
        "en": (
            "Visit https://www.rsag.de/abfallkalender/abfuhrtermine and select "
            "your city and street. Use the exact city and street names shown "
            "in the form."
        ),
        "de": (
            "Besuchen Sie https://www.rsag.de/abfallkalender/abfuhrtermine und "
            "wählen Sie Ihren Ort und Ihre Straße. Verwenden Sie die genauen "
            "Namen wie in der Auswahlliste."
        ),
    }

    PARAMS = (
        city(field="city"),
        street(field="street"),
    )

    retrieve = LookupChainRetriever(
        steps=(
            Lookup(
                f"{_API_BASE}/city/all",
                pick=lambda response, city, **_: _pick_id(
                    response.json(), city, "city_id", "city"
                ),
            ),
            Lookup(
                lambda city_id, **_: f"{_API_BASE}/street/filter/{city_id}",
                pick=lambda response, city_id, street, **_: _pick_id(
                    response.json(), street, "street_id", "street"
                ),
            ),
            Lookup(f"{_API_BASE}/wastetype/all", pick=_all_waste_type_ids),
            Lookup(f"{_API_BASE}/pickup/activemonths", pick=_month_indices),
        ),
        url=lambda city_id, street_id, waste_type_ids, month_indices, **_: (
            f"{_API_BASE}/pickup/filter/{street_id}/{waste_type_ids}"
            f"/{month_indices}/ics"
        ),
        raise_for_status=True,
    )
    parse = IcsParser()
    transform = ICSTransformer(
        clean=_clean_type,
        type_value_map={"Wertstoff": wt.RECYCLABLES, "Weihnachtsbaum": wt.GARDEN_WASTE},
    )
