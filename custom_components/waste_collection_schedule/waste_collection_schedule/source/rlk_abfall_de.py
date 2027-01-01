"""Rhein-Lahn-Kreis collection calendars by town and, where needed, street.

The provider's address directory is JSON embedded in a versioned script.
Resolve the address locally on each refresh so a route change follows the
street. Only the public calendar name goes into the download URL.
"""

import json
import re
from typing import ClassVar, final
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from waste_collection_schedule import field_terms
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.parsers import IcsParser
from waste_collection_schedule.retrievers import (
    Chain,
    Lookup,
    LookupChainRetriever,
    detached_source,
)
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://rlk-abfall.de/"
_Routes = dict[str, dict[str, str]]


def _slug(name: str) -> str:
    """Match the provider's calendar filenames, including German umlauts."""
    name = name.lower().translate(
        str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
    )
    return re.sub("[^a-z0-9]+", "-", name).strip("-")


def _script_url(response, **_) -> str:
    script = BeautifulSoup(response.text, "html.parser").select_one(
        "script#rlk-abfall-daten-js[src]"
    )
    if not script:
        raise ValueError("Missing Rhein-Lahn calendar data script")
    src = urljoin(_URL, str(script["src"]))
    if not src.startswith(_URL):
        raise ValueError("Unexpected Rhein-Lahn calendar script origin")
    return src


def _routes(response, *_, **__) -> _Routes:
    # Read the data assignment without evaluating the rest of the script.
    match = re.search(r"window\.__RLK_DATA__\s*=\s*", response.text)
    if not match:
        raise ValueError("Missing Rhein-Lahn address data")
    data, _end = json.JSONDecoder().raw_decode(response.text, match.end())
    calendars = {_slug(name) for name in data["orte"]}
    # An empty street selects the only calendar for a town without districts.
    routes: _Routes = {
        name: {"": _slug(name)}
        for name in data["orte"]
        if re.sub(r" \d+$", "", name) not in data["streets"]
    }

    for town, rows in data["streets"].items():
        # A street can point to another town or even a district there
        # (e.g. "friedrichssegen" or "bad-ems:2") instead of a local number.
        routes[town] = {}
        for street, target in rows:
            key = (
                _slug(f"{town} {target}")
                if isinstance(target, int)
                else target.replace(":", "-")
            )
            if key not in calendars:
                raise ValueError(f"Unknown Rhein-Lahn calendar: {key}")
            routes[town][street] = key
    if not routes:
        raise ValueError("Empty Rhein-Lahn address directory")
    return routes


def _calendar_url(
    _asset: str, routes: _Routes, *, municipality: str = "", street: str = "", **_
) -> str:
    if municipality not in routes:
        raise SourceArgumentNotFoundWithSuggestions(
            "municipality", municipality, sorted(routes)
        )
    streets = routes[municipality]
    street = street or ""
    if street not in streets:
        raise SourceArgumentNotFoundWithSuggestions("street", street, sorted(streets))
    return f"{_URL}kalender/{streets[street]}.ics"


_LOOKUPS = (
    Lookup(_URL, pick=_script_url, raise_for_status=True),
    Lookup(
        lambda asset, **_: asset, pick=_routes, raise_for_status=True, encoding="utf-8"
    ),
)


@final
class Source(BaseSource):
    TITLE = "Rhein-Lahn-Kreis Abfallwirtschaft"
    DESCRIPTION = (
        "Choose a town and, where needed, a street to find the collection calendar."
    )
    URL = _URL
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]
    HOWTO: ClassVar[dict] = {
        "de": (
            "Wähle deinen Ort und, falls nötig, deine Straße. Der Abfuhrbezirk wird automatisch ermittelt. "
            "Die Termine für das Schadstoffmobil stehen auf der Website des Kreises.\n\n"
            "Nur für bestehende ICS-Einträge: Ersetze die alte URL durch die Abo-Adresse unter "
            "„Kalender abonnieren“ auf https://rlk-abfall.de/ und setze "
            r"`regex` auf `^(.+?) \(.+\)$`, um den Ortszusatz zu entfernen."
        ),
        "en": (
            "Choose your town and, if prompted, your street. The collection district is determined automatically. "
            "The district lists mobile hazardous waste collection dates under Schadstoffmobil.\n\n"
            "For existing ICS entries only, replace the old URL with the subscription link under "
            "Kalender abonnieren at https://rlk-abfall.de/ and set "
            r"`regex` to `^(.+?) \(.+\)$` to remove the location suffix."
        ),
    }
    TEST_CASES: ClassVar[dict] = {
        "Aull": {"municipality": "Aull"},
        "Lahnstein": {"municipality": "Lahnstein", "street": "Am Kurpark"},
        "Lahnstein via Bad Ems": {
            "municipality": "Lahnstein",
            "street": "Hof Buchenberg",
        },
    }
    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY), ("street", field_terms.STREET)
        ),
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[str]:
        _, routes = Chain(*_LOOKUPS)(detached_source())
        if field == "municipality":
            return sorted(routes)
        streets = routes.get(selections.get("municipality", ""), {})
        return sorted(name for name in streets if name)

    retrieve = LookupChainRetriever(
        steps=_LOOKUPS, url=_calendar_url, raise_for_status=True
    )
    parse = IcsParser(regex=r"^(.+?) \(.+\)$", min_events=1)
    transform = ICSTransformer(
        type_value_map={
            "altpapier": wt.PAPER,
            "bioabfall": wt.ORGANIC,
            "restabfall": wt.GENERAL_WASTE,
            "gelbe tonne": wt.RECYCLABLES,
        }
    )
