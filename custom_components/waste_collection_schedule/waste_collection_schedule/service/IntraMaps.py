"""
IntraMaps API Client Library.

This module provides a structured, production-ready interface for interacting
with IntraMaps GIS web services. It handles the multi-step handshake required
to resolve physical addresses into internal database keys and map selections.

Typical workflow:
    1. Initialize IntraMapsClientConfig with base URL and Project ID.
    2. Create an IntraMapsClient instance (preferably using a context manager).
    3. Call select_address() to perform the search and selection in one step.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from waste_collection_schedule import response_shape
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.preprocessors import Preprocessor
from waste_collection_schedule.retrievers import RetrieverFunc

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

# --- Custom Exception Hierarchy ---


class IntraMapsError(Exception):
    """Base exception class for all IntraMaps-related failures."""


class IntraMapsSessionError(IntraMapsError):
    """Raised when the client fails to establish or maintain a session token."""


class IntraMapsSearchError(IntraMapsError):
    """Raised when an address lookup fails or returns zero matches."""


# --- Configuration ---


@dataclass(frozen=True)
class MapsClientConfig:
    """
    Configuration schema for the IntraMaps Client.

    Attributes:
        base_url: The root URL of the IntraMaps server (e.g., https://maps.example.gov).
        instance: The software instance version/path (default: "IntraMaps23A").
        project: The UUID of the specific map project.
        config_id: The configuration UUID (often remains 0s).
        app_type: The IntraMaps application module (default: "MapBuilder").
        default_selection_layer: Fallback layer ID if the search result doesn't provide one.
        default_map_key: Fallback map key if the search result doesn't provide one.
        timeout_s: Request timeout in seconds.
        retries: Number of automatic retries for transient 5xx errors.
    """

    base_url: str
    instance: str = "IntraMaps23A"
    project: str = "1917ad36-6a1d-4145-9eeb-736f8fa9646d"
    config_id: str = "00000000-0000-0000-0000-000000000000"
    app_type: str = "MapBuilder"
    dataset_code: str = ""
    include_disabled_modules: bool = True

    # Lite config support (required by some SaaS-hosted instances)
    lite_config_id: str = ""

    # Override to select a specific module instead of auto-discovering
    module_id: str = ""

    # Selection layer filter for search queries
    selection_layer_filter: str = ""

    # Defaults for selection logic
    default_selection_layer: str = "9f256a90-46da-4519-9d0e-d3d1b4e8c462"
    default_map_key: str = "11865430"

    # Connection management
    timeout_s: int = 25
    retries: int = 3
    user_agent: str = "IntraMapsClient/2.0 (Production)"


# --- Client ---


class MapsClient:
    """
    A stateful client for the IntraMaps API.

    This client manages the 'X-IntraMaps-Session' token, discovers form metadata
    automatically, and provides high-level methods for address resolution.
    """

    def __init__(self, config: MapsClientConfig):
        """Initialize the client with a specific configuration and session pool."""
        self.cfg = config
        self.log = logging.getLogger(__name__)
        self._session = self._build_session()

        # Cached state to avoid redundant API calls
        self.intramaps_session: str | None = None
        self._module_id: str | None = None
        self._address_form_template_id: str | None = None

    def _build_session(self) -> requests.Session:
        """
        Configure the underlying requests Session with retry logic and standard headers.

        Returns:
            A configured requests.Session object.
        """
        session = requests.Session()

        # Define retry behavior for flaky network conditions or server overload
        retry_strategy = Retry(
            total=self.cfg.retries,
            backoff_factor=1,  # Exponential backoff (1s, 2s, 4s...)
            status_forcelist=[429, 500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        # Set persistent headers required by the IntraMaps Web API
        session.headers.update(
            {
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/json",
                "User-Agent": self.cfg.user_agent,
                "X-Requested-With": "XMLHttpRequest",
                "Origin": self.cfg.base_url.rstrip("/"),
                "Referer": f"{self.cfg.base_url.rstrip('/')}/",
            }
        )
        return session

    def _url(self, path: str) -> str:
        """Build a full URL including the instance version."""
        base = self.cfg.base_url.rstrip("/")
        return f"{base}/{self.cfg.instance}{path}"

    def ensure_session(self, force: bool = False) -> str:
        """
        Handshakes with the Projects endpoint to get a Session Token.

        This is the first step in the IntraMaps lifecycle. It also extracts the
        primary Module ID needed for subsequent form lookups.

        Args:
            force: If True, ignores cached session and requests a new one.

        Returns:
            The session token string.
        """
        if self.intramaps_session and self._module_id and not force:
            return self.intramaps_session

        self.log.debug("Initializing new IntraMaps session...")

        params = {
            "configId": self.cfg.config_id,
            "appType": self.cfg.app_type,
            "project": self.cfg.project,
            "datasetCode": self.cfg.dataset_code,
            "includeDisabledModules": str(self.cfg.include_disabled_modules).lower(),
        }
        if self.cfg.lite_config_id:
            params["liteConfigId"] = self.cfg.lite_config_id

        try:
            r = self._session.post(
                self._url("/ApplicationEngine/Projects/"),
                params=params,
                timeout=self.cfg.timeout_s,
            )
            r.raise_for_status()

            # Extract token from headers; IntraMaps uses this instead of standard cookies
            ims = r.headers.get("X-IntraMaps-Session")
            if not ims:
                raise IntraMapsSessionError(
                    "Response missing 'X-IntraMaps-Session' header."
                )

            self.intramaps_session = ims.strip()

            # Use configured module_id if provided, otherwise discover from project
            if self.cfg.module_id:
                self._module_id = self.cfg.module_id
            else:
                data = r.json()
                modules = data.get("moduleList") or data.get("modules") or []
                if not modules or not isinstance(modules, list):
                    raise IntraMapsSessionError(
                        "No modules found in project configuration."
                    )

                self._module_id = modules[0].get("id")
                if not self._module_id:
                    raise IntraMapsSessionError(
                        "Module list found but first module has no ID."
                    )

            return self.intramaps_session

        except requests.RequestException as e:
            raise IntraMapsSessionError(f"Failed to connect to IntraMaps: {e}") from e

    def _get_form_template_id(self) -> str:
        """
        Discovers the specific 'FullText' search form ID from the module config.

        IntraMaps requires a specific 'TemplateId' for address searches, which
        can vary by project. This method crawls the forms list to find the best match.
        """
        if self._address_form_template_id:
            return self._address_form_template_id

        self.ensure_session()

        url = self._url("/ApplicationEngine/Modules/")
        params = {"IntraMapsSession": self.intramaps_session}
        payload = {
            "module": self._module_id,
            "includeWktInSelection": True,
            "includeBasemaps": False,
        }

        r = self._session.post(
            url, params=params, json=payload, timeout=self.cfg.timeout_s
        )
        r.raise_for_status()

        forms = r.json().get("forms", [])

        # Logic: Find a form named 'Address' with subtype 'FullText'.
        # Fall back to any 'FullText' form if an explicit 'Address' form isn't found.
        match = next(
            (
                f
                for f in forms
                if f.get("name", "").lower() == "address"
                and f.get("subType", "").lower() == "fulltext"
            ),
            None,
        )

        if not match:
            match = next(
                (f for f in forms if f.get("subType", "").lower() == "fulltext"), None
            )

        if not match or not match.get("templateId"):
            raise IntraMapsSessionError(
                "Could not identify a valid FullText address form template."
            )

        template_id = str(match["templateId"])
        self._address_form_template_id = template_id
        return template_id

    def search_address(self, address: str, suburb: str | None = None) -> dict[str, Any]:
        """
        Perform a full-text search for an address string.

        Args:
            address: The address string to look up (e.g., '20 Settlers Ave').
            suburb: Optional suburb name to prefer in results when multiple
                    matches are returned (case-insensitive).

        Returns:
            The dictionary representing the first match found by the server.
        """
        form_id = self._get_form_template_id()

        params = {
            "infoPanelWidth": "0",
            "mode": "Refresh",
            "form": form_id,
            "resubmit": "false",
            "IntraMapsSession": self.intramaps_session,
        }
        if self.cfg.selection_layer_filter:
            params["selectionLayersFilter"] = self.cfg.selection_layer_filter

        self.log.info(f"Searching address: {address}")
        r = self._session.post(
            self._url("/ApplicationEngine/Search/"),
            params=params,
            json={"fields": [address]},
            timeout=self.cfg.timeout_s,
        )
        r.raise_for_status()

        results = r.json().get("fullText", [])
        if not results:
            raise IntraMapsSearchError(f"No results found for address: {address}")

        results = self._matching_results(results, address)
        if not results:
            raise IntraMapsSearchError(f"No exact match found for address: {address}")

        # If a suburb is provided, prefer results that mention it
        if suburb and suburb.strip():
            suburb_lower = suburb.strip().casefold()
            for result in results:
                display = str(result.get("displayValue", "")).casefold()
                if suburb_lower in display:
                    return result

        return results[0]

    @staticmethod
    def _matching_results(
        results: list[dict[str, Any]], address: str
    ) -> list[dict[str, Any]]:
        """Order the matches by how well they fit, dropping other house numbers.

        The search matches substrings, so "6 Paterson Street" also returns
        "56 Paterson Street", and may list it first. A result that only contains
        the address behind a further digit is another property. Results starting
        with the address come first; the server's order is kept otherwise.
        """
        wanted = " ".join(address.split()).casefold()
        if not wanted[:1].isdigit():
            return results
        starting, others = [], []
        for result in results:
            display = " ".join(str(result.get("displayValue", "")).split()).casefold()
            if display.startswith(wanted):
                starting.append(result)
            elif wanted not in display or re.search(
                rf"(?<!\d){re.escape(wanted)}", display
            ):
                others.append(result)
        return starting + others

    def select_address(self, address: str, suburb: str | None = None) -> dict[str, Any]:
        """
        Orchestrates the full search-and-select workflow.

        This finds the address, extracts the database keys, and then tells the
        IntraMaps engine to 'Select' that feature on the map.

        Args:
            address: The target address.

        Returns:
            A result dictionary containing success status and the final API response.
        """
        result = self.search_address(address, suburb)

        # Extract required keys. GIS APIs often use inconsistent casing (dbkey vs dbKey).
        db_key = self._get_case_insensitive(result, "dbKey")
        if not db_key:
            raise IntraMapsSearchError("Search result missing critical 'dbKey'.")

        selection_layer = (
            self._get_case_insensitive(result, "selectionLayer")
            or self._get_case_insensitive(result, "selectionLayerId")
            or self.cfg.default_selection_layer
        )

        map_key = (
            self._get_case_insensitive(result, "mapKey") or self.cfg.default_map_key
        )

        payload = {
            "selectionLayer": str(selection_layer),
            "mapKey": str(map_key),
            "infoPanelWidth": -350,
            "mode": "Refresh",
            "dbKey": str(db_key),
            "zoomType": "current",
        }

        self.log.debug(f"Setting map selection for dbKey: {db_key}")
        r = self._session.post(
            self._url("/ApplicationEngine/Search/Refine/Set"),
            params={"IntraMapsSession": self.intramaps_session},
            json=payload,
            timeout=self.cfg.timeout_s,
        )
        r.raise_for_status()

        return {
            "status": "success",
            "dbKey": db_key,
            "response": (
                r.json()
                if "application/json" in r.headers.get("Content-Type", "")
                else r.text
            ),
        }

    @staticmethod
    def _get_case_insensitive(data: dict[str, Any], key: str) -> Any | None:
        """Safely retrieves a value from a dictionary regardless of key casing."""
        k_lower = key.lower()
        for k, v in data.items():
            if k.lower() == k_lower:
                return v
        return None

    def __enter__(self) -> MapsClient:
        """Supports the 'with' statement for automatic resource cleanup."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Close the underlying network session when exiting the context."""
        self._session.close()


# --- Integration API Client ---


@dataclass(frozen=True)
class IntegrationClientConfig:
    """Configuration for the IntraMaps Integration (REST/apikey) API."""

    base_url: str
    instance: str = "IntraMaps23A"
    api_key: str = ""
    config_id: str = "00000000-0000-0000-0000-000000000000"
    project: str = ""
    timeout_s: int = 25


class IntegrationClient:
    """Client for the IntraMaps Integration API (apikey-authenticated REST)."""

    def __init__(self, config: IntegrationClientConfig):
        self.cfg = config

    def _url(self, path: str) -> str:
        base = self.cfg.base_url.rstrip("/")
        return f"{base}/{self.cfg.instance}/ApplicationEngine/Integration/api{path}"

    def _headers(self) -> dict[str, str]:
        h: dict[str, str] = {}
        if self.cfg.api_key:
            h["Authorization"] = f"apikey {self.cfg.api_key}"
        return h

    def search(self, form_id: str, fields: str) -> dict[str, str]:
        """Search using an Integration API form.

        Returns a name→value dict from the first result.
        """
        params: dict[str, str] = {
            "configId": self.cfg.config_id,
            "form": form_id,
            "fields": fields,
        }
        if self.cfg.project:
            params["project"] = self.cfg.project

        r = requests.get(
            self._url("/search/"),
            params=params,
            headers=self._headers(),
            timeout=self.cfg.timeout_s,
        )
        r.raise_for_status()
        results = r.json()

        if not results or not results[0]:
            raise IntraMapsSearchError(f"No results found for: {fields}")

        return {item["name"]: item["value"] for item in results[0]}

    def search_all(self, form_id: str, fields: str) -> list[dict[str, str]]:
        """Search returning all results as a list of name→value dicts."""
        params: dict[str, str] = {
            "configId": self.cfg.config_id,
            "form": form_id,
            "fields": fields,
        }
        if self.cfg.project:
            params["project"] = self.cfg.project

        r = requests.get(
            self._url("/search/"),
            params=params,
            headers=self._headers(),
            timeout=self.cfg.timeout_s,
        )
        r.raise_for_status()
        results = r.json()

        if not results:
            raise IntraMapsSearchError(f"No results found for: {fields}")

        return [{item["name"]: item["value"] for item in result} for result in results]

    def reproject(
        self, x: float, y: float, epsg_in: str, epsg_out: str
    ) -> dict[str, Any]:
        """Reproject coordinates between coordinate systems."""
        params = {
            "configId": self.cfg.config_id,
            "project": self.cfg.project,
            "x": str(x),
            "y": str(y),
            "epsg": epsg_in,
            "epsgout": epsg_out,
        }
        r = requests.get(
            self._url("/Reproject"),
            params=params,
            headers=self._headers(),
            timeout=self.cfg.timeout_s,
        )
        r.raise_for_status()
        return r.json()


# --- Helpers ---


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
# IntraMaps needs a stateful, multi-request handshake (session token -> module ->
# form template -> search -> select) before any data comes back. The split:
#
#     retrieve = IntraMapsRetriever(CONFIG, address="address")
#     parse    = IntraMapsPanelParser()        # -> [{"column", "value"}, ...]
#
# IntraMapsRetriever drives the whole stateful handshake and returns the *raw*
# infoPanels response. IntraMapsPanelParser turns that raw response into column /
# value field records (no I/O — it runs against a cached response too). Turning a
# field's value ("Every Friday", "Friday Next Week") into dates is council
# specific, so that stays in the source's preprocessor.
# --------------------------------------------------------------------------- #


class IntraMapsRetriever(RetrieverFunc):
    """Run the IntraMaps session handshake and return the raw infoPanels response.

    Args:
        config: A fully-populated :class:`MapsClientConfig` for the council.
        address: ``source.params`` field name holding the address string.
        suburb: Optional ``source.params`` field name to disambiguate matches.
        clean: Optional function applied to the address before searching, for a
            council whose search rejects part of what users enter.
    """

    def __init__(
        self,
        config: MapsClientConfig,
        address: str = "address",
        suburb: str | None = None,
        clean: Callable[[str], str] | None = None,
    ):
        self.config = config
        self.address = address
        self.suburb = suburb
        self.clean = clean

    def __call__(self, source: BaseSource) -> dict[str, Any]:
        addr = source.params[self.address]
        suburb = source.params.get(self.suburb) if self.suburb else None
        try:
            with MapsClient(self.config) as client:
                result = client.select_address(
                    self.clean(addr) if self.clean else addr, suburb
                )
        except IntraMapsError as e:
            raise SourceArgumentNotFound(self.address, addr) from e

        response = result.get("response")
        return response if isinstance(response, dict) else {}


def _panel_fields(response: dict[str, Any], panel_key: str) -> list[dict[str, Any]]:
    """The raw ``infoPanels > panel > feature > fields`` list (single traversal).

    The one place that knows the IntraMaps response nesting. The pipeline parser
    and the legacy ``extract_panel_fields`` adapter both build on this so the
    structure is described once.
    """
    return (
        (response or {})
        .get("infoPanels", {})
        .get(panel_key, {})
        .get("feature", {})
        .get("fields", [])
    )


class IntraMapsPanelParser(Parser["list[dict[str, str]]"]):
    """Extract ``{"column", "value"}`` field records from an infoPanels response.

    Keys each field by its ``value.column`` (the stable machine name councils
    filter on) rather than its display caption.
    """

    def __init__(self, panel: str = "info1"):
        self.panel = panel

    def __call__(
        self, response: dict[str, Any], source: BaseSource | None = None
    ) -> list[dict[str, str]]:
        response_shape.expect(
            isinstance(response, dict) and "infoPanels" in response,
            source_name=response_shape.source_name(source),
            detail="IntraMaps response has no 'infoPanels'",
            raw=response,
        )
        records: list[dict[str, str]] = []
        for field in _panel_fields(response, self.panel):
            value = field.get("value", {})
            if isinstance(value, dict):
                records.append(
                    {
                        "column": value.get("column", ""),
                        "value": value.get("value", ""),
                    }
                )
        return records


class PanelFieldSet(Preprocessor[Any, "dict[str, str]"]):
    """Collapse a panel's ``{"column", "value"}`` records into one field set.

    Both panel parsers emit one record per field, which is what a council whose
    every field stands on its own wants: a ``describe()`` reads the column, reads
    its value, and yields that round's schedule. Some councils split one round
    across two fields, though: a flag saying the address has the service and a
    separate field naming the day it runs on. No per-record step can see both at
    once, so this yields the whole panel as a single ``{column: value}`` mapping
    instead, one record for the address::

        parse = IntegrationPanelParser()
        preprocess = Compose(PanelFieldSet(), RecurrenceExpander(_describe))

    A repeated column keeps its last value, matching the flat name→value dict
    the Integration API's own client builds.
    """

    def __call__(
        self, records: Any, source: BaseSource | None = None
    ) -> list[dict[str, str]]:
        return [{r.get("column", ""): r.get("value", "") for r in records}]


def extract_panel_fields(
    response: dict[str, Any], panel_key: str = "info1"
) -> dict[str, str]:
    """Extract a name→value dict from an IntraMaps infoPanels response.

    Legacy adapter for the ~7 hand-written sources that predate
    :class:`IntraMapsPanelParser`; both share :func:`_panel_fields`.
    """
    result: dict[str, str] = {}
    for field in _panel_fields(response, panel_key):
        name = field.get("name") or field.get("caption", "")
        value = field.get("value", {})
        if isinstance(value, dict):
            result[name] = value.get("value", "")
        elif isinstance(value, str):
            result[name] = value
    return result


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture) — Integration API
#
# A second, unrelated IntraMaps flow: an apikey-authenticated REST API (no
# session handshake) rather than the stateful MapsClient session. The shape is
# still a two-step handshake for most councils:
#
#     retrieve = IntegrationClientRetriever(CONFIG, search_form=..., details_form=...)
#     parse    = IntegrationPanelParser()       # -> [{"column", "value"}, ...]
#
# Step 1 (search_form) resolves the address (or, via ``geocode``, reprojected
# coordinates) to a "mapkey,dbkey" pair; step 2 (details_form) fetches the
# actual collection-day fields keyed by that pair. Some councils skip step 2
# entirely: their one form both resolves the location AND returns the
# collection fields directly (melvillecity_com_au.py), so ``details_form`` is
# optional. IntegrationPanelParser turns the client's flat name→value dict into
# the same {"column", "value"} record shape IntraMapsPanelParser produces, so a
# source's _describe() reads identically regardless of which IntraMaps flow
# it's built on.
# --------------------------------------------------------------------------- #


def nominatim_reproject(
    address: str,
    epsg_out: str,
    *,
    country_codes: str | None = None,
    nominatim_url: str = "https://nominatim.openstreetmap.org/search",
    user_agent: str = "hacs_waste_collection_schedule",
    timeout_s: int = 30,
) -> Callable[[BaseSource, IntegrationClient], str]:
    """Build a ``geocode`` callable: free-text address -> reprojected "x,y".

    A reusable helper for the (rare) Integration API council whose search form
    expects map coordinates rather than an address string. Geocodes
    ``source.params[address]`` via Nominatim, then reprojects the result via
    the Integration API's own ``Reproject`` endpoint into the CRS the search
    form expects (``epsg_out``, e.g. ``"epsg:7850"`` for a state-plane grid).

    Kept out of :class:`IntegrationClientRetriever` itself: the retriever stays
    a plain two-step REST client for every council, and only a source that
    actually needs a geocode step passes one in::

        retrieve = IntegrationClientRetriever(
            CONFIG,
            search_form=WASTE_FORM_ID,
            geocode=nominatim_reproject("address", epsg_out="epsg:7850", country_codes="au"),
        )
    """

    def _geocode(source: BaseSource, client: IntegrationClient) -> str:
        query = source.params[address]
        params: dict[str, str] = {"q": query, "format": "json", "limit": "1"}
        if country_codes:
            params["countrycodes"] = country_codes
        r = source.session.get(
            nominatim_url,
            params=params,
            headers={"User-Agent": user_agent},
            timeout=timeout_s,
        )
        r.raise_for_status()
        results = r.json()
        if not results:
            raise SourceArgumentNotFound(address, query)

        lat = float(results[0]["lat"])
        lng = float(results[0]["lon"])
        proj = client.reproject(lng, lat, "epsg:4326", epsg_out)
        return f"{proj['x']},{proj['y']}"

    return _geocode


def _normalise_address(text: str) -> str:
    """Loosely normalise an address string for an exact-match comparison."""
    return text.lower().replace(" ", "").replace(",", "")


class IntegrationClientRetriever(RetrieverFunc):
    """Run the IntraMaps Integration API search -> [select] -> details flow.

    Args:
        config: A fully-populated :class:`IntegrationClientConfig` for the
            council.
        search_form: Form id for the initial search request.
        address: ``source.params`` field name holding the search string (a
            street address). Ignored when ``geocode`` is supplied.
        details_form: Form id for a follow-up request keyed by the
            ``mapkey``/``dbkey`` the search result returns. Omit it when the
            search form itself already returns the collection-day fields (no
            separate details step; see melvillecity_com_au.py).
        geocode: Optional ``(source, client) -> str`` replacing the plain
            address string as the search field value, for a council whose
            search form expects something else (e.g. reprojected
            coordinates — see :func:`nominatim_reproject`).
        match_field: Optional result field name (e.g. ``"Address"``) used to
            disambiguate multiple search candidates. When set, every candidate
            is fetched (``search_all``) instead of just the first, and the one
            whose ``match_field`` value normalises to the same address as
            ``source.params[address]`` is selected; no exact match raises
            :class:`SourceArgumentNotFoundWithSuggestions` naming the
            candidate addresses.
    """

    def __init__(
        self,
        config: IntegrationClientConfig,
        search_form: str,
        address: str = "address",
        details_form: str | None = None,
        geocode: Callable[[BaseSource, IntegrationClient], str] | None = None,
        match_field: str | None = None,
    ):
        self.config = config
        self.search_form = search_form
        self.address = address
        self.details_form = details_form
        self.geocode = geocode
        self.match_field = match_field

    def __call__(self, source: BaseSource) -> dict[str, str]:
        client = IntegrationClient(self.config)
        addr = str(source.params.get(self.address, ""))
        search_value: str = self.geocode(source, client) if self.geocode else addr

        try:
            if self.match_field:
                candidates = client.search_all(self.search_form, search_value)
                result = self._select_exact(candidates, addr)
            else:
                result = client.search(self.search_form, search_value)
        except IntraMapsSearchError as e:
            raise SourceArgumentNotFound(self.address, addr) from e

        if not self.details_form:
            return result

        mapkey = result.get("mapkey")
        dbkey = result.get("dbkey")
        if not mapkey or not dbkey:
            raise IntraMapsSearchError("Search result missing mapkey/dbkey.")
        return client.search(self.details_form, f"{mapkey},{dbkey}")

    def _select_exact(
        self, candidates: list[dict[str, str]], addr: str
    ) -> dict[str, str]:
        normalised = _normalise_address(addr)
        options: list[str] = []
        for candidate in candidates:
            value = candidate.get(self.match_field or "", "")
            options.append(value)
            if _normalise_address(value) == normalised:
                return candidate
        raise SourceArgumentNotFoundWithSuggestions(self.address, addr, options)


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture) — Integration widget
#
# A third flow, for the council that embeds IntraMaps' bin-lookup widget rather
# than publishing a static Integration API config:
#
#     retrieve = IntegrationWidgetRetriever(CONFIG)
#     parse    = IntraMapsPanelParser()          # the stateful flow's parser
#
# The credentials are scraped from the widget script (they rotate), the search
# resolves an address to a mapkey/dbkey pair, and the collection fields come
# from a MapBuilder selection made inside a session, so the response is the same
# infoPanels payload the stateful flow returns.
# --------------------------------------------------------------------------- #

# A browser User-Agent: these councils' IIS front end rejects a default one.
_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
)

# Abbreviated street types as an Australian/New Zealand property register
# stores them ("23 Bakana LP LANDSDALE"), against the words users type.
STREET_TYPE_ABBREVIATIONS = {
    "ST": "STREET",
    "RD": "ROAD",
    "DR": "DRIVE",
    "DRV": "DRIVE",
    "AVE": "AVENUE",
    "AV": "AVENUE",
    "LP": "LOOP",
    "PL": "PLACE",
    "BVD": "BOULEVARD",
    "BLVD": "BOULEVARD",
    "CL": "CLOSE",
    "CT": "COURT",
    "CRES": "CRESCENT",
    "CR": "CRESCENT",
    "CIR": "CIRCLE",
    "CCT": "CIRCUIT",
    "GTE": "GATE",
    "PDE": "PARADE",
    "TCE": "TERRACE",
    "HWY": "HIGHWAY",
    "GRV": "GROVE",
    "GR": "GROVE",
    "LN": "LANE",
    "SQ": "SQUARE",
    "ESP": "ESPLANADE",
    "PWY": "PARKWAY",
    "PKWY": "PARKWAY",
    "GDNS": "GARDENS",
}


def expand_street_types(address: str) -> str:
    """An address as a comparison key: upper case, street type spelled out.

    Applied to both sides of a comparison, so "23 Bakana Loop, Landsdale"
    matches the register's "23 Bakana LP LANDSDALE" (#6873).
    """
    tokens = address.upper().replace(",", " ").split()
    return " ".join(STREET_TYPE_ABBREVIATIONS.get(t, t) for t in tokens)


def shortened_queries(address: str, limit: int = 2) -> list[str]:
    """Progressively shorter search terms, for a register that found nothing.

    A strict register returns no candidates at all for a spelled-out street
    type or an appended suburb, but happily lists them for "23 Bakana". Each
    term drops one trailing token, never cutting below "<number> <name>" and
    never ending on a street type (which is the part the register disagrees
    about).
    """
    tokens = address.upper().replace(",", " ").split()
    queries = []
    for cut in range(len(tokens) - 1, 0, -1):
        head = tokens[:cut]
        if len(head) < 2:
            break
        if head[-1] in STREET_TYPE_ABBREVIATIONS or head[-1] in set(
            STREET_TYPE_ABBREVIATIONS.values()
        ):
            continue
        queries.append(" ".join(head))
    return queries[:limit]


def _header(headers: Any, name: str) -> str | None:
    """Case-insensitive header lookup.

    ``requests``' own ``CaseInsensitiveDict`` handles this for a live response,
    but the offline-fixture replay layer (``tests/cassette.py``) serves a plain
    ``dict`` keyed by whatever case the server sent, so a bare ``.get(name)``
    would only work live.
    """
    name_lower = name.lower()
    for key, value in headers.items():
        if key.lower() == name_lower:
            return value
    return None


@dataclass(frozen=True)
class IntegrationWidgetConfig:
    """Configuration for a council on the IntraMaps bin-lookup widget.

    Attributes:
        page_url: the council page embedding the widget, where the credentials
            are scraped from.
        base_url: the root URL of the IntraMaps server.
        instance: the software instance path (SaaS: ``spatial/intramaps``).
        map_project: UUID of the MapBuilder project the selection runs in.
            Distinct from the widget's own (scraped) project name, which names
            the *search* form's project.
        map_module: UUID of the module to initialise in the session.
        selection_layer: the layer a property is selected on.
        app_type: the IntraMaps application module.
        script_match: substring identifying the widget script on the page.
        timeout_s: request timeout in seconds.
        user_agent: User-Agent sent on every request.
    """

    page_url: str
    base_url: str
    instance: str = "spatial/intramaps"
    map_project: str = ""
    map_module: str = ""
    selection_layer: str = "Property"
    app_type: str = "MapBuilder"
    script_match: str = "widget.js"
    timeout_s: int = 25
    user_agent: str = _BROWSER_USER_AGENT


@dataclass(frozen=True)
class WidgetCredentials:
    """The rotating Integration API credentials a widget script carries."""

    api_url: str
    api_key: str
    form_id: str
    config_id: str
    project_name: str


_WIDGET_CONSTANTS = (
    ("api_url", re.compile(r'const\s+API_URL\s*=\s*"(.*?Search/)";')),
    ("api_key", re.compile(r'const\s+API_KEY\s*=\s*"(.*?)";')),
    ("form_id", re.compile(r'const\s+FORM_ID\s*=\s*"(.*?)";')),
    ("config_id", re.compile(r'const\s+CONFIG_ID\s*=\s*"(.*?)";')),
    ("project_name", re.compile(r'const\s+PROJECT_NAME\s*=\s*"(.*?)";')),
)


def scrape_widget_credentials(
    session: requests.Session,
    config: IntegrationWidgetConfig,
    argument: str = "address",
) -> WidgetCredentials:
    """Read a widget's Integration API credentials off the council's own page.

    There is no static config to declare for these councils: the widget script
    embeds a freshly generated api key, form id, config id and project name, so
    they are scraped on every fetch. ``argument`` names the source argument a
    layout change is reported against.
    """
    r = session.get(config.page_url)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    script = soup.find(
        "script",
        {"src": lambda x: bool(x and config.script_match in x)},  # type: ignore[dict-item]
    )
    if not isinstance(script, Tag):
        raise SourceArgumentNotFound(
            argument,
            "",
            "the council's bin-lookup page could not be parsed "
            "(it may have changed layout)",
        )
    script_url = script["src"]
    if isinstance(script_url, list):
        script_url = script_url[0]
    if script_url.startswith("//"):
        script_url = "https:" + script_url

    r = session.get(script_url)
    r.raise_for_status()

    values: dict[str, str] = {}
    for key, pattern in _WIDGET_CONSTANTS:
        match = pattern.search(r.text)
        if not match:
            raise SourceArgumentNotFound(
                argument,
                "",
                f"could not find {key} in the council's widget script "
                "(it may have changed layout)",
            )
        values[key] = match.group(1)
    return WidgetCredentials(**values)


class IntegrationWidgetRetriever(RetrieverFunc):
    """Run the Integration widget search -> MapBuilder session -> selection flow.

    The third IntraMaps flow, for a council that embeds IntraMaps' own
    bin-lookup *widget* in its website rather than exposing a static Integration
    API config. Two things follow from that:

    * The credentials rotate, so there is nothing to declare: the api key, form
      id, config id and project name are read out of the ``widget.js`` the
      council's page embeds (:func:`scrape_widget_credentials`) on every fetch.
    * The widget's search form resolves an address to a ``mapkey``/``dbkey``
      pair but serves no collection fields itself. Those come from the
      MapBuilder ``Integration/set`` selection endpoint, which needs a session:
      GET ``Projects/`` for an ``X-IntraMaps-Session`` token, POST ``Modules/``
      to initialise the module, then POST the selection. The response is the
      same raw ``infoPanels`` payload :class:`IntraMapsPanelParser` reads, so a
      source on this flow parses exactly like one on the stateful flow.

    Every request goes through a plain ``requests`` session rather than the
    shared curl_cffi ``source.session``: these councils' IIS/ASP.NET
    Modules-init endpoint answers a bare HTTP 500 under Chrome's TLS/HTTP2
    fingerprint. That is the same reason :class:`MapsClient` keeps its own
    private ``requests.Session``.

    The register search is strict about how an address is written, so this
    matches candidates on :func:`expand_street_types` (the council stores
    ``23 Bakana LP``, users type ``23 Bakana Loop``) and retries a search that
    found nothing with the progressively shorter terms
    :func:`shortened_queries` builds, whose candidates then feed the
    suggestions on a miss (#6873). Both are unconditional: neither can turn a
    match into a different match, only a miss into a hit.

    Args:
        config: the council's :class:`IntegrationWidgetConfig`.
        address: ``source.params`` field name holding the street address.
        match_field: search-result field naming each candidate's address.
    """

    def __init__(
        self,
        config: IntegrationWidgetConfig,
        address: str = "address",
        match_field: str = "Address",
    ):
        self.config = config
        self.address = address
        self.match_field = match_field

    def _url(self, path: str) -> str:
        base = self.config.base_url.rstrip("/")
        return f"{base}/{self.config.instance}/ApplicationEngine/{path}"

    def __call__(self, source: BaseSource) -> dict[str, Any]:
        addr = str(source.params[self.address])

        session = requests.Session()
        session.headers.update({"User-Agent": self.config.user_agent})

        credentials = scrape_widget_credentials(session, self.config, self.address)

        results = self._search(session, credentials, addr)
        if not results:
            for reduced in shortened_queries(addr):
                results = self._search(session, credentials, reduced)
                if results:
                    break
        if not results:
            raise SourceArgumentNotFound(self.address, addr)

        dbkey, mapkey = self._select(results, addr)
        intramaps_session = self._open_session(session, credentials, addr)
        self._initialise_module(session, intramaps_session)
        return self._select_feature(session, intramaps_session, dbkey, mapkey)

    def _search(
        self, session: requests.Session, credentials: WidgetCredentials, fields: str
    ) -> list[list[dict[str, str]]]:
        """One search against the widget's own (scraped) search endpoint.

        Not :meth:`IntegrationClient.search_all`: the widget hands out a
        complete search URL, which a client that builds its own from
        ``base_url`` + ``instance`` cannot honour.
        """
        r = session.get(
            credentials.api_url,
            params={
                "configId": credentials.config_id,
                "form": credentials.form_id,
                "project": credentials.project_name,
                "fields": fields,
            },
            headers={
                "Authorization": f"apikey {credentials.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=self.config.timeout_s,
        )
        r.raise_for_status()
        return r.json()

    def _select(
        self, results: list[list[dict[str, str]]], addr: str
    ) -> tuple[str, str]:
        """The searched-for address's ``(dbkey, mapkey)``, else suggestions."""
        target = expand_street_types(addr)
        options: list[str] = []
        for entry in results:
            by_name = {item["name"]: item["value"] for item in entry}
            candidate = by_name.get(self.match_field, "")
            options.append(candidate)
            if expand_street_types(candidate) == target:
                dbkey = by_name.get("dbkey")
                mapkey = by_name.get("mapkey")
                if dbkey is not None and mapkey is not None:
                    return dbkey, mapkey
                break
        raise SourceArgumentNotFoundWithSuggestions(self.address, addr, options)

    def _open_session(
        self, session: requests.Session, credentials: WidgetCredentials, addr: str
    ) -> str:
        """Mint an ``X-IntraMaps-Session`` token for the selection requests."""
        r = session.get(
            self._url("Projects/"),
            params={
                "configId": credentials.config_id,
                "appType": self.config.app_type,
                "project": self.config.map_project,
                "datasetCode": "",
            },
            timeout=self.config.timeout_s,
        )
        r.raise_for_status()
        token = _header(r.headers, "X-IntraMaps-Session")
        if not token:
            raise SourceArgumentNotFound(
                self.address, addr, "failed to establish an IntraMaps session"
            )
        return token

    def _initialise_module(self, session: requests.Session, token: str) -> None:
        """Load the module the selection runs against into the new session."""
        r = session.post(
            self._url("Modules/"),
            json={
                "module": self.config.map_module,
                "includeBasemaps": False,
                "includeWktInSelection": True,
            },
            params={"IntraMapsSession": token},
            headers={"Content-Type": "application/json"},
            timeout=self.config.timeout_s,
        )
        r.raise_for_status()

    def _select_feature(
        self, session: requests.Session, token: str, dbkey: str, mapkey: str
    ) -> dict[str, Any]:
        """Select the property on the map and return its raw infoPanels."""
        r = session.post(
            self._url("Integration/set"),
            json={
                "dbKey": dbkey,
                "infoPanelWidth": 0,
                "mapKeys": [mapkey],
                "multiLayer": False,
                "selectionLayer": self.config.selection_layer,
                "useCatalogId": False,
                "zoomTo": "entire",
            },
            params={"IntraMapsSession": token},
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Requested-With": "XMLHttpRequest",
            },
            timeout=self.config.timeout_s,
        )
        r.raise_for_status()
        return r.json()


class IntegrationPanelParser(Parser["list[dict[str, str]]"]):
    """Turn an Integration API details payload into ``{"column", "value"}`` records.

    The Integration API's own client already collapses each result into a flat
    name→value dict (see :meth:`IntegrationClient.search`), so there is no
    infoPanels nesting to walk. This just re-keys that dict into the same
    record shape :class:`IntraMapsPanelParser` produces, so a source's
    ``_describe()`` is agnostic to which IntraMaps flow retrieved the data.
    """

    def __call__(
        self, response: dict[str, str], source: BaseSource | None = None
    ) -> list[dict[str, str]]:
        response_shape.expect(
            isinstance(response, dict) and bool(response),
            source_name=response_shape.source_name(source),
            detail="IntraMaps Integration response is empty",
            raw=response,
        )
        return [{"column": k, "value": v} for k, v in response.items()]
