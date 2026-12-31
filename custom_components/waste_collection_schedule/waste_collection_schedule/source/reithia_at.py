"""Waste collection calendar for Reith im Alpbachtal, Austria."""

import re
from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street
from waste_collection_schedule.service.RiSKommunalAT import (
    RiSKommunalParser,
    RiSKommunalRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.reithia.at"
_MENUONR = 225404380
_SELECTION_URL = f"{_BASE_URL}/system/web/kalender.aspx?menuonr={_MENUONR}"


def _clean_type(label: str) -> str:
    """Strip cadence, district or location suffixes from waste labels."""
    label = label.strip()
    match = re.match(
        r"^(Biomüll|Problemstoffsammlung|Restmüll)\b", label, re.IGNORECASE
    )
    if match:
        return match.group(1)
    return label


@final
class Source(BaseSource):
    TITLE = "Reith im Alpbachtal"
    DESCRIPTION = "Waste collection schedule for Reith im Alpbachtal, Austria."
    URL = _BASE_URL
    COUNTRY = "at"
    RAISE_ON_EMPTY = True
    # A few addresses (e.g. Reither Anger (Hygna) 41) are assigned both the
    # municipality-wide and the district "Restmüll" calendars, which list the
    # same dates and would otherwise show up as duplicate entries.
    IGNORE_DUPLICATES_DEFAULT = True
    SOURCE_CODEOWNERS: ClassVar[list] = ["@reitermarkus"]

    TEST_CASES: ClassVar[dict] = {
        "Dorf 1": {
            "strasse": "Dorf",
            "hausnummer": "1",
        },
    }

    PARAMS = (
        street("strasse"),
        house_number("hausnummer"),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.HAZARDOUS,
        wt.ORGANIC,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street and house number as they appear in the "
            "Reith im Alpbachtal waste calendar."
        ),
        "de": (
            "Gib Straße und Hausnummer so ein, wie sie im Müllkalender von "
            "Reith im Alpbachtal stehen."
        ),
    }

    retrieve = RiSKommunalRetriever(
        base_url=_BASE_URL,
        query_params={
            "sprache": "1",
            "menuonr": str(_MENUONR),
        },
        strasse_param="strasse",
        hausnummer_param="hausnummer",
        selection_url=_SELECTION_URL,
    )
    parse = RiSKommunalParser()
    transform = ICSTransformer(
        clean=_clean_type,
        type_value_map={
            "Biomüll": wt.ORGANIC,
            "Problemstoffsammlung": wt.HAZARDOUS,
            "Restmüll": wt.GENERAL_WASTE,
        },
    )
