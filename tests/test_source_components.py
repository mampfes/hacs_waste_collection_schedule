import os
import sys
from collections.abc import Iterable
from functools import cache
from importlib import import_module
from inspect import Parameter, signature
from types import GeneratorType, ModuleType
from typing import Any
from unittest.mock import patch

import pytest
import yaml

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))  # isort:skip
from update_docu_links import (  # isort:skip
    BLACK_LIST,
    COUNTRYCODES,
    LANGUAGES,
)

SOURCES_NO_COUNTRY = [g.split("/")[-1].removesuffix(".md") for g in BLACK_LIST]
SOURCES_TO_EXCLUDE = ["__init__.py", "example.py"]
SOURCES_EXCLUDE_TEST_CASE_CHECK = ["multiple"]


EXTRA_INFO_TYPES: dict[str, type] = {
    "title": str,
    "url": str,
    "country": str,
    "default_params": dict,
}
EXTRA_INFO_KEYS = list(EXTRA_INFO_TYPES.keys())


SOURCE_PATH = os.path.join(
    os.path.dirname(__file__),
    "../custom_components/waste_collection_schedule/waste_collection_schedule/source",
)
SOURCE_MD_PATH = os.path.join(os.path.dirname(__file__), "../doc/source/")
ICS_YAML_PATH = os.path.join(os.path.dirname(__file__), "../doc/ics/yaml")
ICS_MD_PATH = os.path.join(os.path.dirname(__file__), "../doc/ics")


def _get_module(source: str) -> ModuleType:
    sys.path.append(
        os.path.join(
            os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
        )
    )
    return import_module(f"waste_collection_schedule.source.{source}")


ICS_MODULE = _get_module("ics")


@cache
def _get_sources() -> list[str]:
    sources = []
    for file in os.listdir(SOURCE_PATH):
        if file.endswith(".py") and file not in SOURCES_TO_EXCLUDE:
            sources.append(file[:-3])
            print(file)
    return sources


@cache
def _get_source_md() -> list[str]:
    sources = []
    for file in os.listdir(SOURCE_MD_PATH):
        if file.endswith(".md"):
            sources.append(file[:-3])
    return sources


@cache
def _get_ics_sources() -> list[str]:
    sources = []
    for file in os.listdir(ICS_YAML_PATH):
        if file.endswith(".yaml"):
            sources.append(file[:-5])
    return sources


@cache
def _get_ics_md() -> list[str]:
    sources = []
    for file in os.listdir(ICS_MD_PATH):
        if file.endswith(".md"):
            sources.append(file[:-3])
    return sources


@cache
def _load_ics_yaml(source: str) -> Any:
    with open(os.path.join(ICS_YAML_PATH, f"{source}.yaml"), encoding="utf-8") as file:
        return yaml.safe_load(file)


def _is_supported_country_code(code: str) -> bool:
    return any(code == country["code"] for country in COUNTRYCODES)


def _has_supported_country_code(file: str) -> bool:
    if file.endswith(".py"):
        file.removesuffix(".py")
    code = file.split("_")[-1]
    return _is_supported_country_code(code)


def test_no_extra_source_mds() -> None:
    sources = _get_sources()
    source_md = _get_source_md()
    for source in source_md:
        assert source in sources, f"found orphaned source markdown file: {source}.md"


def test_no_extra_ics_mds() -> None:
    sources = _get_ics_sources()
    source_md = _get_ics_md()
    for source in source_md:
        assert source in sources, f"found orphaned ics markdown file: {source}.md"


def test_enfield_address_match_uses_whole_house_number() -> None:
    module = _get_module("enfield_gov_uk")
    normalized_input = module.Source._normalize_address("51 Example Road AB1 2CD")

    correct_candidate = {
        "ADDRESS": "51, EXAMPLE ROAD, EXAMPLE, AB1 2CD",
        "PAO_START_NUMBER": "51",
        "STREET_DESCRIPTION": "EXAMPLE ROAD",
        "POSTCODE_LOCATOR": "AB1 2CD",
    }
    embedded_candidate = {
        "ADDRESS": "1, EXAMPLE ROAD, EXAMPLE, AB1 2CD",
        "PAO_START_NUMBER": "1",
        "STREET_DESCRIPTION": "EXAMPLE ROAD",
        "POSTCODE_LOCATOR": "AB1 2CD",
    }

    assert module.Source._matches_address(normalized_input, correct_candidate)
    assert not module.Source._matches_address(normalized_input, embedded_candidate)


def test_esch_lu_requests_identity_encoding() -> None:
    module = _get_module("esch_lu")
    calls: list[tuple[str, dict[str, Any]]] = []

    class _Response:
        content = (
            b'<table id="garbage-table"><tr><td></td><td>Organique</td>'
            b"<td>mardi, 28 juillet 2026</td></tr></table>"
        )

        @staticmethod
        def raise_for_status() -> None:
            return None

    class _Session:
        def get(self, url: str, **kwargs: Any) -> _Response:
            calls.append((url, kwargs))
            return _Response()

    with patch.object(module, "get_legacy_session", return_value=_Session()):
        entries = module.Source(zone="A").fetch()

    assert [(entry.date.isoformat(), entry.type) for entry in entries] == [
        ("2026-07-28", "Organique")
    ]
    assert calls == [
        (
            "https://administration.esch.lu/dechets/",
            {
                "params": {"street": 0, "tour": "1"},
                "headers": {"Accept-Encoding": "identity"},
            },
        )
    ]


def _param_translation_check(
    source: str,
    translations: Any,
    init_params_names: Iterable[str],
    source_param_to_test: str = "translations",
) -> None:
    assert isinstance(translations, dict), (
        f"{source_param_to_test} must be a dictionary in {source}"
    )
    for lang, lang_translations in translations.items():
        assert lang in LANGUAGES, (
            f"unknown/unsupported language code {lang} in {source} {source_param_to_test}, must be one of {LANGUAGES}"
        )
        assert isinstance(lang_translations, dict), (
            f"{source_param_to_test} must be a dictionary in {source}"
        )
        for argument, argument_translation in lang_translations.items():
            assert isinstance(argument, str), (
                f"{source_param_to_test} keys must be strings in {source} for language {lang}"
            )
            assert isinstance(argument_translation, str), (
                f"{source_param_to_test} values must be strings in {source} for language {lang}"
            )
            assert argument in init_params_names, (
                f"{source_param_to_test} key {argument} for language {lang} not a valid parameter in Source class in {source}"
            )


def _test_case_check(
    name: Any,
    test_case: Any,
    source: str,
    init_params_names: Iterable[str],
    mandatory_init_params_names: Iterable[str],
) -> None:
    assert isinstance(name, str), f"test_case key must be a string in source {source}"
    assert isinstance(test_case, dict), (
        f"test_case value must be a dictionary in source {source}"
    )
    for test_case_param in test_case.keys():
        assert isinstance(test_case_param, str), (
            f"test_case keys must be strings in source {source}"
        )
        assert test_case_param in init_params_names, (
            f"test_case key {test_case_param} not a valid parameter in Source class in source {source}"
        )

    for param in mandatory_init_params_names:
        assert param in test_case.keys(), (
            f"missing mandatory parameter ({param}) in test_case '{name}' in source {source}"
        )


def _test_source_has_necessary_parameters_test_cases(
    module: ModuleType,
    source: str,
    init_params_names: Iterable[str],
    mandatory_init_params_names: Iterable[str],
) -> None:
    assert hasattr(module, "TEST_CASES"), f"missing test_cases in source {source}"
    assert isinstance(module.TEST_CASES, dict), (
        f"test_cases must be a dictionary in source {source}"
    )
    assert len(module.TEST_CASES) > 0, (
        f"test_cases must not be empty in source {source}"
    )

    if source not in SOURCES_EXCLUDE_TEST_CASE_CHECK:
        for name, test_case in module.TEST_CASES.items():
            _test_case_check(
                name, test_case, source, init_params_names, mandatory_init_params_names
            )


def _test_source_has_necessary_parameters_extra_info(
    extra_info: dict, source: str, init_params_names: Iterable[str]
) -> None:
    # check if callable

    if callable(extra_info):
        try:
            extra_info = extra_info()
        except Exception as e:
            raise AssertionError(
                f"EXTRA_INFO() function in source {source} failed with {e}"
            ) from e

        # check if is iterable (list, tupüle, set)
        assert isinstance(extra_info, (list, tuple, set, GeneratorType)), (
            f"EXTRA_INFO in source {source}, must be or return an iterable"
        )
        # check if all items are dictionaries
        for item in extra_info:
            assert isinstance(item, dict), (
                f"EXTRA_INFO in source {source}, must return a list of dictionaries, but at least one is not a dict"
            )
            assert "title" in item, (
                f"EXTRA_INFO in source {source}, must have a new title key in each dictionary"
            )
            assert isinstance(item["title"], str), (
                f"EXTRA_INFO in source {source}, must have a string title key in each dictionary"
            )

            for key in item.keys():
                assert isinstance(key, str), (
                    f"EXTRA_INFO in source {source}, must only have string keys in each dictionary"
                )
                assert key in EXTRA_INFO_KEYS, (
                    f"Found unknown key {key} in source {source}, must have only the following keys: {EXTRA_INFO_KEYS}"
                )
                assert isinstance(item[key], EXTRA_INFO_TYPES[key]), (
                    f"EXTRA_INFO in source {source}, key {key} must have type {EXTRA_INFO_TYPES[key]}"
                )

            if "country" in item:
                assert _is_supported_country_code(item["country"]), (
                    f"unsupported country code in source {source} in EXTRA_INFO"
                )
            if "default_params" in item:
                for key in item["default_params"].keys():
                    assert isinstance(key, str), (
                        f"EXTRA_INFO in source {source}, default_params keys must be strings"
                    )
                    assert key in init_params_names, (
                        f"EXTRA_INFO in source {source}, default_params key {key} not a valid parameter in Source class"
                    )


def test_source_has_necessary_parameters() -> None:
    sources = _get_sources()
    for source in sources:
        module = _get_module(source)
        assert hasattr(module, "Source"), f"missing Source class in source {source}"
        init_params = signature(module.Source.__init__).parameters
        init_params_names = set(init_params.keys()) - {"self"}
        mandatory_init_params_names = {
            name
            for name, param in init_params.items()
            if param.default is Parameter.empty
        } - {"self"}
        assert hasattr(module, "TITLE"), f"missing TITLE in source {source}"
        assert hasattr(module, "DESCRIPTION"), f"missing DESCRIPTION in source {source}"
        assert hasattr(module, "URL"), f"missing URL in source {source}"

        _test_source_has_necessary_parameters_test_cases(
            module, source, init_params_names, mandatory_init_params_names
        )

        assert hasattr(module.Source, "fetch"), (
            f"missing fetch method in Source class of source {source}"
        )

        # If the module declares COUNTRY it must be a valid code — update_docu_links.py
        # uses this value directly and silently orphans the source if it doesn't match.
        if hasattr(module, "COUNTRY"):
            assert _is_supported_country_code(module.COUNTRY), (
                f"unsupported country code {module.COUNTRY!r} in source {source}"
            )

        if source not in SOURCES_NO_COUNTRY and not _has_supported_country_code(source):
            assert hasattr(module, "COUNTRY"), (
                f"missing COUNTRY in source {source} or supported countrycode in filename"
            )

        if hasattr(module, "EXTRA_INFO"):
            _test_source_has_necessary_parameters_extra_info(
                module.EXTRA_INFO, source, init_params_names
            )

        if hasattr(module, "HOW_TO_GET_ARGUMENTS_DESCRIPTION"):
            assert isinstance(module.HOW_TO_GET_ARGUMENTS_DESCRIPTION, dict), (
                f"HOW_TO_GET_ARGUMENTS_DESCRIPTION must be a dictionary in {source}"
            )
            for key, value in module.HOW_TO_GET_ARGUMENTS_DESCRIPTION.items():
                assert key in LANGUAGES, (
                    f"HOW_TO_GET_ARGUMENTS_DESCRIPTION key {key} must be a valid/supported language code in {source}, must be one of {LANGUAGES}"
                )
                assert isinstance(value, str), (
                    f"HOW_TO_GET_ARGUMENTS_DESCRIPTION values must be strings in {source}"
                )

        if hasattr(module, "PARAM_TRANSLATIONS"):
            _param_translation_check(
                source,
                module.PARAM_TRANSLATIONS,
                init_params_names,
                "PARAM_TRANSLATIONS",
            )
        if hasattr(module, "PARAM_DESCRIPTIONS"):
            _param_translation_check(
                source,
                module.PARAM_DESCRIPTIONS,
                init_params_names,
                "PARAM_DESCRIPTIONS",
            )

        if hasattr(module, "SOURCE_CODEOWNERS"):
            owners = module.SOURCE_CODEOWNERS
            assert isinstance(owners, list), (
                f"SOURCE_CODEOWNERS must be a list in {source}, got {type(owners).__name__}"
            )
            for i, handle in enumerate(owners):
                assert isinstance(handle, str) and handle.strip(), (
                    f"SOURCE_CODEOWNERS[{i}] in {source} must be a non-empty string"
                )
                assert handle.strip().startswith("@"), (
                    f"SOURCE_CODEOWNERS[{i}] in {source} must start with '@' "
                    f"(got {handle!r}). Use the canonical @handle format."
                )


def test_ics_source_has_necessary_parameters():
    sources = _get_ics_sources()
    init_params = signature(ICS_MODULE.Source.__init__).parameters
    init_params_names = set(init_params.keys()) - {"self"}
    mandatory_init_params_names = {
        name for name, param in init_params.items() if param.default is Parameter.empty
    } - {"self"}
    for source in sources:
        data = _load_ics_yaml(source)
        assert isinstance(data, dict), f"yaml file {source}.yaml must be a dictionary"
        assert "title" in data, f"missing title in yaml file {source}.yaml"
        assert "url" in data, f"missing url in yaml file {source}.yaml"
        assert "howto" in data, f"missing howto in yaml file {source}.yaml"
        assert isinstance(data["howto"], dict), (
            f"howto must be a dictionary in yaml file {source}.yaml"
        )
        assert "en" in data["howto"], (
            f"missing english howto translation in {source}.yaml"
        )
        for key, value in data["howto"].items():
            assert isinstance(key, str), f"howto keys must be strings in {source}.yaml"
            assert key in LANGUAGES, (
                f"howto key {key} must be a valid/supported language code in {source}.yaml, must be one of {LANGUAGES}"
            )
            assert isinstance(value, str), (
                f"howto values must be strings in {source}.yaml"
            )

        assert "test_cases" in data, f"missing test_cases in yaml file {source}.yaml"
        assert isinstance(data["test_cases"], dict), (
            f"test_cases must be a dictionary in yaml file {source}.yaml"
        )
        for name, test_case in data["test_cases"].items():
            _test_case_check(
                name,
                test_case,
                f"ICS:{source}",
                init_params_names,
                mandatory_init_params_names,
            )
        if "extra_info" in data:
            _test_source_has_necessary_parameters_extra_info(
                data["extra_info"], f"ICS:{source}", init_params_names
            )

        if "codeowners" in data:
            ics_owners = data["codeowners"]
            assert isinstance(ics_owners, list), (
                f"codeowners must be a list in ICS yaml {source}.yaml, got {type(ics_owners).__name__}"
            )
            for i, handle in enumerate(ics_owners):
                assert isinstance(handle, str) and handle.strip(), (
                    f"codeowners[{i}] in ICS yaml {source}.yaml must be a non-empty string"
                )
                assert handle.strip().startswith("@"), (
                    f"codeowners[{i}] in ICS yaml {source}.yaml must start with '@' "
                    f"(got {handle!r}). Use the canonical @handle format."
                )


# Sources permitted to use raw `mdi:*` string literals in their ICON_MAP.
# Every other source must use the `Icons` enum from `waste_collection_schedule`
# (see issue #2813 / canonical icon catalogue). The allowlist below is for
# sources whose ICON_MAP isn't a simple ``str -> str`` static dict — they build
# the mapping programmatically, use integer keys, nest dicts per region, etc.
# and the canonical-icons test skips them. Future contributors of such sources
# should add themselves here and explain why.
SOURCES_ALLOWED_RAW_ICONS: set[str] = {
    "api_golemio_cz",  # integer keys (Czech API trash-type IDs)
    "cbcity_nsw_gov_au",  # dynamic ICON_MAP construction
    "insert_it_de",  # nested {region: {waste_type: {icon, name}}} structure
    "landkreis_helmstedt_de",  # computed keys
    "potsdam_de",  # integer keys
    "wermelskirchen_de",  # dynamic ICON_MAP construction
    "woollahra_nsw_gov_au",  # dynamic ICON_MAP construction
}


def test_icon_map_uses_canonical_icons() -> None:
    """ICON_MAP values must be ``Icons`` enum members, not raw ``mdi:*`` strings.

    Sources in :data:`SOURCES_ALLOWED_RAW_ICONS` are exempt because they build
    ICON_MAP dynamically and the runtime values can't be statically classified.
    """
    from waste_collection_schedule import Icons

    sources = _get_sources()
    for source in sources:
        if source in SOURCES_ALLOWED_RAW_ICONS:
            continue
        module = _get_module(source)
        icon_map = getattr(module, "ICON_MAP", None)
        if icon_map is None:
            continue
        if not isinstance(icon_map, dict):
            continue
        for key, value in icon_map.items():
            assert isinstance(value, Icons), (
                f"ICON_MAP value for {key!r} in source {source} is "
                f"{value!r}, expected an Icons enum member. "
                "Use `from waste_collection_schedule import Icons` and "
                "reference e.g. Icons.GENERAL_WASTE — see "
                "custom_components/waste_collection_schedule/waste_collection_schedule/icons.py"
            )


def test_uk_cloud9_client_falls_back_to_secondary_domain(monkeypatch) -> None:
    module = import_module("waste_collection_schedule.service.uk_cloud9_apps")
    requested_urls: list[str] = []

    class _Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, dict]:
            return {"wasteCollectionDates": {}}

    class _Session:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def get(self, url: str, **kwargs) -> _Response:
            requested_urls.append(url)
            if "primary.example.invalid" in url:
                raise module.requests.exceptions.CertificateVerifyError(
                    "SSL host mismatch", 60, None
                )
            return _Response()

    monkeypatch.setattr(module.requests, "Session", lambda **kwargs: _Session())

    client = module.Cloud9Client(
        "rugby",
        api_domains=("https://primary.example.invalid", "https://secondary.example"),
    )
    payload = client._fetch_waste_json("100070200377")

    assert payload == {"wasteCollectionDates": {}}
    assert requested_urls == [
        "https://primary.example.invalid/rugby/citizenmobile/mobileapi/wastecollections/100070200377",
        "https://secondary.example/rugby/citizenmobile/mobileapi/wastecollections/100070200377",
    ]


def test_koma_pl_resolves_house_number_and_parses_schedule() -> None:
    module = _get_module("koma_pl")

    posesje = [
        {"numer_posesji": "ND00050", "numer_domu": "4/1", "ulica": "Kanałowa"},
        {"numer_posesji": "1941", "numer_domu": "5", "ulica": "Kanałowa"},
    ]
    schedule = {
        "rok": "2026",
        "odbior": [
            {"data": "2026-01-07", "typ": "Bio"},
            {"data": "2026-01-15", "typ": "Zmieszane"},
            {"data": "bad-date", "typ": "Papier"},
        ],
    }

    class _Response:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self):
            return self._payload

    requested = []

    class _Session:
        def get(self, url, params=None, timeout=None):
            requested.append((url, params))
            if "apiharmonogram" in url:
                return _Response(schedule)
            return _Response(posesje)

    with patch.object(module.requests, "Session", lambda **kwargs: _Session()):
        entries = module.Source(
            gmina="Nowy Dwór Gdański",
            miejscowosc="Nowy Dwór Gdański",
            ulica="Kanałowa",
            numer_domu="5",
        ).fetch()

    # House number "5" must resolve to property id 1941 in the schedule request.
    assert any(
        params and params.get("value") == "Nowy Dwór Gdański/1941"
        for _, params in requested
    )
    # Valid dates parsed, invalid date skipped.
    assert [(entry.date.isoformat(), entry.type) for entry in entries] == [
        ("2026-01-07", "Bio"),
        ("2026-01-15", "Zmieszane"),
    ]


def test_uk_cloud9_client_requires_api_domains() -> None:
    module = import_module("waste_collection_schedule.service.uk_cloud9_apps")

    try:
        module.Cloud9Client("rugby", api_domains=())
        raise AssertionError("Expected ValueError when no API domains are configured")
    except ValueError as err:
        assert "At least one API domain" in str(err)


class _OpenCitiesResponse:
    def __init__(self, *, json_data=None, text="", json_error=False):
        self._json_data = json_data
        self.text = text
        self._json_error = json_error

    def raise_for_status(self) -> None:
        return None

    def json(self):
        if self._json_error:
            raise ValueError("invalid json")
        return self._json_data


class _OpenCitiesSession:
    def __init__(self, responder) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[tuple[str, dict | None]] = []
        self._responder = responder

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self._responder(url, params)


def _opencities_module():
    return import_module("waste_collection_schedule.service.OpenCities")


def test_opencities_client_resolves_single_address_result() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)

    def responder(url, params):
        assert "/api/v1/myarea/search" in url
        return _OpenCitiesResponse(
            json_data={"Items": [{"Id": "abc-123", "AddressSingleLine": "1 Main St"}]}
        )

    client._session = _OpenCitiesSession(responder)

    assert client.resolve_geolocation_id("1 Main St") == "abc-123"


def test_opencities_client_raises_ambiguous_with_suggestions_on_multiple_matches() -> (
    None
):
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", strict_address_matching=True
    )
    client = module.OpenCitiesClient(config)
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={
                "Items": [
                    {"Id": "a", "AddressSingleLine": "1 Main St, Northtown"},
                    {"Id": "b", "AddressSingleLine": "1 Main St, Southtown"},
                ]
            }
        )
    )

    try:
        client.resolve_geolocation_id("1 Main St")
        raise AssertionError("Expected SourceArgAmbiguousWithSuggestions")
    except module.SourceArgAmbiguousWithSuggestions as err:
        assert list(err.suggestions) == [
            "1 Main St, Northtown",
            "1 Main St, Southtown",
        ]


def test_opencities_client_selects_exact_match_among_multiple_results() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", strict_address_matching=True
    )
    client = module.OpenCitiesClient(config)
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={
                "Items": [
                    {"Id": "a", "AddressSingleLine": "5 Other St, Southtown"},
                    {"Id": "b", "AddressSingleLine": "  1 main st, northtown  "},
                ]
            }
        )
    )

    assert client.resolve_geolocation_id("1 main st, northtown") == "b"


def test_opencities_client_trusts_top_search_result_by_default() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={
                "Items": [
                    {"Id": "a", "AddressSingleLine": "1 Main St, Northtown"},
                    {"Id": "b", "AddressSingleLine": "1 Main St, Southtown"},
                ]
            }
        )
    )

    # With strict_address_matching left at its default (False), the
    # highest-ranked result is used even though it doesn't textually match
    # the query -- avoids turning normal fuzzy-search hits (e.g. missing a
    # state abbreviation) into a hard "ambiguous" failure.
    assert client.resolve_geolocation_id("1 Main St, Somewhere Else") == "a"


def test_opencities_client_raises_not_found_on_empty_search() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(json_data={"Items": []})
    )

    try:
        client.resolve_geolocation_id("nowhere")
        raise AssertionError("Expected SourceArgumentNotFound")
    except module.SourceArgumentNotFound:
        pass


def test_opencities_client_uses_searchfuzzy_and_maxresults_when_configured() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", search_fuzzy=True, max_results=1
    )
    client = module.OpenCitiesClient(config)
    session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(json_data={"Items": [{"Id": "a"}]})
    )
    client._session = session

    client.resolve_geolocation_id("1 Main St")

    url, params = session.calls[0]
    assert url == "https://example.invalid/api/v1/myarea/searchfuzzy"
    assert params == {"keywords": "1 Main St", "maxresults": 1}


def test_opencities_client_includes_page_link_param_when_configured() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", page_link="/some/page"
    )
    client = module.OpenCitiesClient(config)
    session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": "<p>no services</p>"}
        )
    )
    client._session = session

    client.fetch_by_geolocation_id("abc")

    _, params = session.calls[0]
    assert params is not None
    assert params["pageLink"] == "/some/page"


def test_opencities_client_get_waste_services_html_returns_raw_fragment() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    html = (
        "<article><h3>General Waste</h3>"
        '<div class="note">Collected fortnightly</div>'
        '<div class="next-service">Mon 01/02/2027</div></article>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    assert client.get_waste_services_html("abc") == html


def test_opencities_client_parses_wasteservices_html_into_collections() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    html = (
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Mon 01/02/2027</div></article>'
        "<article><h3>Recycling</h3>"
        '<div class="next-service">Tue 02/02/2027</div></article>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert [(e.date.isoformat(), e.type) for e in entries] == [
        ("2027-02-01", "General Waste"),
        ("2027-02-02", "Recycling"),
    ]


def test_opencities_client_does_not_double_count_nested_article_in_result_div() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    html = (
        '<div class="waste-services-result"><article><h3>General Waste</h3>'
        '<div class="next-service">Mon 01/02/2027</div></article></div>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert len(entries) == 1


def test_opencities_client_resolves_icon_via_keywords() -> None:
    from waste_collection_schedule import Icons

    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid",
        icon_keywords={
            "general waste": Icons.GENERAL_WASTE,
            "recycling": Icons.RECYCLING,
        },
    )
    client = module.OpenCitiesClient(config)
    html = (
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Mon 01/02/2027</div></article>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert entries[0].icon == Icons.GENERAL_WASTE


def test_opencities_client_skips_entries_missing_next_service_date() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    html = (
        '<article><h3>General Waste</h3><div class="next-service"></div></article>'
        "<article><h3>Recycling</h3>"
        '<div class="next-service">Tue 02/02/2027</div></article>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert [e.type for e in entries] == ["Recycling"]


def test_opencities_client_filters_by_date_precise_class_when_configured() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", require_date_precise=True
    )
    client = module.OpenCitiesClient(config)
    html = (
        '<div class="waste-services-result date-precise"><h3>General Waste</h3>'
        '<div class="next-service">Mon 01/02/2027</div></div>'
        '<div class="waste-services-result"><h3>Recycling</h3>'
        '<div class="next-service">Every fortnight</div></div>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert [e.type for e in entries] == ["General Waste"]


def test_opencities_client_drops_excluded_types() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", exclude_types=("Burning off",)
    )
    client = module.OpenCitiesClient(config)
    html = (
        "<article><h3>Burning off</h3>"
        '<div class="next-service">Mon 01/02/2027</div></article>'
        "<article><h3>Rubbish Collection</h3>"
        '<div class="next-service">Tue 02/02/2027</div></article>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert [e.type for e in entries] == ["Rubbish Collection"]


def test_opencities_client_drops_excluded_type_prefixes() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", exclude_type_prefixes=("Calendar",)
    )
    client = module.OpenCitiesClient(config)
    html = (
        "<article><h3>Calendar - GlassZone 8</h3>"
        '<div class="next-service">Mon 01/02/2027</div></article>'
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Tue 02/02/2027</div></article>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert [e.type for e in entries] == ["General Waste"]


def test_opencities_client_resolves_every_weekday_recurring_text() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    html = (
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Every Monday</div></article>'
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": html}
        )
    )

    entries = client.fetch_by_geolocation_id("abc")

    assert len(entries) == 1
    assert entries[0].date.weekday() == 0  # Monday
    from datetime import date as _date

    assert entries[0].date >= _date.today()


def test_opencities_client_retries_once_on_stale_cached_geolocation_id() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)

    search_calls = {"count": 0}
    html = (
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Mon 01/02/2027</div></article>'
    )

    def responder(url, params):
        if "myarea/search" in url:
            search_calls["count"] += 1
            return _OpenCitiesResponse(json_data={"Items": [{"Id": "fresh-id"}]})
        # wasteservices: fail for the stale cached id, succeed for the fresh one
        if params.get("geolocationid") == "stale-id":
            return _OpenCitiesResponse(json_data={"success": False})
        return _OpenCitiesResponse(json_data={"success": True, "responseContent": html})

    client._session = _OpenCitiesSession(responder)
    client._geolocation_id = "stale-id"

    entries = client.fetch(address="1 Main St")

    assert search_calls["count"] == 1
    assert [e.type for e in entries] == ["General Waste"]
    assert client._geolocation_id == "fresh-id"


def test_opencities_client_bypasses_search_when_geolocation_id_given_directly() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(domain="https://example.invalid")
    client = module.OpenCitiesClient(config)
    session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": "<p>no services</p>"}
        )
    )
    client._session = session

    client.fetch(geolocation_id="abc")

    assert all("myarea/search" not in url for url, _ in session.calls)


def test_opencities_client_fires_warm_up_url_once_before_wasteservices_when_configured() -> (
    None
):
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid",
        warm_up_url="https://example.invalid/warm",
        warm_up_before="wasteservices",
    )
    client = module.OpenCitiesClient(config)
    session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": "<p>no services</p>"}
        )
    )
    client._session = session

    client.fetch_by_geolocation_id("abc")
    client.fetch_by_geolocation_id("abc")

    warm_up_calls = [url for url, _ in session.calls if url.endswith("/warm")]
    assert len(warm_up_calls) == 1


def test_opencities_client_fires_warm_up_url_before_search_by_default() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", warm_up_url="https://example.invalid/warm"
    )
    client = module.OpenCitiesClient(config)
    session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(json_data={"Items": [{"Id": "abc"}]})
    )
    client._session = session

    client.resolve_geolocation_id("1 Main St")

    assert [url for url, _ in session.calls[:1]] == ["https://example.invalid/warm"]


def test_opencities_client_does_not_warm_up_before_wasteservices_by_default() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", warm_up_url="https://example.invalid/warm"
    )
    client = module.OpenCitiesClient(config)
    session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(
            json_data={"success": True, "responseContent": "<p>no services</p>"}
        )
    )
    client._session = session

    client.fetch_by_geolocation_id("abc")

    assert all("/warm" not in url for url, _ in session.calls)


def test_opencities_client_falls_back_from_json_to_xml_search_response() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid", search_response_format="json_then_xml"
    )
    client = module.OpenCitiesClient(config)
    xml = (
        "<Results><PhysicalAddressSearchResult>"
        "<Id>xml-id</Id><AddressSingleLine>1 Main St</AddressSingleLine>"
        "</PhysicalAddressSearchResult></Results>"
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(json_error=True, text=xml)
    )

    assert client.resolve_geolocation_id("1 Main St") == "xml-id"


def test_opencities_client_parses_xml_only_search_response() -> None:
    module = _opencities_module()
    config = module.OpenCitiesConfig(
        domain="https://example.invalid",
        search_response_format="xml",
        strict_address_matching=False,
    )
    client = module.OpenCitiesClient(config)
    xml = (
        "<Results><PhysicalAddressSearchResult>"
        "<Id>xml-id</Id></PhysicalAddressSearchResult></Results>"
    )
    client._session = _OpenCitiesSession(
        lambda url, params: _OpenCitiesResponse(text=xml)
    )

    assert client.resolve_geolocation_id("1 Main St") == "xml-id"


def test_opencities_client_uses_curl_cffi_session_when_configured(monkeypatch) -> None:
    module = _opencities_module()
    created_with = {}

    class _FakeCurlSession:
        def __init__(self, impersonate=None):
            created_with["impersonate"] = impersonate
            self.headers: dict[str, str] = {}

    monkeypatch.setattr(module.curl_cffi_requests, "Session", _FakeCurlSession)

    config = module.OpenCitiesConfig(
        domain="https://example.invalid", use_curl_cffi=True
    )
    client = module.OpenCitiesClient(config)

    assert isinstance(client._session, _FakeCurlSession)
    assert created_with["impersonate"] == "chrome"


def test_mzv_rotenburg_route_filter_without_location() -> None:
    module = _get_module("mzv_rotenburg_bebra_de")

    ics_text = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260101
SUMMARY:Entsorgung Gelbe Tonne Route 1
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260102
SUMMARY:Entsorgung Gelbe Tonne Route 2
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260103
SUMMARY:Entsorgung Papier Route West
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260104
SUMMARY:Entsorgung Papier Route Ost
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260105
SUMMARY:Entsorgung Restabfall
END:VEVENT
END:VCALENDAR
"""

    class _Response:
        text = ics_text

        @staticmethod
        def raise_for_status() -> None:
            return None

    with patch.object(module.requests, "get", return_value=_Response()):
        entries = module.Source(
            city="rote", yellow_route="2", paper_route="Ost"
        ).fetch()

    assert [(entry.date.isoformat(), entry.type) for entry in entries] == [
        ("2026-01-02", "Gelbe Tonne"),
        ("2026-01-04", "Papier"),
        ("2026-01-05", "Restabfall"),
    ]


def test_kriftel_de_merges_every_year_listed_for_the_district() -> None:
    """Around New Year the page lists two years; a re-listed file counts once."""
    import datetime

    module = _get_module("kriftel_de")

    def day(offset: int) -> datetime.date:
        return datetime.date.today() + datetime.timedelta(days=offset)

    def calendar(*events: tuple[int, str]) -> str:
        rows = "".join(
            f"BEGIN:VEVENT\nDTSTART;VALUE=DATE:{day(offset):%Y%m%d}\nSUMMARY:{title}\n"
            "END:VEVENT\n"
            for offset, title in events
        )
        return f"BEGIN:VCALENDAR\nVERSION:2.0\n{rows}END:VCALENDAR\n"

    files = {
        "old.ics?cid=a": calendar((5, "Hausmüll")),
        "new.ics?cid=b": calendar((40, "Hausmüll"), (50, "Christbaumsammlung")),
        "new.ics?cid=c": calendar((40, "Hausmüll"), (50, "Christbaumsammlung")),
        "other.ics?cid=d": calendar((6, "Biomüll")),
    }
    links = [  # the new year is listed twice, once re-uploaded under a new token
        ("old.ics?cid=a", "Abfallkalender 2026 (1+3).ics"),
        ("new.ics?cid=b", "Abfallkalender 2027 (1 + 3).ics"),
        ("new.ics?cid=b", "Abfallkalender 2027 (1 + 3).ics"),
        ("new.ics?cid=c", "Abfallkalender 2027 (1 + 3).ics"),
        ("other.ics?cid=d", "Abfallkalender 2026 (2).ics"),
    ]
    page = "".join(
        f'<a href="{href}" title="iCalendar-Datei „{title}“">x</a>'
        for href, title in links
    )
    requested: list[str] = []

    class _Response:
        encoding = None

        def __init__(self, text: str) -> None:
            self.text = text

        @staticmethod
        def raise_for_status() -> None:
            return None

    def fake_get(url: str, **_: Any) -> _Response:
        requested.append(url)
        if url == module.PAGE_URL:
            return _Response(page)
        assert url.startswith(module.PAGE_URL)  # relative links are resolved
        return _Response(files[url.removeprefix(module.PAGE_URL)])

    with patch.object(module.requests, "get", fake_get):
        entries = module.Source(district="3").fetch()

    assert [(entry.date, entry.type) for entry in entries] == [
        (day(5), "Hausmüll"),
        (day(40), "Hausmüll"),
        (day(50), "Christbaumsammlung"),
    ]
    assert len(requested) == 4  # the page, then each distinct URL once


def test_wm_com_parses_service_date_delay() -> None:
    module = _get_module("wm_com")

    result = module._parse_holiday_message(
        "Due to the Thanksgiving holiday, your service on 11/24/2026 will be on "
        "a 1 day delay.",
    )

    assert result == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 25)
    }

    two_digit_year = module._parse_holiday_message(
        "Due to the Thanksgiving holiday, your service on 11/24/26 will be on "
        "a 1 day delay.",
    )

    assert two_digit_year == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 25)
    }


def test_wm_com_keeps_no_year_holiday_on_today() -> None:
    from datetime import date as _date

    module = _get_module("wm_com")

    result = module._parse_holiday_message(
        "Labor Day is on Monday, September 7th. Weekday collections will "
        "experience a delay of one day.",
        today=_date(2026, 9, 7),
    )

    assert result == {
        module.datetime.datetime(2026, 9, day): module.datetime.datetime(
            2026, 9, day + 1
        )
        for day in range(7, 12)
    }


def test_wm_com_keeps_recent_no_year_holiday_in_current_year() -> None:
    from datetime import date as _date

    module = _get_module("wm_com")

    result = module._parse_holiday_message(
        "Labor Day is on Monday, September 7th. Weekday collections will "
        "experience a delay of one day.",
        today=_date(2026, 9, 8),
    )

    assert result == {
        module.datetime.datetime(2026, 9, day): module.datetime.datetime(
            2026, 9, day + 1
        )
        for day in range(7, 12)
    }


def test_wm_com_rolls_stale_no_year_holiday_into_next_year() -> None:
    from datetime import date as _date

    module = _get_module("wm_com")

    # Once the delayed collection week has fully passed, a year-less notice
    # refers to next year's occurrence rather than the one just gone.
    result = module._parse_holiday_message(
        "Labor Day is on Monday, September 7th. Weekday collections will "
        "experience a delay of one day.",
        today=_date(2026, 9, 20),
    )

    assert result == {
        module.datetime.datetime(2027, 9, day): module.datetime.datetime(
            2027, 9, day + 1
        )
        for day in range(7, 11)
    }


def test_wm_com_parses_weekday_collection_delays() -> None:
    module = _get_module("wm_com")

    labor_day = module._parse_holiday_message(
        "Residential: Labor Day is on Monday, September 7th, 2026, and we will be "
        "closed. Weekday collections will experience a delay of one day. "
        "Commercial: Labor Day is on Monday, September 7th, 2026, and we will be "
        "closed. Weekday collections may experience a delay of up to one day.",
    )
    assert labor_day == {
        module.datetime.datetime(2026, 9, day): module.datetime.datetime(
            2026, 9, day + 1
        )
        for day in range(7, 12)
    }

    thanksgiving = module._parse_holiday_message(
        "Thanksgiving is on Thursday, November 26th, 2026. Weekday collections "
        "will experience a delay of one day.",
    )
    assert thanksgiving == {
        module.datetime.datetime(2026, 11, 26): module.datetime.datetime(2026, 11, 27),
        module.datetime.datetime(2026, 11, 27): module.datetime.datetime(2026, 11, 28),
    }


def test_wm_com_anchors_weekend_holiday_to_observed_weekday() -> None:
    module = _get_module("wm_com")

    # 2026-11-01 is a Sunday, observed on Monday the 2nd: the whole of that
    # week's weekday collections shift.
    sunday = module._parse_holiday_message(
        "The holiday is on Sunday, November 1st, 2026. Weekday collections "
        "will experience a delay of one day.",
    )
    assert sunday == {
        module.datetime.datetime(2026, 11, day): module.datetime.datetime(
            2026, 11, day + 1
        )
        for day in range(2, 7)
    }

    # 2026-11-07 is a Saturday, observed on Friday the 6th: only that Friday
    # is left in the week, so it is the only collection that shifts.
    saturday = module._parse_holiday_message(
        "The holiday is on Saturday, November 7th, 2026. Weekday collections "
        "will experience a delay of one day.",
    )
    assert saturday == {
        module.datetime.datetime(2026, 11, 6): module.datetime.datetime(2026, 11, 7)
    }


def test_wm_com_parses_delay_length_after_the_word_delay() -> None:
    module = _get_module("wm_com")

    numeric_after = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 will be on a delay of 2 days.",
    )
    assert numeric_after == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 26)
    }

    spelled_out = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 will experience a "
        "delay of two days.",
    )
    assert spelled_out == numeric_after

    up_to = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 may be on a delay of "
        "up to 3 days.",
    )
    assert up_to == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 27)
    }

    # The original "<n> day delay" ordering must keep working.
    numeric_before = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 will be on a 2 day delay.",
    )
    assert numeric_before == numeric_after

    # A notice with no delay length at all still yields no adjustment.
    assert (
        module._parse_holiday_message(
            "Due to the holiday, your service on 11/24/2026 may be affected.",
        )
        == {}
    )

    # "delayed by <n>" phrasing.
    delayed_by = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 will be delayed by one day.",
    )
    assert delayed_by == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 25)
    }


# Shape of a live /holidays entry whose notice carries no date of its own: the
# date and delay are only in the structured fields.
_WM_DATELESS_THANKSGIVING = {
    "holidayName": "Thanksgiving Day 2026",
    "holidayHours": (
        "Service(s) scheduled during the holiday week will be delayed by one "
        "day. Please ensure your cart(s) are accessible."
    ),
    "resiHolidayHours": (
        "Service(s) scheduled during the holiday week will be delayed by one "
        "day. Please ensure your cart(s) are accessible."
    ),
    "resiHolidayDelayType": "1 Day Delay",
    "holidayDate": "2026-11-26",
    "holidayId": "2",
}


def test_wm_com_uses_structured_holiday_date_for_dateless_notice() -> None:
    module = _get_module("wm_com")

    # The free text alone has no date to anchor on.
    assert (
        module._parse_holiday_message(_WM_DATELESS_THANKSGIVING["holidayHours"]) == {}
    )

    # Thursday and Friday of Thanksgiving week each move back a day.
    assert module._parse_holiday_entry(_WM_DATELESS_THANKSGIVING) == {
        module.datetime.datetime(2026, 11, 26): module.datetime.datetime(2026, 11, 27),
        module.datetime.datetime(2026, 11, 27): module.datetime.datetime(2026, 11, 28),
    }

    # Without a delay type, the length comes from the notice text.
    no_type = dict(_WM_DATELESS_THANKSGIVING, resiHolidayDelayType=None)
    assert module._parse_holiday_entry(no_type) == module._parse_holiday_entry(
        _WM_DATELESS_THANKSGIVING
    )

    two_days = dict(_WM_DATELESS_THANKSGIVING, resiHolidayDelayType="2 Day Delay")
    assert module._parse_holiday_entry(two_days) == {
        module.datetime.datetime(2026, 11, 26): module.datetime.datetime(2026, 11, 28),
        module.datetime.datetime(2026, 11, 27): module.datetime.datetime(2026, 11, 29),
    }


def test_wm_com_structured_holiday_without_delay_is_ignored() -> None:
    module = _get_module("wm_com")

    no_delay = dict(
        _WM_DATELESS_THANKSGIVING,
        holidayHours=(
            "Service(s) scheduled during the holiday week will not be affected. "
            "Please ensure your cart(s) are accessible."
        ),
        resiHolidayHours=None,
        resiHolidayDelayType="No Delay",
    )
    assert module._parse_holiday_entry(no_delay) == {}

    no_date = dict(_WM_DATELESS_THANKSGIVING, holidayDate=None)
    assert module._parse_holiday_entry(no_date) == {}


def test_wm_com_prefers_dated_notice_text_over_structured_fields() -> None:
    module = _get_module("wm_com")

    # When the notice names its own dates, those stay authoritative.
    dated = dict(
        _WM_DATELESS_THANKSGIVING,
        holidayHours=(
            "Due to the Thanksgiving holiday, your service on 11/27/2026 will be "
            "on a 1 day delay."
        ),
    )
    assert module._parse_holiday_entry(dated) == {
        module.datetime.datetime(2026, 11, 27): module.datetime.datetime(2026, 11, 28)
    }


def test_wm_com_fetch_applies_dateless_holiday_delay() -> None:
    module = _get_module("wm_com")
    source = module.Source(
        street="1 Example St", city="Example", state="MI", zip_code="00000"
    )

    with (
        patch.object(module.Source, "_search_account", return_value="token"),
        patch.object(
            module.Source,
            "_get_services",
            return_value=[{"serviceId": "1"}],
        ),
        patch.object(
            module.Source,
            "_get_pickup_info",
            return_value=[
                ("64 Gallon Cart Service", "MSW", module.datetime.date(2026, 11, 26)),
                ("64 Gallon Cart Service", "MSW", module.datetime.date(2026, 12, 3)),
            ],
        ),
        patch.object(
            module.Source,
            "_get_holiday_adjustments",
            side_effect=lambda _session: module._parse_holiday_entry(
                _WM_DATELESS_THANKSGIVING
            ),
        ),
    ):
        entries = source.fetch()

    assert [entry.date.isoformat() for entry in entries] == [
        "2026-11-27",
        "2026-12-03",
    ]


# Zone names as Junker publishes them for CIDIU towns, including the shapes that
# are not a plain "street + range": dedicated single-number zones, parity-only
# zones and streets whose name contains "da" or a number.
_CIDIU_ZONES = [
    ("VIA CONDOVE da civico 2 a civico 124 e da civico 1 a civico 123", 1),
    ("CORSO SUSA da 1 a 15", 2),
    ("CORSO SUSA pari da 2 a 314 dispari da 17 a 315", 3),
    ("Viale Antonio Gramsci", 4),
    ("VIA ROMA da civico 1 a civico 99 (tranne civico 51)", 5),
    ("VIA ROMA da civico 51 a civico 51", 6),
    ("Viale Bruno Radich", 7),
    ("Viale Bruno Radich 11", 8),
    ("Via Ettore Montanaro 17", 9),
    ("Via Ettore Montanaro 20", 10),
    ("Via Pietro Micca da civico 1 a civico 32", 11),
    ("Via Pietro Micca 33", 12),
    ("Via Torino civici pari", 13),
    ("Via Torino civici dispari", 14),
    ("VIA LEONARDO DA VINCI", 15),
    ("Piazza 66 Martiri", 16),
]


def _cidiu_zone(street, number):
    module = _get_module("cidiu_it")
    source = module.Source(street=street, street_number=number, city="x")
    return {i: n for n, i in _CIDIU_ZONES}[source._find_zone(_CIDIU_ZONES)]


def test_cidiu_it_matches_zone_by_range_parity_and_exception() -> None:
    assert _cidiu_zone("via condove", 2).startswith("VIA CONDOVE")
    assert _cidiu_zone("CORSO SUSA", 7) == "CORSO SUSA da 1 a 15"
    assert _cidiu_zone("CORSO SUSA", 124).startswith("CORSO SUSA pari")
    assert _cidiu_zone("CORSO SUSA", "17").startswith("CORSO SUSA pari")
    assert _cidiu_zone("VIA ROMA", 50).startswith("VIA ROMA da civico 1")
    assert _cidiu_zone("VIA ROMA", 51) == "VIA ROMA da civico 51 a civico 51"
    # Junker spells the street out where the old calendar abbreviated it.
    assert _cidiu_zone("VIALE GRAMSCI", "18") == "Viale Antonio Gramsci"


def test_cidiu_it_prefers_the_most_specific_zone() -> None:
    assert _cidiu_zone("Viale Bruno Radich", 11) == "Viale Bruno Radich 11"
    assert _cidiu_zone("Viale Bruno Radich", 5) == "Viale Bruno Radich"
    assert _cidiu_zone("Via Ettore Montanaro", 17) == "Via Ettore Montanaro 17"
    assert _cidiu_zone("Via Ettore Montanaro", 20) == "Via Ettore Montanaro 20"
    assert _cidiu_zone("Via Pietro Micca", 33) == "Via Pietro Micca 33"
    assert _cidiu_zone("Via Pietro Micca", 5).startswith("Via Pietro Micca da")


def test_cidiu_it_handles_parity_only_zones_and_street_names_with_da() -> None:
    assert _cidiu_zone("Via Torino", 4) == "Via Torino civici pari"
    assert _cidiu_zone("Via Torino", 5) == "Via Torino civici dispari"
    assert _cidiu_zone("Via Leonardo da Vinci", 3) == "VIA LEONARDO DA VINCI"
    assert _cidiu_zone("Piazza 66 Martiri", 1) == "Piazza 66 Martiri"


def test_cidiu_it_reports_unmatched_addresses() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
        SourceArgumentNotFoundWithSuggestions,
    )

    module = _get_module("cidiu_it")
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        _cidiu_zone("VIA INESISTENTE", 1)
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        _cidiu_zone("CORSO SUSA", 400)
    with pytest.raises(SourceArgAmbiguousWithSuggestions):
        module.Source(street="VIA VERDI", street_number=7, city="x")._find_zone(
            [("VIA VERDI da 1 a 10", 1), ("VIA VERDI da 5 a 15", 2)]
        )


def test_cidiu_it_fetch_maps_junker_types_to_the_previous_labels() -> None:
    module = _get_module("cidiu_it")
    from datetime import date

    from waste_collection_schedule import Collection, Icons
    from waste_collection_schedule.service.junker_app import AreaRequired

    calls = []

    class _Junker:
        def __init__(self, municipality, area=None, use_embed_url=True):
            calls.append(area)
            self._area = area

        def fetch(self):
            if self._area is None:
                raise AreaRequired(_CIDIU_ZONES)
            return [
                Collection(date(2026, 1, 1), "General waste collection"),
                Collection(date(2026, 1, 2), "Glass/Cans"),
                Collection(date(2026, 1, 3), "Something new", icon="mdi:x"),
            ]

    with patch.object(module, "Junker", _Junker):
        entries = module.Source(
            street="CORSO SUSA", street_number=124, city="Rivoli"
        ).fetch()

    assert calls == [None, 3]
    assert [e.type for e in entries] == [
        "Indifferenziato",
        "Vetro e lattine",
        "Something new",
    ]
    assert entries[1].icon == Icons.GLASS


def test_doncaster_gov_uk_picks_address_and_parses_collections() -> None:
    module = _get_module("doncaster_gov_uk")
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequired,
    )

    form = (
        '<form class="page_widget_group" data-submit_destination='
        '"/w/webpage/bin-query?webpage_subpage_id=PAG1&amp;webpage_token=abc">'
        '<input type="hidden" name="form_check" value="check1" />'
        '<label for="field_prop">Property Number or Name</label>'
        '<input name="field_prop" id="field_prop" />'
        '<label for="field_pc">Postcode</label>'
        '<input name="field_pc" id="field_pc" />'
        '<input type="submit" name="field_btn" value="Search" />'
        "</form>"
    )
    results = (
        '<a href="/w/webpage/address-collections?id=10&amp;auth=a" '
        'aria-label="View collection details, 10 High Street Doncaster DN1 1AA">x</a>'
        '<a href="/w/webpage/address-collections?id=1&amp;auth=b" '
        'aria-label="View collection details, 1 High Street Doncaster DN1 1AA">x</a>'
        '<a href="/w/webpage/address-collections?id=20&amp;auth=c" '
        'aria-label="View collection details, Rose Cottage, High Street Doncaster DN1 1AA">x</a>'
        '<a href="/w/webpage/address-collections?id=31&amp;auth=d" '
        'aria-label="View collection details, Flat 1, 5 High Street Doncaster DN1 1AA">x</a>'
        '<a href="/w/webpage/address-collections?id=32&amp;auth=e" '
        'aria-label="View collection details, Flat 2, 5 High Street Doncaster DN1 1AA">x</a>'
        "<li><a>Results 1-5 of 5 found</a></li>"
    )
    params = (
        '{"template_data":{"events":['
        '{"id":1,"title":"Refuse","date":"2026-10-15"},'
        '{"id":2,"title":"Recycling","date":"2026-10-08"},'
        '{"id":3,"title":"Green Garden Waste Collection Service","date":"2026-10-22"}'
        "]}}"
    )
    detail = f"<div data-params='{params}'></div>"

    class _Response:
        def __init__(self, payload=None):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {"data": self._payload}

    submitted: list[dict] = []
    detail_urls: list[str] = []
    state = {"results": results}

    class _Session:
        def __init__(self) -> None:
            self.headers: dict = {}

        def get(self, url, **kwargs):
            return _Response()

        def post(self, url, data=None, **kwargs):
            if "webpage_token=abc" in url:
                submitted.append(data)
                return _Response(state["results"])
            if "address-collections" in url:
                detail_urls.append(url)
                return _Response(detail)
            return _Response(form)

    with patch.object(module.requests, "Session", _Session):
        entries = module.Source(postcode="dn11aa", address="1").fetch()

        assert len(submitted) == 1
        assert submitted[0]["field_pc"] == "DN1 1AA"
        assert submitted[0]["field_prop"] == ""
        assert submitted[0]["form_check"] == "check1"
        assert submitted[0]["field_btn"] == "Search"
        # "1" must pick "1 High Street", not "10 High Street".
        assert detail_urls == [
            module.BASE_URL + "/w/webpage/address-collections?id=1&auth=b"
        ]
        assert [(e.date.isoformat(), e.type) for e in entries] == [
            ("2026-10-15", "Refuse"),
            ("2026-10-08", "Recycling"),
            ("2026-10-22", "Green Garden Waste Collection Service"),
        ]

        # House names work with different case and with or without commas.
        module.Source(postcode="DN1 1AA", address="rose cottage").fetch()
        assert detail_urls[-1].endswith("id=20&auth=c")
        module.Source(postcode="DN1 1AA", address="flat 1 5 high street").fetch()
        assert detail_urls[-1].endswith("id=31&auth=d")

        # An address matching several properties lists them instead of guessing.
        with pytest.raises(SourceArgAmbiguousWithSuggestions):
            module.Source(postcode="DN1 1AA", address="Flat").fetch()

        # An address that matches nothing lists the properties of the postcode.
        with pytest.raises(SourceArgumentNotFoundWithSuggestions):
            module.Source(postcode="DN1 1AA", address="High").fetch()

    # A result page that holds only part of the matches is searched again with
    # the house number or name, so the council filters the list.
    state["results"] = results.replace("of 5 found", "of 40 found")
    submitted.clear()
    with patch.object(module.requests, "Session", _Session):
        module.Source(postcode="DN1 1AA", address="Rose Cottage").fetch()
    assert [d["field_prop"] for d in submitted] == ["", "Rose Cottage"]

    # The council's box only matches text inside the house number or name: the
    # search sends the part before the first comma, and when that finds nothing
    # the first page is used, so an unknown address still gets suggestions.
    empty = "<li><a>Results 1-0 of 0 found</a></li>"
    original_post = _Session.post

    def _post_empty_when_filtered(self, url, data=None, **kwargs):
        if "webpage_token=abc" in url and data and data.get("field_prop"):
            submitted.append(data)
            return _Response(empty)
        return original_post(self, url, data=data, **kwargs)

    submitted.clear()
    with patch.object(_Session, "post", _post_empty_when_filtered):
        with patch.object(module.requests, "Session", _Session):
            with pytest.raises(SourceArgumentNotFoundWithSuggestions):
                module.Source(postcode="DN1 1AA", address="Flat 999, Tower").fetch()
            module.Source(postcode="DN1 1AA", address="Flat 1, 5 High Street").fetch()
    assert [d["field_prop"] for d in submitted] == [
        "",
        "Flat 999",
        "",
        "Flat 1",
    ]
    assert detail_urls[-1].endswith("id=31&auth=d")

    # The 'uprn' wording is only used when a uprn was configured.
    with pytest.raises(SourceArgumentRequired) as error:
        module.Source(postcode="DN1 1AA").fetch()
    assert "UPRN" not in str(error.value)

    # Configurations written for the old UPRN lookup get a clear message.
    with pytest.raises(SourceArgumentRequired) as error:
        module.Source(uprn="100050701118").fetch()
    assert "UPRN" in str(error.value)


@pytest.mark.parametrize(
    "number,unit,house,suffix",
    [
        (3, None, "3", None),
        ("8/1", "8", "1", None),
        ("12A", None, "12", "A"),
        ("2/12A", "2", "12", "A"),
    ],
)
def test_brisbane_address_and_published_weeks(number, unit, house, suffix):
    """Exercise unit/suffix identity and the council's dated zone algorithm."""
    from datetime import date
    from unittest.mock import MagicMock

    module = _get_module("brisbane_qld_gov_au")
    record = {
        "property_id": "synthetic",
        "unit_number": unit,
        "house_number": house,
        "house_number_suffix": suffix,
        "collection_day": "FRIDAY",
        "zone": "ZONE 1",
    }
    weeks = [
        {"week_starting": "2026-12-07", "zone": "Zone 2"},
        {"week_starting": "2026-12-14", "zone": "Zone 1"},
        {"week_starting": "2026-12-28", "zone": "Zone 1"},
    ]
    session = MagicMock()
    session.get.return_value.json.side_effect = [
        {"total_count": 1, "results": [record]},
        {"total_count": 3, "results": weeks},
    ]
    with (
        patch.object(module.requests, "Session") as factory,
        patch.object(module, "date") as clock,
    ):
        factory.return_value.__enter__.return_value = session
        clock.today.return_value = date(2026, 12, 5)
        clock.fromisoformat.side_effect = date.fromisoformat
        entries = module.Source("Example", "Test St", number).fetch()
    assert [(e.date, e.type) for e in entries] == [
        (date(2026, 12, 11), "Rubbish"),
        (date(2026, 12, 11), "Garden"),
        (date(2026, 12, 18), "Rubbish"),
        (date(2026, 12, 18), "Recycling"),
        (date(2027, 1, 1), "Rubbish"),
        (date(2027, 1, 1), "Recycling"),
    ]
    assert session.get.call_count == 2


def test_brisbane_missing_ambiguous_and_unit_identity():
    from unittest.mock import MagicMock

    module = _get_module("brisbane_qld_gov_au")
    record = {
        "property_id": "synthetic",
        "unit_number": "8",
        "house_number": "1",
        "house_number_suffix": None,
        "collection_day": "TUESDAY",
        "zone": "ZONE 1",
    }
    session = MagicMock()
    with patch.object(module.requests, "Session") as factory:
        factory.return_value.__enter__.return_value = session
        session.get.return_value.json.return_value = {
            "total_count": 1,
            "results": [record],
        }
        with pytest.raises(module.SourceArgumentNotFoundWithSuggestions):
            module.Source("Example", "Test Rd", "1").fetch()
        session.get.return_value.json.return_value = {
            "total_count": 2,
            "results": [record, {**record, "collection_day": "FRIDAY"}],
        }
        with pytest.raises(module.SourceArgAmbiguousWithSuggestions):
            module.Source("Example", "Test Rd", "8/1").fetch()

        # Duplicate records that agree on the schedule are not ambiguous.
        session.get.return_value.json.side_effect = [
            {
                "total_count": 2,
                "results": [record, {**record, "property_id": "duplicate"}],
            },
            {
                "total_count": 1,
                "results": [{"week_starting": "2099-01-05", "zone": "Zone 1"}],
            },
        ]
        entries = module.Source("Example", "Test Rd", "8/1").fetch()
        assert [e.type for e in entries] == ["Rubbish", "Recycling"]


def test_brisbane_pagination_and_upstream_errors():
    from unittest.mock import MagicMock

    import requests

    module = _get_module("brisbane_qld_gov_au")
    session = MagicMock()
    session.get.return_value.json.side_effect = [
        {"total_count": 101, "results": [{}] * 100},
        {"total_count": 101, "results": [{}]},
    ]
    assert len(list(module._records(session, "dataset", "filter", "field"))) == 101
    assert session.get.call_args.kwargs["params"]["offset"] == 100
    session.get.return_value.raise_for_status.side_effect = requests.HTTPError(
        "upstream"
    )
    with pytest.raises(requests.HTTPError):
        list(module._records(session, "dataset", "filter", "field"))
