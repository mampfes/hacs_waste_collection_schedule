"""Waste collection schedules for Kraków, Poland.

Uses the PHP API or the REST API at https://harmonogram.mpo.krakow.pl/ to find
an address and fetch its schedule. Each pickup date becomes one calendar entry
per waste type collected.
"""

import inspect
import re
from dataclasses import replace
from datetime import date
from typing import ClassVar, NamedTuple, final
from unicodedata import combining, normalize
from urllib.parse import urlsplit

from curl_cffi.requests import Response
from waste_collection_schedule import (
    config_params,
    preprocessors,
    response_shape,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
)
from waste_collection_schedule.transformers import JsonTransformer

_URL = "https://harmonogram.mpo.krakow.pl/"
_PHP_API = f"{_URL}api.php"
_REST_API = f"{_URL}api"
_SEARCH_LIMIT = 15

_ROUNDS = {
    "f_black": ("Odpady zmieszane", wt.GENERAL_WASTE),
    "f_yellow": ("Metale i tworzywa", wt.RECYCLABLES),
    "f_blue": ("Papier", wt.PAPER),
    "f_green": ("Szkło", wt.GLASS),
    "f_brown": ("Bioodpady", wt.ORGANIC),
    "f_garden": ("Odpady zielone", wt.GARDEN_WASTE),
    "f_barrel": ("Odpady kuchenne", wt.FOOD_WASTE),
    "f_tree": ("Choinki", wt.GARDEN_WASTE),
}


class _Property(NamedTuple):
    id: str
    address: str
    use_php: bool


def _normalize_address(value: str) -> str:
    value = re.sub(
        r"^(?:(?:ul|al|os|pl)(?:\.\s*|\s+)|(?:ulica|alej[ae]|osiedle|plac)\s+)",
        "",
        value.strip().casefold(),
    )
    value = " ".join(value.split())
    return re.sub(r"(\d)\s+([a-z])(?=$|/)", r"\1\2", value)


def _without_diacritics(address: str) -> str:
    # Polish ł does not decompose under Unicode normalization.
    return "".join(
        char
        for char in normalize("NFD", address.replace("ł", "l"))
        if not combining(char)
    )


def _address_group(address: str) -> tuple[str, str] | None:
    """Group a base house number and its lettered variants on the same street."""
    match = re.fullmatch(r"(.+) (\d+)[a-z]?", _normalize_address(address))
    return (match[1], match[2]) if match else None


def _search_params(url: str, street_address: str, **_) -> dict[str, str]:
    # Search by the numeric part and match the full building number in the reply.
    params = {"q": re.sub(r"(\d)\s*[A-Za-z]$", r"\1", street_address)}
    if url == _PHP_API:
        params["action"] = "search"
    return params


def _has_search_response(response: Response) -> bool:
    if not 200 <= response.status_code < 300:
        return False
    try:
        return isinstance(response.json(), list)
    except ValueError:
        return False


_SEARCH = retrievers.FirstMatchRetriever(
    candidates=(_PHP_API, f"{_REST_API}/search"),
    url=lambda url, **_: url,
    params=_search_params,
    accept=_has_search_response,
)


def _search_properties(response: Response) -> list[dict]:
    response.raise_for_status()
    properties = response.json()
    if not isinstance(properties, list):
        raise ValueError("Invalid address search response from MPO Kraków")
    return [
        item
        for item in properties
        if isinstance(item, dict)
        and isinstance(item.get("full_address"), str)
        and item["full_address"]
        and item.get("id") is not None
    ]


def _uses_php(response: Response) -> bool:
    return urlsplit(response.url).path.endswith("/api.php")


def _numbered_queries(source: BaseSource, search: Response) -> list[str]:
    query = _normalize_address(source.params["street_address"])
    if _address_group(query) is not None:
        return []
    properties = _search_properties(search)
    if len(properties) < _SEARCH_LIMIT:
        return []

    # Digit queries can find numbers absent from the first page (e.g. 43).
    # Exact base-number queries still recover variants hidden by the same cap.
    queries = [f"{query} {digit}" for digit in range(10)]
    queries.extend(
        f"{group[0]} {group[1]}"
        for item in properties[:_SEARCH_LIMIT]
        if (group := _address_group(item["full_address"])) is not None
    )
    return list(dict.fromkeys(queries))


def _variant_url(_query: str, search: Response, **_) -> str:
    return _PHP_API if _uses_php(search) else f"{_REST_API}/search"


def _variant_params(query: str, search: Response, **_) -> dict[str, str]:
    return _search_params(_variant_url(query, search), query)


_CHOICES = retrievers.FanOutRetriever(
    prepare=_SEARCH,
    targets=_numbered_queries,
    fetch=retrievers.Request(_variant_url, params=_variant_params),
    include_prepared=True,
)


def _property_street(item: dict) -> str | None:
    address, number = item["full_address"], item.get("house_number")
    if number is not None:
        street = address.removesuffix(f" {number}")
        if street != address:
            return _normalize_address(street)
    group = _address_group(address)
    return group[0] if group is not None else None


def _choice_addresses(responses: list[Response]) -> list[str]:
    search, *numbered_searches = responses
    initial = _search_properties(search)
    streets = {street for item in initial if (street := _property_street(item))}
    addresses = [item["full_address"] for item in initial]
    for response in numbered_searches:
        addresses.extend(
            item["full_address"]
            for item in _search_properties(response)
            if _property_street(item) in streets
        )

    # Keep numbered variants together without changing the order of the groups.
    groups: dict[tuple[str, str] | str, list[str]] = {}
    for address in dict.fromkeys(addresses):
        groups.setdefault(_address_group(address) or address, []).append(address)
    return [address for group in groups.values() for address in group]


def _pick_property(response: Response, street_address: str, **_) -> _Property:
    expected = _normalize_address(street_address)
    expected_plain = _without_diacritics(expected)
    street_plain, _, number = expected_plain.rpartition(" ")
    exact, plain_exact, shortened, plain_shortened = {}, {}, {}, {}
    partial = {}
    suggestions = set()
    for item in _search_properties(response):
        address = item["full_address"]
        property_id = str(item["id"])
        suggestions.add(address)
        normalized = _normalize_address(address)
        plain = _without_diacritics(normalized)
        if normalized == expected:
            exact[property_id] = item
        elif plain == expected_plain:
            plain_exact[property_id] = item
        elif normalized.endswith(f" {expected}"):
            shortened[property_id] = item
        elif plain.endswith(f" {expected_plain}"):
            plain_shortened[property_id] = item
        elif street_plain and street_plain in plain and plain.endswith(f" {number}"):
            # Existing configurations may hold only part of the street name.
            partial[property_id] = item

    matches = exact or plain_exact or shortened or plain_shortened or partial
    if not matches:
        raise SourceArgumentNotFoundWithSuggestions(
            "street_address", street_address, sorted(suggestions)
        )
    if len(matches) > 1:
        raise SourceArgAmbiguousWithSuggestions(
            "street_address",
            street_address,
            sorted({item["full_address"] for item in matches.values()}),
        )

    property_id, item = next(iter(matches.items()))
    return _Property(property_id, item["full_address"], _uses_php(response))


def _schedule_url(prop: _Property, _search: Response, **_) -> str:
    return _PHP_API if prop.use_php else f"{_REST_API}/schedule"


def _schedule_params(prop: _Property, _search: Response, **_) -> dict[str, str]:
    params = {"property_id": prop.id}
    if prop.use_php:
        params["action"] = "schedule"
    return params


def _parse_schedule(responses: list[Response], source: BaseSource) -> list[dict]:
    search, schedule = responses
    prop = _pick_property(search, **source.params)
    data = schedule.json()
    if not isinstance(data, dict) or not isinstance(data.get("property"), dict):
        raise ValueError("Missing property details in the MPO Kraków schedule")
    property_data = data["property"]
    if str(property_data.get("id")) != prop.id:
        raise ValueError("MPO Kraków schedule property ID does not match the search")
    address = property_data.get("full_address") or ""
    if _normalize_address(address) != _normalize_address(prop.address):
        raise ValueError("MPO Kraków schedule address does not match the search")
    return response_shape.validate(
        data.get("pickups"), list[dict], source_name=response_shape.source_name(source)
    )


def _round_labels(record, source) -> list[str]:
    return [
        label
        for flag, (label, _) in _ROUNDS.items()
        if str(record.get(flag)).lower() in ("1", "true")
    ]


@final
class Source(BaseSource):
    TITLE = "MPO Kraków"
    DESCRIPTION = (
        "Waste collection schedules for Kraków, Poland.\n\n"
        "**YAML setup.** Set `street_address` to the full address as shown on the "
        "MPO website, including any spaces in the building number. For example:\n\n"
        '```yaml\nargs:\n  street_address: "al. Juliusza Słowackiego 17 a"\n```\n\n'
        "You can omit `address_query` from YAML. It is only used to populate the "
        "address list in Home Assistant.\n\n"
        "**Existing YAML configurations.** The legacy `street_name` and "
        "`building_number` fields still work. For new configurations, use "
        "`street_address` instead."
    )
    URL = _URL
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@dawidborek"]
    RAISE_ON_EMPTY = True

    PARAMS = (
        replace(
            config_params.dependent_select(
                "address_query",
                "street_address",
                label="Find your street",
                child_label="Select your address",
            ),
            required=False,
            labels={
                "en": {
                    "address_query": "Find your street",
                    "street_address": "Select your address",
                },
                "pl": {
                    "address_query": "Wyszukaj ulicę",
                    "street_address": "Wybierz adres",  # codespell:ignore adres
                },
            },
            descriptions={
                "en": {
                    "address_query": "Enter part of your street name.",
                    "street_address": "Select your full address from the list.",
                },
                "pl": {
                    "address_query": "Wpisz fragment nazwy ulicy.",
                    "street_address": "Wybierz pełny adres z listy.",  # codespell:ignore adres
                },
            },
        ),
    )
    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "\n\nIn **Find your street**, type part of the street name (for example, "
            "`Slowackiego`) and press **Enter**. Then choose your full address under "
            "**Select your address**.\n\n"
            "If your address is missing, add the building number and search again."
        ),
        "pl": (
            "\n\nW polu **Wyszukaj ulicę** wpisz fragment nazwy ulicy (np. "
            "`Slowackiego`) i naciśnij **Enter**. Następnie wybierz pełny adres "  # codespell:ignore adres
            "w polu **Wybierz adres**.\n\n"  # codespell:ignore adres
            "Jeśli nie ma go na liście, dopisz numer budynku i wyszukaj ponownie."
        ),
    }
    # The fixture recorder uses the first case to exercise the address dropdown.
    TEST_CASES: ClassVar[dict[str, dict[str, str]]] = {
        "Słowackiego 17a": {
            "address_query": "slowackiego",
            "street_address": "al. Juliusza Słowackiego 17 a",
        },
        "Słowackiego 17": {"street_address": "slowackiego 17"},
        # Keep the recorded fixture names; the suffixes are not part of the inputs.
        "Romanowicza 1 DM": {"street_address": "Romanowicza 1"},
        "Na Wrzosach 43 DJ": {"street_address": "Na Wrzosach 43"},
        "Świtezianki 7 DB": {"street_address": "Świtezianki 7"},
        "Przewóz 40d DW": {"street_address": "Przewóz 40d"},
    }
    WASTE_TYPES: ClassVar[list[wt.WasteType]] = list(
        {waste_type.id: waste_type for _, waste_type in _ROUNDS.values()}.values()
    )

    def __init__(
        self,
        street_address: str | None = None,
        *,
        address_query: str | None = None,
        street_name: str | None = None,
        building_number: str | int | None = None,
    ) -> None:
        street_address = (street_address or "").strip()
        if not street_address and street_name and building_number is not None:
            number = str(building_number).strip()
            if not number or not street_name.strip():
                raise SourceArgumentRequired(
                    "street_address", "Enter a complete address."
                )
            # Ignore the trailing property type of the old configuration ("1 DM").
            number = re.sub(r"\s+[A-Za-z]{2,}$", "", number)
            street_address = f"{street_name.strip()} {number}"
        if not street_address:
            raise SourceArgumentRequired(
                "street_address", "Select a full address from the list."
            )
        if not 2 <= len(street_address) <= 100:
            raise ValueError("Street address must contain 2 to 100 characters.")
        # The form uses address_query to populate the list; only the selected
        # street_address is needed to fetch the schedule.
        super().__init__(street_address=street_address)

    @classmethod
    def get_choices(cls, parent_value: str) -> list[str]:
        query = parent_value.strip()
        if not 2 <= len(query) <= 100:
            return []
        source = retrievers.detached_source({"street_address": query})
        with source.session:
            return _choice_addresses(_CHOICES(source))

    retrieve = retrievers.FanOutRetriever(
        prepare=_SEARCH,
        targets=lambda source, search: (_pick_property(search, **source.params),),
        fetch=retrievers.Request(_schedule_url, params=_schedule_params),
        include_prepared=True,
    )
    parse = staticmethod(_parse_schedule)
    preprocess = preprocessors.Compose(
        preprocessors.ExplodeList(_round_labels, into="label"),
        preprocessors.Deduplicate(
            key=lambda row: (row["pickup_date"][:10], row["label"])
        ),
    )
    transform = JsonTransformer(
        date_key=lambda row: row["pickup_date"][:10],
        parse_date=date.fromisoformat,
        type_key="label",
        type_value_map=dict(_ROUNDS.values()),
    )


# Advertise the current form fields; the old YAML keys remain accepted.
_signature = inspect.signature(Source.__init__)
Source.__init__.__signature__ = _signature.replace(  # type: ignore[attr-defined]
    parameters=[
        _signature.parameters[key]
        for key in ("self", "street_address", "address_query")
    ]
)
