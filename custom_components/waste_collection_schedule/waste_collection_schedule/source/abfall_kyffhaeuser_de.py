import re
from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://abfall-kyffhaeuser.de"
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
# The calendar widget carries every collection area in its data-config attribute.
_ROUTES = parsers.AttributeJsonParser("[data-config]", "data-config", "routes")


def _normalize(value: str) -> str:
    """Compare place names regardless of case, umlauts, dashes and spacing."""
    return re.sub(r"[^a-z0-9]", "", value.lower().translate(_UMLAUTS))


def _full_label(route: dict) -> str:
    return f"{route['label']} {route.get('description') or ''}".strip()


def _route_slug(response, *, city: str) -> str:
    """Pick the collection area matching the configured place name.

    A place matches by its name ("Greußen"), its label with the municipality
    ("Greußen – Greußen") or its slug. A trailing remark in brackets, as the old
    site carried in some names, is dropped when the full value matches nothing.
    """
    routes = _ROUTES(response)
    for wanted in (city, city.split("(")[0]):
        target = _normalize(wanted)
        matches = [
            route
            for route in routes
            if target
            in {
                _normalize(value)
                for value in (
                    route["slug"],
                    route["name"],
                    route["label"],
                    _full_label(route),
                )
            }
        ]
        if matches:
            break
    if len(matches) == 1:
        return matches[0]["slug"]

    # Several places of that name, or none: offer the labels, which are unique.
    target = _normalize(city.split("(")[0])
    candidates = matches or [
        route for route in routes if target in _normalize(route["label"])
    ]
    raise SourceArgumentNotFoundWithSuggestions(
        "city", city, sorted(_full_label(route) for route in candidates or routes)
    )


@final
class Source(BaseSource):
    TITLE = "Abfallwirtschaft Kyffhäuserkreis"
    DESCRIPTION = (
        "Source for Abfallwirtschaft Kyffhäuserkreis, covering waste collection "
        "schedules for towns and villages within the Kyffhäuserkreis district, "
        "Thuringia, Germany."
    )
    URL = _BASE_URL
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Ebeleben (single schedule)": {"city": "Ebeleben"},
        "Bad Frankenhausen - Tour 1": {"city": "Bad Frankenhausen - Tour 1"},
        "Sondershausen - Tour 3": {"city": "Sondershausen - Tour 3"},
        "Greußen": {"city": "Greußen"},
    }

    PARAMS = (city(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Visit https://abfall-kyffhaeuser.de/abfuhrkalender/, search for your "
            "place and use the name shown there as the 'city' argument. Larger "
            "towns (Artern, Bad Frankenhausen, Sondershausen) are split into "
            "several collection tours, e.g. 'Sondershausen Tour 3' - check your "
            "waste collection notice or ask the Kyffhäuserkreis waste department "
            "which tour serves your street. If a name exists more than once or "
            "is unknown, the error message lists the values you can use, e.g. "
            "'Ortsteile SDH – Oberspier'."
        ),
        "de": (
            "Besuchen Sie https://abfall-kyffhaeuser.de/abfuhrkalender/, suchen Sie "
            "Ihren Ort und verwenden Sie den dort angezeigten Namen als "
            "'city'-Parameter. Größere Orte (Artern, Bad Frankenhausen, "
            "Sondershausen) sind in mehrere Abfuhrtouren aufgeteilt, z. B. "
            "'Sondershausen Tour 3' - bitte prüfen Sie Ihren "
            "Abfuhrkalender/-bescheid oder fragen Sie bei der Abfallwirtschaft "
            "Kyffhäuserkreis nach, welche Tour für Ihre Straße zuständig ist. Bei "
            "mehrfach vorkommenden oder unbekannten Namen listet die Fehlermeldung "
            "die möglichen Werte auf, z. B. 'Ortsteile SDH – Oberspier'."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    retrieve = retrievers.LookupChainRetriever(
        steps=(retrievers.Lookup(f"{_BASE_URL}/abfuhrkalender/", pick=_route_slug),),
        url=f"{_BASE_URL}/",
        params=lambda route, **_: {"abfallkalender_ics": route},
        raise_for_status=True,
    )
    parse = parsers.IcsParser()
    transform = ICSTransformer(
        type_value_map={
            "Restmüll": wt.GENERAL_WASTE,
            "Biotonne": wt.ORGANIC,
            "Blaue Tonne": wt.PAPER,
            "Gelbe Tonne": wt.RECYCLABLES,
            "Gelber RC": wt.RECYCLABLES,
        },
    )
