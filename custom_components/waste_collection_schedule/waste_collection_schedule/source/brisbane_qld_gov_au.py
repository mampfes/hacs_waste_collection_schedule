import json
from datetime import date, timedelta
from typing import Any, ClassVar, TypedDict, final

from waste_collection_schedule import lookups, parsers, recurrence, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street, text_field
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.preprocessors import ExplodeList
from waste_collection_schedule.transformers import RowTransformer

# The export endpoint answers with every matching record, without paging.
_EXPORT_URL = (
    "https://data.brisbane.qld.gov.au/api/explore/v2.1/catalog/datasets/{}/exports/json"
)
_ADDRESSES_URL = _EXPORT_URL.format("waste-collection-days-collection-days")
_WEEKS_URL = _EXPORT_URL.format("waste-collection-days-collection-weeks")
_KERBSIDE_URL = _EXPORT_URL.format("kerbside-large-item-collection-schedule")

_ZONES = {"ZONE 1", "ZONE 2"}


class _Address(TypedDict):
    unit_number: str | None
    house_number: str | None
    house_number_suffix: str | None
    collection_day: str
    zone: str


class _Week(TypedDict):
    week_starting: str
    zone: str


class _Kerbside(TypedDict):
    date_of_collection: str | None


def _compact(value: object) -> str:
    """Compare names without punctuation or spacing ("Oconnell", "O'CONNELL")."""
    return lookups.normalize_loose(value).replace(" ", "")


def _pick_name(field: str, argument: str) -> Any:
    """A ``Lookup`` pick: the register's own spelling of a suburb or street."""

    def pick(response: Any, *_keys: Any, **params: Any) -> str:
        names = {row[field]: row[field] for row in response.json()}
        return lookups.resolve(
            names, params[argument], argument=argument, normalize=_compact
        )

    return pick


def _where(suburb_name: str, road: str | None = None) -> str:
    # JSON quoting escapes the names for the ODSQL string literals.
    where = f"suburb={json.dumps(suburb_name)}"
    return where if road is None else f"{where} AND street_name={json.dumps(road)}"


def _queries(_source: Any, names: tuple[str, str]) -> tuple[tuple[str, dict], ...]:
    suburb_name, road = names
    return (
        (
            _ADDRESSES_URL,
            {
                "select": "unit_number,house_number,house_number_suffix,"
                "collection_day,zone",
                "where": _where(suburb_name, road),
                "order_by": "property_id",
            },
        ),
        (_WEEKS_URL, {"order_by": "week_starting"}),
        (
            _KERBSIDE_URL,
            {"select": "date_of_collection", "where": _where(suburb_name)},
        ),
    )


def _number(address: _Address) -> str:
    number = (address["house_number"] or "") + (address["house_number_suffix"] or "")
    return f"{address['unit_number']}/{number}" if address["unit_number"] else number


def _zone(value: str) -> str:
    zone = value.upper()
    if zone not in _ZONES:
        raise ValueError(f"Unknown Brisbane collection zone: {value!r}")
    return zone


def _collections(record: Any, source: Any) -> list[tuple[date, str]]:
    """Rubbish weekly, recycling in the zone's own weeks, green waste in the others."""
    rounds: dict[str, set[tuple[str, str]]] = {}
    for address in record["addresses"]:
        rounds.setdefault(_number(address), set()).add(
            (address["collection_day"], _zone(address["zone"]))
        )
    wanted = source.params["street_number"]
    matches = lookups.resolve(
        rounds,
        wanted,
        argument="street_number",
        normalize=lambda value: "".join(str(value).split()).casefold(),
    )
    # The register lists some addresses more than once; that only matters when
    # the records disagree on the round.
    if len(matches) > 1:
        raise SourceArgumentException(
            "street_number",
            f"The council lists '{wanted}' with conflicting collection rounds: "
            + ", ".join(f"{day} ({zone})" for day, zone in sorted(matches)),
        )
    day, zone = next(iter(matches))
    weekday = recurrence.weekday(day)
    if weekday is None:
        raise ValueError(f"Unknown Brisbane collection day: {day!r}")

    rows: list[tuple[date, str]] = []
    for week in record["weeks"]:
        monday = date.fromisoformat(week["week_starting"])
        if monday.weekday() != 0:
            raise ValueError("Brisbane collection week does not start on a Monday")
        collection = monday + timedelta(days=weekday)
        rows.append((collection, "red"))
        rows.append((collection, "yellow" if _zone(week["zone"]) == zone else "green"))
    rows += [
        (date.fromisoformat(row["date_of_collection"]), "kerbside")
        for row in record["kerbside"]
        if row["date_of_collection"]
    ]
    return rows


@final
class Source(BaseSource):
    TITLE = "Brisbane City Council"
    DESCRIPTION = "Source for Brisbane City Council rubbish collection."
    URL = "https://www.brisbane.qld.gov.au"
    COUNTRY = "au"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.BULKY_WASTE,
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Suburban Social": {
            "suburb": "Chapel Hill",
            "street_name": "Moordale St",
            "street_number": "3",
        },
        "The Scratch Bar": {
            "suburb": "Milton",
            "street_name": "Park Rd",
            "street_number": "8/1",
        },
        "Green Beacon": {
            "suburb": "Teneriffe",
            "street_name": "Helen St",
            "street_number": "26",
        },
        "Address listed twice": {
            "suburb": "Mansfield",
            "street_name": "Aminya St",
            "street_number": "8",
        },
        "Street without its punctuation": {
            "suburb": "Wishart",
            "street_name": "Mt Gravatt Capalaba Rd",
            "street_number": "511",
        },
    }
    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown suburb": {
            "suburb": "Miltonn",
            "street_name": "Park Rd",
            "street_number": "8/1",
        },
        "Unknown street": {
            "suburb": "Milton",
            "street_name": "Parc Rd",
            "street_number": "8/1",
        },
        "Unknown street number": {
            "suburb": "Milton",
            "street_name": "Park Rd",
            "street_number": "9999",
        },
        "Conflicting rounds": {
            "suburb": "Algester",
            "street_name": "Nottingham Rd",
            "street_number": "233",
        },
    }

    PARAMS = (
        text_field("suburb", "Suburb"),
        street("street_name"),
        house_number("street_number"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the suburb, the street name with its abbreviated type (e.g. "
            "'Park Rd') and the street number as listed in the council's open "
            "data at https://data.brisbane.qld.gov.au/explore/dataset/"
            "waste-collection-days-collection-days/. Put a unit number before "
            "the house number ('8/1') and any suffix after it ('12A'). Green "
            "bin days are listed for every address, including units without a "
            "green bin."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(
                _ADDRESSES_URL,
                params={"select": "suburb", "group_by": "suburb"},
                pick=_pick_name("suburb", "suburb"),
            ),
            retrievers.Lookup(
                _ADDRESSES_URL,
                params=lambda suburb_name, **_: {
                    "select": "street_name",
                    "where": _where(suburb_name),
                    "group_by": "street_name",
                },
                pick=_pick_name("street_name", "street_name"),
            ),
        ),
        targets=_queries,
        fetch=retrievers.Request(
            lambda query, names, **_: query[0],
            params=lambda query, names, **_: query[1],
        ),
    )
    parse = parsers.NamedResponses(
        {
            "addresses": parsers.JsonParser(shape=list[_Address]),
            "weeks": parsers.JsonParser(shape=list[_Week]),
            "kerbside": parsers.JsonParser(shape=list[_Kerbside]),
        }
    )
    preprocess = ExplodeList(_collections)
    transform = RowTransformer(
        type_value_map={
            "red": wt.GENERAL_WASTE,
            "yellow": wt.RECYCLABLES,
            "green": wt.GARDEN_WASTE,
            "kerbside": wt.BULKY_WASTE,
        }
    )
