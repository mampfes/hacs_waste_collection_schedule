import datetime
import math
import re
from itertools import pairwise
from typing import Any, ClassVar, Literal, final

from waste_collection_schedule import parsers, recurrence, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import location
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.preprocessors import (
    Compose,
    Deduplicate,
    RecurrenceExpander,
    Schedule,
)
from waste_collection_schedule.transformers import ICSTransformer

# Opendatasoft API v2.1: one dataset per flux (household waste, selective collection).
_BASE = "https://data.toulouse-metropole.fr/api/explore/v2.1/catalog/datasets"
_DATASETS = (
    f"{_BASE}/dechets-collecte-des-ordures-menageres/records",
    f"{_BASE}/dechets-collecte-selective/records",
)

# How many weeks ahead to generate dates
_WEEKS_AHEAD = 8

_WORD = re.compile(r"[^\W\d_]+")
_MAX_DISTANCE_M = 100
_TIE_DISTANCE_M = 1


def _week_pattern(record: dict) -> tuple[set[int], Literal["even", "odd"] | None]:
    infobulle = (record.get("infobulle_pdi") or "").strip().lower()
    if "7 jours / 7" in infobulle:
        weekdays = set(range(7))
    else:
        weekdays = {
            wd
            for word in _WORD.findall(infobulle)
            if (wd := recurrence.weekday(word)) is not None
        }

    parity: Literal["even", "odd"] | None = None
    if "semaine impaire" in infobulle:
        parity = "odd"
    elif "semaine paire" in infobulle:
        parity = "even"
    return weekdays, parity


def _describe(record: dict, source=None):
    flux = (record.get("flux") or "").strip()
    if not flux:
        return
    weekdays, parity = _week_pattern(record)
    for weekday in sorted(weekdays):
        # Legacy behaviour: the first date is strictly after today.
        start = recurrence.next_weekday(
            weekday, on_or_after=datetime.date.today() + datetime.timedelta(days=1)
        )
        yield Schedule(
            flux,
            start,
            recurrence.WEEKLY,
            _WEEKS_AHEAD,
            iso_week_parity=parity,
        )


def _request_params(
    url: str,
    context: Any,
    location: dict[str, float] | None,
    street_name: str | None = None,
    **_: Any,
) -> dict[str, str | int]:
    if location is None and street_name:
        return {
            "refine": f'libelle_voie:"{street_name.strip()}"',
            "limit": 20,
            "select": "libelle_voie,infobulle_pdi,flux",
        }
    if location is None:
        raise SourceArgumentException("location", "Select your collection point.")
    return {
        "where": (
            f"within_distance(geo_shape,geom'POINT("
            f"{location['longitude']} {location['latitude']})',{_MAX_DISTANCE_M}m)"
        ),
        "limit": 100,
        "select": "libelle_voie,geo_shape,infobulle_pdi,flux",
    }


def _read_records(response, source: BaseSource | None = None) -> list[dict]:
    return parsers.JsonParser("results")(response, source)


def _distance_to_street(latitude: float, longitude: float, geometry: dict) -> float:
    geometry_type = geometry["type"]
    if geometry_type == "LineString":
        lines = [geometry["coordinates"]]
    elif geometry_type == "MultiLineString":
        lines = geometry["coordinates"]
    else:
        raise ValueError(f"Unexpected Toulouse street geometry: {geometry_type}")

    # Project onto a local plane in metres, then measure to each line segment,
    # not just to its vertices or the record's representative point.
    metres_per_degree = 111_195
    longitude_scale = metres_per_degree * math.cos(math.radians(latitude))
    best = math.inf
    for line in lines:
        points = (
            ((lon - longitude) * longitude_scale, (lat - latitude) * metres_per_degree)
            for lon, lat, *_ in line
        )
        for (x1, y1), (x2, y2) in pairwise(points):
            dx, dy = x2 - x1, y2 - y1
            length_squared = dx * dx + dy * dy
            fraction = (
                max(0.0, min(1.0, -(x1 * dx + y1 * dy) / length_squared))
                if length_squared
                else 0.0
            )
            best = min(best, math.hypot(x1 + fraction * dx, y1 + fraction * dy))
    return best


def _select_street_section(
    records: list[dict], source: BaseSource | None = None
) -> list[dict]:
    if source is None:
        raise ValueError("Selecting a Toulouse street section requires a source.")
    point = source.params.get("location")
    if point is None:
        # Keep older YAML configurations and saved street-name arguments valid.
        if source.params.get("street_name"):
            return records
        raise SourceArgumentException("location", "Select your collection point.")
    if not records:
        raise SourceArgumentException(
            "location", "No collection street was found nearby."
        )
    latitude = point.get("latitude") if isinstance(point, dict) else None
    longitude = point.get("longitude") if isinstance(point, dict) else None
    if (
        not isinstance(latitude, (int, float))
        or not isinstance(longitude, (int, float))
        or isinstance(latitude, bool)
        or isinstance(longitude, bool)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        raise SourceArgumentException(
            "location", "Choose a point with a valid latitude and longitude."
        )

    nearby: dict[str, list[tuple[float, dict]]] = {}
    for record in records:
        if not record["geo_shape"] or not record["flux"]:
            continue
        distance = _distance_to_street(
            latitude, longitude, record["geo_shape"]["geometry"]
        )
        if distance <= _MAX_DISTANCE_M:
            nearby.setdefault(record["flux"], []).append((distance, record))
    if not nearby:
        raise SourceArgumentException(
            "location", "Place the pin within 100 m of a collection street."
        )

    selected = []
    for candidates in nearby.values():
        nearest_distance, nearest_record = min(candidates, key=lambda item: item[0])
        schedule = _week_pattern(nearest_record)
        if any(
            distance <= nearest_distance + _TIE_DISTANCE_M
            and _week_pattern(record) != schedule
            for distance, record in candidates
        ):
            raise SourceArgumentException(
                "location",
                "Nearby street sections have different schedules. Move the pin away "
                "from the junction, onto the section served by your collection.",
            )
        selected.append(nearest_record)
    return selected


@final
class Source(BaseSource):
    TITLE = "Toulouse Métropole"
    DESCRIPTION = (
        "Source pour la collecte des déchets de Toulouse Métropole (37 communes)."
    )
    URL = "https://data.toulouse-metropole.fr"
    COUNTRY = "fr"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@fangedhex"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        # Single-day OM (Lundi + Mardi) + bi-weekly CS (Mercredi semaine paire)
        "Colomiers - Avenue Henri Guillaumet": {
            "street_name": "Avenue Henri Guillaumet",
        },
        # Multi-day OM "Le lundi, mercredi et vendredi" + single-day OM "Jeudi" + CS "Jeudi"
        "Toulouse - Rue de la Paix": {
            "street_name": "Rue de la Paix",
        },
        # Bi-weekly CS "Mercredi semaine paire" (even ISO weeks)
        "Chemin Vié (bi-weekly CS)": {
            "street_name": "Chemin Vié",
        },
        # Single-day OM "Vendredi" + single-day OM "Lundi" + bi-weekly CS "Jeudi semaine impaire"
        "Route de Fonbeauzard": {
            "street_name": "Route de Fonbeauzard",
        },
        # 3-day multi-day OM "Le lundi, mercredi et vendredi" + CS "Jeudi"
        "Toulouse - Rue Sainte-Thérèse": {
            "street_name": "Rue Sainte-Thérèse",
        },
        # Daily OM "7 jours / 7" (every day of the week)
        "Toulouse - Rue des Lois": {
            "street_name": "Rue des Lois",
        },
    }

    PARAMS = (location(optional=True),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Find your address on the map or place the pin where your bins are collected. "
            "The street and collection section are identified from the selected point. "
            "The point must be within 100 m of a collection street."
        ),
        "fr": (
            "Recherchez votre adresse sur la carte ou placez le repère à l'endroit "
            "où vos bacs sont collectés. La voie et le tronçon sont identifiés "
            "à partir du point choisi, qui doit se trouver à moins de 100 m d'une voie collectée."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        targets=lambda source, context: _DATASETS,
        fetch=retrievers.Request(
            lambda url, context, **_: url,
            params=_request_params,
        ),
    )
    parse = parsers.EachResponse(_read_records)
    preprocess = Compose(
        _select_street_section, RecurrenceExpander(_describe), Deduplicate()
    )
    transform = ICSTransformer(
        type_value_map={
            "Ordure ménagère": wt.GENERAL_WASTE,
            "Collecte sélective": wt.RECYCLABLES,
        }
    )
    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]
