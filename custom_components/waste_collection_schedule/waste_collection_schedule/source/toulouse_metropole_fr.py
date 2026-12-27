import datetime
import math
import re
from collections.abc import Iterator
from itertools import pairwise
from typing import Any, ClassVar, Literal, final

from waste_collection_schedule import date_parsers, parsers, recurrence, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    alternatives,
    dropdown,
    location,
    street,
)
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFound,
)
from waste_collection_schedule.field_terms import GARDEN_WASTE_PLAN
from waste_collection_schedule.preprocessors import (
    Compose,
    Deduplicate,
    RecurrenceExpander,
    Schedule,
)
from waste_collection_schedule.transformers import ICSTransformer

_BASE = "https://data.toulouse-metropole.fr/api/explore/v2.1/catalog/datasets"
_STREET_DATASETS = (
    f"{_BASE}/dechets-collecte-des-ordures-menageres/records",
    f"{_BASE}/dechets-collecte-selective/records",
)
_GARDEN_DATASET = f"{_BASE}/dppd_collecte_dv/records"
_GARDEN_FLUX = "Déchets végétaux"
_GARDEN_NONE = "none"
_GARDEN_FREE = "free"
_GARDEN_PAID = "paid"
_GARDEN_PLANS = (_GARDEN_NONE, _GARDEN_FREE, _GARDEN_PAID)
_PAID_DAY = "forfait_payant_jours_collecte"
_PAID_BREAKS = "forfait_payant_sans_collecte"
_FREE_DATES = tuple(
    f"forfait_gratuit_{month}"
    for month in ("mars", "avril", "mai", "juin", "octobre", "novembre")
)
_PARSE_DATE = date_parsers.for_format("%d/%m/%Y")

# How many weeks ahead to generate dates
_WEEKS_AHEAD = 8

# The street datasets name the fortnightly rounds by their ISO-week parity in
# 2026. The rounds keep running every 14 days, so after the 53-week year 2026
# "semaine paire" falls on odd weeks (see the provider's 2027 calendars). These
# are the 2026 weeks each cycle is counted from.
_CYCLE_ANCHOR_WEEKS = {"even": 2, "odd": 3}

_WORD = re.compile(r"[^\W\d_]+")
_MAX_DISTANCE_M = 100
_TIE_DISTANCE_M = 1


def _week_pattern(text: str) -> tuple[set[int], Literal["even", "odd"] | None]:
    infobulle = text.strip().lower()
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


def _describe(record: dict, source: BaseSource | None = None) -> Iterator[Schedule]:
    excluded_weeks: set[int] = set()
    today = datetime.date.today()
    if _PAID_DAY in record:
        if source is None:
            raise ValueError("Describing a Toulouse garden schedule requires a source.")
        if source.params["garden_waste_plan"] == _GARDEN_FREE:
            for field in _FREE_DATES:
                if (value := record[field]) and (day := _PARSE_DATE(value)) >= today:
                    yield Schedule(_GARDEN_FLUX, day)
            return
        flux = _GARDEN_FLUX
        weekdays, parity = _week_pattern(record[_PAID_DAY])
        if not weekdays or parity is None:
            raise ValueError(
                f"Unexpected Toulouse garden schedule: {record[_PAID_DAY]!r}"
            )
        excluded_weeks = {
            int(week) for week in re.findall(r"\d+", record[_PAID_BREAKS] or "")
        }
    else:
        flux = (record.get("flux") or "").strip()
        if not flux:
            return
        weekdays, parity = _week_pattern(record.get("infobulle_pdi") or "")
        if parity is not None:
            for weekday in sorted(weekdays):
                anchor = datetime.date.fromisocalendar(
                    2026, _CYCLE_ANCHOR_WEEKS[parity], weekday + 1
                )
                # The first date is strictly after today, as for weekly rounds.
                (start,) = recurrence.recurring_from_anchor(
                    anchor,
                    recurrence.FORTNIGHTLY,
                    1,
                    after=today + datetime.timedelta(days=1),
                )
                yield Schedule(flux, start, recurrence.FORTNIGHTLY, _WEEKS_AHEAD // 2)
            return

    for weekday in sorted(weekdays):
        # Legacy behaviour: the first date is strictly after today.
        start = recurrence.next_weekday(
            weekday, on_or_after=today + datetime.timedelta(days=1)
        )
        yield Schedule(
            flux,
            start,
            recurrence.WEEKLY,
            _WEEKS_AHEAD,
            iso_week_parity=parity,
            exclude=[
                day
                for day in recurrence.recurring(start, recurrence.WEEKLY, _WEEKS_AHEAD)
                if day.isocalendar().week in excluded_weeks
            ]
            if excluded_weeks
            else (),
        )


def _request_params(
    url: str,
    context: Any,
    location: dict[str, float] | None,
    street_name: str | None,
    **_: Any,
) -> dict[str, str | int]:
    if location is None:
        assert street_name is not None  # The source requires one of the two inputs.
        return {
            "refine": f'libelle_voie:"{street_name.strip()}"',
            "limit": 20,
            "select": "libelle_voie,infobulle_pdi,flux",
        }
    point = f"geom'POINT({location['longitude']} {location['latitude']})'"
    if url == _GARDEN_DATASET:
        return {
            "where": f"intersects(geo_shape,{point})",
            "limit": 100,
            "select": ",".join((_PAID_DAY, _PAID_BREAKS, *_FREE_DATES)),
        }
    return {
        "where": f"within_distance(geo_shape,{point},{_MAX_DISTANCE_M}m)",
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


def _dataset_targets(source: BaseSource, _context: Any) -> tuple[str, ...]:
    plan = source.params["garden_waste_plan"]
    if plan not in _GARDEN_PLANS:
        raise SourceArgumentNotFound(
            "garden_waste_plan", plan, f"Choose one of: {', '.join(_GARDEN_PLANS)}."
        )
    if source.params["location"] is not None and plan != _GARDEN_NONE:
        return (*_STREET_DATASETS, _GARDEN_DATASET)
    return _STREET_DATASETS


def _select_collection_records(
    records: list[dict], source: BaseSource | None = None
) -> list[dict]:
    if source is None:
        raise ValueError("Selecting Toulouse collection records requires a source.")
    point = source.params["location"]
    if point is None:
        return records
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
    garden_sectors = []
    for record in records:
        if _PAID_DAY in record:
            garden_sectors.append(record)
            continue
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
        schedule = _week_pattern(nearest_record.get("infobulle_pdi") or "")
        if any(
            distance <= nearest_distance + _TIE_DISTANCE_M
            and _week_pattern(record.get("infobulle_pdi") or "") != schedule
            for distance, record in candidates
        ):
            raise SourceArgumentException(
                "location",
                "Nearby street sections have different schedules. Move the pin away "
                "from the junction, onto the section served by your collection.",
            )
        selected.append(nearest_record)
    if garden_sectors:
        paid = source.params["garden_waste_plan"] == _GARDEN_PAID
        fields = (_PAID_DAY, _PAID_BREAKS) if paid else _FREE_DATES
        if (
            len({tuple(record[field] for field in fields) for record in garden_sectors})
            > 1
        ):
            raise SourceArgumentException(
                "location",
                "Garden waste sectors have different schedules here. Move the pin "
                "inside your collection sector.",
            )
        selected.append(garden_sectors[0])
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
        "Colomiers - Avenue Henri Guillaumet": {
            "location": {"latitude": 43.6412493, "longitude": 1.3121885},
        },
        "Toulouse - Rue de la Paix": {
            "location": {"latitude": 43.6137155, "longitude": 1.43598},
        },
        "Chemin Vié (bi-weekly CS)": {
            "location": {"latitude": 43.736225, "longitude": 1.36786},
        },
        "Route de Fonbeauzard": {
            "location": {"latitude": 43.6879185, "longitude": 1.4366126},
        },
        "Toulouse - Rue Sainte-Thérèse": {
            "location": {"latitude": 43.6073181, "longitude": 1.4224087},
        },
        "Toulouse - Rue des Lois": {
            "location": {"latitude": 43.6062762, "longitude": 1.4408928},
        },
    }

    PARAMS = (
        alternatives([location()], [street(field="street_name")]),
        dropdown(
            "garden_waste_plan",
            list(_GARDEN_PLANS),
            label=GARDEN_WASTE_PLAN,
            default=_GARDEN_FREE,
            translation_key="collection_plan",
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose one method: select a point on the map (recommended) or enter a street name. "
            "Place the pin where your bins are collected, within 100 m of a collection street. "
            "Use the map to distinguish streets with the same name or different collection sections. "
            "In YAML, use `location` with numeric `latitude` and `longitude`, or use `street_name` instead. "
            "Street-name lookup only provides household waste and recycling dates. "
            "With a map point, garden waste dates are included for the free plan by default. "
            "Select 'No collection' to skip this calendar or 'Paid collection' if subscribed. "
            "In YAML, use `garden_waste_plan: none`, `free`, or `paid`."
        ),
        "fr": (
            "Choisissez une seule méthode : sélectionnez un point sur la carte (recommandé) ou saisissez un nom de rue. "
            "Placez le repère à l'endroit où vos bacs sont collectés, à moins de 100 m d'une voie collectée. "
            "Utilisez la carte pour distinguer les rues de même nom ou les différents tronçons de collecte. "
            "En YAML, utilisez `location` avec `latitude` et `longitude` en nombres, ou utilisez `street_name` à la place. "
            "La recherche par nom de rue ne fournit que les dates des ordures ménagères et de la collecte sélective. "
            "Avec un point sur la carte, le calendrier des déchets végétaux utilise le forfait gratuit par défaut. "
            "Sélectionnez « Pas de collecte » pour ne pas afficher ce calendrier, "
            "ou « Collecte payante » si vous y êtes abonné. "
            "En YAML, utilisez `garden_waste_plan: none`, `free` ou `paid`."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        targets=_dataset_targets,
        fetch=retrievers.Request(
            lambda url, context, **_: url,
            params=_request_params,
        ),
    )
    parse = parsers.EachResponse(_read_records)
    preprocess = Compose(
        _select_collection_records, RecurrenceExpander(_describe), Deduplicate()
    )
    transform = ICSTransformer(
        type_value_map={
            "Ordure ménagère": wt.GENERAL_WASTE,
            "Collecte sélective": wt.RECYCLABLES,
            _GARDEN_FLUX: wt.GARDEN_WASTE,
        }
    )
    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]
