"""Abfall-Apps by Softwareentwicklung Roth (Donnersbergkreis, Landkreis Kaiserslautern).

The apps read a small JSON interface: a list of towns per district, where each
town links either straight to its calendar or to a list of streets that do.
The source walks those links (district, town, optional street) and reads the
calendar, a flat list of ``{datum, muellart_id, info}`` records.

The developer agreed to this use of the interface and asked for at most one
request a week, since the schedules rarely change during a year. The year in
the path changes with app releases while the older paths stay valid.
"""

from typing import Any, ClassVar, NotRequired, TypedDict, final

from waste_collection_schedule import date_parsers, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, street, text_field
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.field_terms import COUNTY
from waste_collection_schedule.regions import region
from waste_collection_schedule.response_shape import ResponseShapeError
from waste_collection_schedule.retrievers import Lookup, LookupChainRetriever
from waste_collection_schedule.transformers import JsonTransformer

API_URL = "https://abfallapp.softwareentwicklung-roth.de"
API_YEAR = "2026"
DISTRICTS = ("KIB", "KL")
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "hacs_waste_collection_schedule (softwareentwicklung_roth_de)",
}


class _Info(TypedDict):
    de: str


class _Termin(TypedDict):
    datum: str
    muellart_id: str
    info: NotRequired[_Info]


def _href(entry: dict, link: str) -> str | None:
    return entry.get("_links", {}).get(link, {}).get("href")


def _link(entry: dict, link: str) -> str:
    """The href of a link the response is expected to carry."""
    href = _href(entry, link)
    if href is None:
        raise ResponseShapeError(
            "softwareentwicklung_roth_de", f"{entry.get('name')!r} has no {link!r} link"
        )
    return href


def _same(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def _find(entries: Any, argument: str, value: str) -> dict:
    for entry in entries:
        if _same(entry.get("name", ""), value):
            return entry
    raise SourceArgumentNotFoundWithSuggestions(
        argument, value, [e["name"] for e in entries if e.get("name")]
    )


def _pick_town(response, landkreis: str, ort: str, **_) -> dict:
    """Read the district's town list and return the configured town."""
    if response.status_code != 200:
        raise SourceArgumentNotFoundWithSuggestions("landkreis", landkreis, DISTRICTS)
    return _find(response.json(), "ort", ort)


def _pick_street(response, town: dict, strasse: str | None = None, **_) -> dict:
    """Read the town's street list and return the configured street."""
    streets = response.json()
    if not strasse:
        raise SourceArgumentRequiredWithSuggestions(
            "strasse",
            f"{town['name']} is split into streets",
            [s["name"] for s in streets if s.get("name")],
        )
    return _find(streets, "strasse", strasse)


def _info(record: dict) -> str | None:
    return record.get("info", {}).get("de")


@final
class Source(BaseSource):
    TITLE = "Abfall-App (Softwareentwicklung Roth)"
    DESCRIPTION = "Source for the Abfall-Apps by Softwareentwicklung Roth (Donnersbergkreis, Landkreis Kaiserslautern)."
    URL = API_URL
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Till890"]
    RAISE_ON_EMPTY = True

    REGIONS = (
        region("Donnersbergkreis", url="https://www.donnersberg.de", landkreis="KIB"),
        region(
            "Landkreis Kaiserslautern",
            url="https://www.kaiserslautern-kreis.de",
            landkreis="KL",
        ),
    )

    TEST_CASES: ClassVar[dict] = {
        "Donnersbergkreis, Stetten": {"landkreis": "KIB", "ort": "Stetten"},
        "Donnersbergkreis, Albisheim": {"landkreis": "KIB", "ort": "Albisheim"},
        "Donnersbergkreis, Kirchheimbolanden, Alte B 40": {
            "landkreis": "KIB",
            "ort": "Kirchheimbolanden",
            "strasse": "Alte B 40",
        },
        "Landkreis Kaiserslautern, Baalborn, Bergstrasse": {
            "landkreis": "KL",
            "ort": "Baalborn",
            "strasse": "Bergstraße",
        },
    }

    PARAMS = (
        text_field("landkreis", term=COUNTY, coerce=lambda v: str(v).strip().upper()),
        city(field="ort"),
        street(field="strasse", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Use `KIB` for Donnersbergkreis or `KL` for Landkreis Kaiserslautern, "
            "and the town as listed in the Abfall-App. Towns that the app splits "
            "into streets also need the street. The provider asks to be queried "
            "at most once a week, so please set the fetch interval to 7 days."
        ),
        "de": (
            "`KIB` für den Donnersbergkreis oder `KL` für den Landkreis "
            "Kaiserslautern, dazu der Ort wie in der Abfall-App. Orte, die die App "
            "nach Straßen aufteilt, brauchen zusätzlich die Straße. Der Anbieter "
            "bittet, höchstens einmal pro Woche abzufragen; bitte das "
            "Abrufintervall auf 7 Tage setzen."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    retrieve = LookupChainRetriever(
        steps=(
            Lookup(
                lambda landkreis, **_: f"{API_URL}/{API_YEAR}/{landkreis}/",
                headers=HEADERS,
                raise_for_status=False,
                pick=_pick_town,
            ),
            Lookup(
                lambda town, **_: _link(town, "strassen"),
                when=lambda town, **_: _href(town, "strassen") is not None,
                headers=HEADERS,
                pick=_pick_street,
            ),
        ),
        url=lambda town, lane, **_: _link(lane or town, "muellkalender"),
        headers=HEADERS,
        raise_for_status=True,
    )
    parse = parsers.JsonParser(shape=list[_Termin])
    transform = JsonTransformer(
        date_key="datum",
        type_key="muellart_id",
        description_key=_info,
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={
            "Restabfall": wt.GENERAL_WASTE,
            "Restmuell": wt.GENERAL_WASTE,
            "Bioabfall": wt.ORGANIC,
            "Biomuell": wt.ORGANIC,
            "Papier": wt.PAPER,
            "GelberSack": wt.RECYCLABLES,
            "GelbeTonne": wt.RECYCLABLES,
        },
    )
