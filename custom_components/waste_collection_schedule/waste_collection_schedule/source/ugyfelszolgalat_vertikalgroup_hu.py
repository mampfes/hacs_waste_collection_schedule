"""Waste calendar of ugyfelszolgalat-vertikalgroup.hu (Hungary).

The waste calendar at https://ugyfelszolgalat-vertikalgroup.hu/hulladeknaptar
reads one JSON file per year, ``data-<year>.json``, holding every town:

* ``towns``: ``n`` is the name; ``s`` the index of the town's schedule, or ``u``
  its streets as ``[name, [schedule index, ...]]``. A street with several
  schedules is split between districts, and the user has to pick one.
* ``sch``: the schedules; ``k`` is the district name (empty for a town without
  districts), ``d`` the dates per waste type as month * 100 + day (106 is
  6 January).

A year that is not published answers 404. The first one published is 2027, so
either of this year and next year may be missing, but not both.
"""

import datetime
from collections.abc import Iterator
from typing import Any, ClassVar, NotRequired, TypedDict, final

from waste_collection_schedule import date_parsers, field_terms, lookups, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import (
    Localized,
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.retrievers import (
    Chain,
    FanOutRetriever,
    Lookup,
    Response,
    detached_source,
)
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import RowTransformer


class Town(TypedDict):
    n: str
    s: NotRequired[int]
    u: NotRequired[list[list[Any]]]


class Schedule(TypedDict):
    k: str
    d: dict[str, list[int]]


class Calendar(TypedDict):
    year: int
    towns: list[Town]
    sch: list[Schedule]


def _calendar_url(offset: int) -> str:
    year = datetime.date.today().year + offset
    return (
        "https://ugyfelszolgalat-vertikalgroup.hu"
        f"/media/hulladeknaptar/data-{year}.json"
    )


def _published(response: Response, *_: Any, **__: Any) -> Response | None:
    """The response, or None for a year that is not published."""
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response


_CALENDARS = Chain(
    Lookup(lambda *_, **__: _calendar_url(0), pick=_published, raise_for_status=False),
    Lookup(lambda *_, **__: _calendar_url(1), pick=_published, raise_for_status=False),
)
_PARSE_CALENDAR = parsers.JsonParser(shape=Calendar)


def _available(calendars: tuple[Response | None, ...]) -> list[Response]:
    available = [response for response in calendars if response is not None]
    if not available:
        raise ValueError("no waste calendar published for this year or next year")
    return available


def _find_town(calendar: Calendar, municipality: Any) -> Town:
    towns = {town["n"]: town for town in calendar["towns"]}
    if not municipality:
        raise SourceArgumentRequiredWithSuggestions(
            "municipality", "select your town", sorted(towns)
        )
    return lookups.resolve(
        towns,
        municipality,
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _streets(town: Town) -> dict[str, list[int]]:
    """Schedule indexes per street.

    Spellings that differ only in case or punctuation are one street: Gödöllő
    lists "Erzsébet Királyné körút" and "Erzsébet királyné körút", each with
    another district.
    """
    names: dict[str, str] = {}
    streets: dict[str, list[int]] = {}
    for name, indexes in town.get("u", []):
        merged = streets.setdefault(
            names.setdefault(lookups.normalize_loose(name), name), []
        )
        merged.extend(index for index in indexes if index not in merged)
    return streets


def _districts(calendar: Calendar, town: Town, street: Any) -> dict[str, Schedule]:
    """The schedules that apply to an address, by district name."""
    if "s" in town:
        indexes = [town["s"]]
    else:
        streets = _streets(town)
        if not street:
            raise SourceArgumentRequiredWithSuggestions(
                "street",
                Localized(
                    f"the schedule of {town['n']} depends on it",
                    hu="A gyűjtési napok utcánként eltérnek.",
                ),
                sorted(streets),
            )
        indexes = lookups.resolve(
            streets, street, argument="street", normalize=lookups.normalize_loose
        )
    schedules = [calendar["sch"][index] for index in indexes]
    return {schedule["k"]: schedule for schedule in schedules}


def _collections(calendar: Calendar, source: BaseSource) -> Iterator[tuple[str, str]]:
    """The configured address's collections, as (yyyymmdd, waste type) rows."""
    town = _find_town(calendar, source.params["municipality"])
    districts = _districts(calendar, town, source.params["street"])
    district = source.params["district"]
    if len(districts) == 1:
        [schedule] = districts.values()
    elif not district:
        raise SourceArgAmbiguousWithSuggestions("district", district, sorted(districts))
    else:
        schedule = lookups.resolve(
            districts, district, argument="district", normalize=lookups.normalize_loose
        )
    for waste_type, days in schedule["d"].items():
        for day in days:
            yield f"{calendar['year']}{day:04d}", waste_type


@final
class Source(BaseSource):
    TITLE = "VERTIKAL Group"  # codespell:ignore vertikal
    DESCRIPTION = (
        "Source for VERTIKAL Group waste collection in Gödöllő, Vác, Veresegyház, "  # codespell:ignore vertikal
        "Törökbálint, Őrbottyán and surrounding towns, Hungary."
    )
    URL = "https://ugyfelszolgalat-vertikalgroup.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@varszegik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Csomád": {"municipality": "Csomád"},
        "Veresegyház, Ady Endre utca": {
            "municipality": "Veresegyház",
            "street": "Ady Endre utca",
        },
        "Gödöllő, Ady Endre sétány (apartments)": {
            "municipality": "Gödöllő",
            "street": "Ady Endre sétány",
            "district": "Karikó Katalin körzet (társasházak, lakótelepek)",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Split street without district": {
            "municipality": "Gödöllő",
            "street": "Erzsébet királyné körút",
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
            ("district", field_terms.DISTRICT),
        ),
    )

    STEP_HINTS = StepHints(
        district={
            "en": (
                "Your street is split into parts, e.g. family houses and blocks of "
                "flats. Choose yours."
            ),
            "hu": (
                "Az utcád több részre oszlik, például családi házas és társasházi "
                "részre. Válaszd ki a tiédet."
            ),
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your town as listed on "
            "https://ugyfelszolgalat-vertikalgroup.hu/hulladeknaptar. The street is "
            "only needed where the schedule depends on it (Gödöllő, Őrbottyán, "
            "Törökbálint, Vác and Veresegyház), and the district (körzet) only for "
            "a street that is split between two, for example between houses "
            "(családi házas rész) and apartment buildings (társasházak)."
        ),
        "hu": (
            "Válaszd ki a településedet úgy, ahogy a "
            "https://ugyfelszolgalat-vertikalgroup.hu/hulladeknaptar oldalon "
            "szerepel. Az utca csak ott kell, ahol a szállítás napja attól függ "
            "(Gödöllő, Őrbottyán, Törökbálint, Vác és Veresegyház). A körzet csak "
            "akkor kell, ha az utcád két körzet között oszlik meg, például családi "
            "házas és társasházi részre."
        ),
    }

    retrieve = FanOutRetriever(
        prepare=_CALENDARS,
        targets=lambda _source, calendars: _available(calendars),
        fetch=lambda _source, response, _calendars: response,
    )
    # Next year's calendar may rename a street or district before the user has
    # updated the configuration; that must not cost the rest of this year.
    parse = parsers.EachResponse(
        _PARSE_CALENDAR, skip_failures_from=1, then=_collections
    )
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y%m%d"),
        type_value_map={
            "v": wt.GENERAL_WASTE,  # Vegyes hulladék
            "s": wt.RECYCLABLES,  # Szelektív hulladék
            "z": wt.GARDEN_WASTE,  # Zöldhulladék
            "f": wt.GARDEN_WASTE,  # Fenyőfagyűjtés (Christmas trees)
        },
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict[str, str]) -> list[str]:
        """Implements the config_params.cascading_select() contract."""
        response = _available(_CALENDARS(detached_source()))[0]
        calendar: Calendar = _PARSE_CALENDAR(response)
        if field == "municipality":
            return [town["n"] for town in calendar["towns"]]
        town = _find_town(calendar, selections.get("municipality"))
        if field == "street":
            return list(_streets(town))
        districts = _districts(calendar, town, selections.get("street"))
        return list(districts) if len(districts) > 1 else []
