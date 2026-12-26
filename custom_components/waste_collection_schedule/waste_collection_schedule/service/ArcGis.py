"""
ArcGIS REST API client for the BaseSource pipeline.

Provides:
  - geocode(): turn an address string into coordinates via the World GeocodeServer
  - feature_query(): GET a FeatureServer ``/query`` (spatial or attribute) and
    return the raw HTTP Response
  - ArcGisFeatureRetriever / ArcGisFeatureParser: the pipeline stages a source
    declares (retrieve returns the raw Response; parse extracts attributes)
  - ArcGisMultiFeatureRetriever / ArcGisMultiFeatureParser: the same for a
    source whose layers are split (one per bin type / zone)
  - ArcGisTwoStepFeatureRetriever: a two-step attribute query (locate a record's
    id via one ``where`` clause, then fetch the full record by that id, on the
    same layer or on a second one)
  - coded_values() / ArcGisCodedValueParser: decode a field whose features carry
    an integer code, using the layer's own coded-value domain as the vocabulary
  - holiday_impacts() / ArcGisHolidayShift: shift or cancel collections against
    a holidays layer's ``IMPACT*`` columns
  - coords_point(): use a lat/lon already in ``source.params`` as the query
    point instead of geocoding an address
  - parcel_centroid(): use the council's own parcel layer as the geocoder,
    reading the matched property's centroid as the query point
  - ArcGisDistinctValues: the distinct values of one field, for suggesting what
    a no-match input should have been
  - WebMapLayer: resolve a layer URL from the web map that publishes it, for a
    council that republishes its data under a new service name each year
  - ArcGisWebMapExpression: attach a web map's Arcade expression (a cycle's
    anchor dates, a holiday delay) to the records that depend on it
  - geocoded_params(): geocode an address into the query params of an ordinary
    (non-ArcGIS) endpoint, for a provider keyed by a point
  - ArcGisZoneParser / point_in_polygon(): match a geocoded address against a
    GeoJSON polygon set, for a council with no FeatureServer to query

Prefer these declarative stages over a hand-written ``retrieve``: a single-layer
source uses ``ArcGisFeatureRetriever`` (address-geocode, ``where`` clause or
``point``), a multi-layer source uses ``ArcGisMultiFeatureRetriever``, and both
pair with the matching parser so the ``FeatureEnvelope`` shape is validated in
one place. Reach for ``feature_query()``/``geocode()`` directly only for a
genuinely irregular flow the retrievers can't express, and still route the final
Response through ``ArcGisFeatureParser`` so the response-shape check is not
bypassed. Sources that project recurring schedules add the core ``recurrence``
helpers as a preprocess step; holiday adjustments go in a ``HolidayShift``
preprocess, not a custom retrieve.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, TypedDict

import requests

from waste_collection_schedule import date_parsers, response_shape
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.preprocessors import HolidayShift, Preprocessor
from waste_collection_schedule.retrievers import Response, RetrieverFunc


class FeatureEnvelope(TypedDict):
    """The ArcGIS ``/query`` response shape every Feature parser relies on."""

    features: list


class CountEnvelope(TypedDict):
    """The ArcGIS ``/query`` response shape for a ``returnCountOnly`` query."""

    count: int


#: Attribute the retrievers stash the resolved query point on, so a later stage
#: can read what the geocoder returned alongside the point (see
#: :func:`geocoded_location`).
_LOCATION_ATTR = "arcgis_location"

# Esri ``Addr_type`` values that identify one house rather than a street or city.
HOUSE_ADDRESS_TYPES = frozenset({"PointAddress", "Subaddress", "StreetAddress"})


if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

GEOCODE_URL = "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer"


def epoch_ms_to_date(epoch_ms: int | float) -> date:
    """Convert an ArcGIS epoch-millisecond timestamp to a Python date."""
    return date.fromtimestamp(epoch_ms / 1000)


#: The same conversion as a shared date parser, for the component options below
#: that take one. Unlike :func:`epoch_ms_to_date` it reads the timestamp in UTC,
#: so the calendar date does not depend on the host's timezone.
EPOCH_MS = date_parsers.from_epoch(unit="ms")


class ArcGisError(Exception):
    """Base exception for ArcGIS-related failures."""


class ArcGisGeocodeError(ArcGisError):
    """Raised when geocoding fails or returns no candidates."""


class ArcGisQueryError(ArcGisError):
    """Raised when a FeatureServer query matches no features."""


def geocode(
    address: str,
    *,
    geocode_url: str = GEOCODE_URL,
    out_sr: int = 4326,
    out_fields: str | None = None,
    max_locations: int = 1,
    timeout: int = 20,
) -> dict[str, Any]:
    """Geocode an address string to a point, with the candidate's attributes.

    Args:
        address: Free-text address to geocode.
        geocode_url: Base URL of the GeocodeServer (defaults to Esri World).
        out_sr: Output spatial reference WKID (default 4326 = WGS84).
        out_fields: Optional ``outFields`` to populate ``attributes`` (e.g.
            ``"City"`` or ``"*"``). Omit it when you only need the point.
        max_locations: Maximum number of candidates to request.
        timeout: Request timeout in seconds.

    Returns:
        A dict carrying the point coordinates (``x``/``y`` for WKID 4326) plus an
        ``attributes`` dict. Callers that only need the point read ``x``/``y``
        (:func:`feature_query` does exactly that and ignores the rest), so the
        return is a drop-in geometry; callers that also need a field (a city, a
        zone) pass ``out_fields`` and read ``result["attributes"]``.

    Raises:
        ArcGisGeocodeError: If no candidates are found.
    """
    params: dict[str, Any] = {
        "SingleLine": address,
        "outSR": json.dumps({"wkid": out_sr}),
        "maxLocations": max_locations,
        "f": "json",
    }
    if out_fields is not None:
        params["outFields"] = out_fields

    r = requests.get(
        f"{geocode_url.rstrip('/')}/findAddressCandidates",
        params=params,
        timeout=timeout,
    )
    r.raise_for_status()

    candidates = r.json().get("candidates", [])
    if not candidates:
        raise ArcGisGeocodeError(f"No candidates found for: {address}")

    best = candidates[0]
    location = best["location"]
    _LOGGER.debug("Geocoded '%s' -> (%s, %s)", address, location["x"], location["y"])
    return {**location, "attributes": best.get("attributes", {})}


def coords_point(lat: str = "lat", lon: str = "lon") -> Callable[..., dict[str, float]]:
    """Build a ``point`` resolver that reads a lat/lon pair from ``source.params``.

    For a council configured by a map pick (``config_params.coords()``) rather
    than a street address: there is nothing to geocode, the point is already in
    the params. Pass the result as the ``point`` argument of
    :class:`ArcGisFeatureRetriever` or :class:`ArcGisMultiFeatureRetriever`::

        retrieve = ArcGisMultiFeatureRetriever(LAYERS, point=coords_point())

    Args:
        lat: ``source.params`` field holding the latitude.
        lon: ``source.params`` field holding the longitude.
    """

    def resolve(**params: Any) -> dict[str, float]:
        return {"x": params[lon], "y": params[lat]}

    return resolve


def _resolve_address(
    address: str | Callable[..., str] | None, params: dict[str, Any]
) -> tuple[str, str]:
    """Resolve an address spec to ``(query string, argument name to blame)``."""
    if callable(address):
        return address(**params), "address"
    if address is None:
        raise SourceArgumentNotFound(
            "address", "no address field, point or where clause configured"
        )
    return params[address], address


def _locate(
    source: BaseSource,
    address: str | Callable[..., str] | None,
    point: Callable[..., dict[str, Any]] | None = None,
    *,
    fields: str | None = None,
    address_types: Collection[str] | None = None,
) -> dict[str, Any]:
    """Resolve the point a spatial query runs at: params lat/lon, or a geocode.

    The resolved point is stashed on the source (see :func:`geocoded_location`)
    so a later stage can read whatever the geocoder returned with it, such as
    the ``City`` a provider keys a holiday table by.

    With ``address_types``, a geocoder match of any other ``Addr_type`` is
    reported as an unknown address.
    """
    if address_types is not None:
        fields = f"{fields},Addr_type" if fields else "Addr_type"
    if point is not None:
        location = point(**source.params)
    else:
        query, field = _resolve_address(address, source.params)
        try:
            location = geocode(query, out_fields=fields)
        except ArcGisGeocodeError as e:
            raise SourceArgumentNotFound(field, query) from e
        if (
            address_types is not None
            and location["attributes"].get("Addr_type") not in address_types
        ):
            raise SourceArgumentNotFound(field, query)
    setattr(source, _LOCATION_ATTR, location)
    return location


def geocoded_location(source: BaseSource | None) -> dict[str, Any]:
    """The point the retriever resolved for this fetch, or ``{}`` before it ran.

    A retriever returns the layer responses, not the point it queried them at,
    but a source configured with ``geocode_fields`` asked the geocoder for a
    field precisely because a later stage needs it::

        city = ArcGis.geocoded_location(source).get("attributes", {}).get("City")
    """
    return getattr(source, _LOCATION_ATTR, None) or {}


def geocoded_params(
    address: str | Callable[..., str] = "address",
    *,
    lon_param: str = "lon",
    lat_param: str = "lat",
    out_sr: int = 4326,
    override_lon_param: str | None = None,
    override_lat_param: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Callable[..., dict[str, Any]]:
    """Build a request-params callable that geocodes an address to a point.

    For a provider that is not itself on ArcGIS but keys its endpoint by a
    lat/lon (or a projected easting/northing). Geocoding is request-building,
    so it belongs in the params of the shared HTTP retriever rather than in a
    source-local ``retrieve``::

        retrieve = retrievers.HttpGetRetriever(
            url=API_URL,
            params=ArcGis.geocoded_params(lon_param="lng"),
        )

    A provider whose own precision-lookup tool lets a user read an exact point
    off its URL can offer that as a manual override for the rare address that
    doesn't geocode precisely enough, by naming the ``source.params`` fields
    holding it::

        PARAMS = (config_params.street_address(), text_field("x", optional=True,
                  coerce=float), text_field("y", optional=True, coerce=float))
        retrieve = retrievers.HttpGetRetriever(
            url=API_URL,
            params=ArcGis.geocoded_params(
                lon_param="x", lat_param="y", out_sr=28355,
                override_lon_param="x", override_lat_param="y",
            ),
        )

    Args:
        address: ``source.params`` field holding the address, or a callable
            resolved against ``**source.params`` (use one to append the state or
            country the geocoder needs).
        lon_param / lat_param: the endpoint's query-parameter names for the point.
        out_sr: output spatial reference WKID for the geocoded point (default
            4326 = WGS84). Pass a projected CRS's WKID (e.g. 28355 for MGA
            Zone 55) when the endpoint expects the point in that projection
            directly rather than in WGS84 lat/lon.
        override_lon_param / override_lat_param: optional ``source.params``
            field names holding a user-supplied literal coordinate pair. When
            both are present (non-None) for a given fetch, geocoding is
            skipped entirely and these are sent as-is. Supplying only one of
            the pair raises ``SourceArgumentNotFound`` on the missing one,
            rather than silently falling back to geocoding and dropping the
            value that was given.
        extra: further query parameters merged in after the point.

    Returns:
        A callable suitable as the ``params`` argument of any shared retriever.
        A geocode miss is reported as a not-found on the address argument.
    """

    def _override_point(params: dict[str, Any]) -> dict[str, Any] | None:
        if override_lon_param is None or override_lat_param is None:
            return None
        override_lon = params.get(override_lon_param)
        override_lat = params.get(override_lat_param)
        if override_lon is None and override_lat is None:
            return None
        if override_lon is None or override_lat is None:
            given_param, missing_param = (
                (override_lat_param, override_lon_param)
                if override_lon is None
                else (override_lon_param, override_lat_param)
            )
            raise SourceArgumentNotFound(
                missing_param,
                None,
                f"'{given_param}' was given but '{missing_param}' was not -- "
                "provide both coordinates or neither.",
            )
        return {lon_param: override_lon, lat_param: override_lat, **(extra or {})}

    def resolve(**params: Any) -> dict[str, Any]:
        override = _override_point(params)
        if override is not None:
            return override
        query, field = _resolve_address(address, params)
        try:
            location = geocode(query, out_sr=out_sr)
        except ArcGisGeocodeError as e:
            raise SourceArgumentNotFound(field, query) from e
        return {lon_param: location["x"], lat_param: location["y"], **(extra or {})}

    return resolve


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
# These let an ArcGIS-backed source compose the platform declaratively while
# keeping retrieval and parsing strictly separate:
#
#     retrieve = ArcGisFeatureRetriever(FEATURE_URL, address="address")
#     parse    = ArcGisFeatureParser()
#
# ArcGisFeatureRetriever returns the *raw* /query HTTP Response (it resolves the
# address to a point internally, which is request-building, not data parsing).
# ArcGisFeatureParser turns that raw Response into the list of feature-attribute
# dicts. Either side can be swapped independently — e.g. the parser can run
# against a cached Response fixture, and the retriever can feed a different
# parser if a layer ever returns a different shape.
# --------------------------------------------------------------------------- #


#: A layer URL, or a zero-argument callable resolving it at fetch time (see
#: :class:`WebMapLayer`).
LayerUrl = str | Callable[[], str]


def _layer_url(feature_url: LayerUrl) -> str:
    return feature_url() if callable(feature_url) else feature_url


class WebMapLayer:
    """Resolve a layer URL from the web map that publishes it.

    Some councils republish their collection data each year as a new hosted
    service whose name carries the publish date
    (``.../Adresspunkter_med_sophamtningsinfo_20260218/FeatureServer/0``), and
    repoint their public web map at it. Hard-coding the service URL breaks at
    every refresh; the web map's item data is the stable address. Pass an
    instance wherever a layer URL is taken::

        LAYER = WebMapLayer("https://.../sharing/rest/content/items/<id>/data")
        retrieve = ArcGisFeatureRetriever(LAYER, where=...)

    Each call reads the item data afresh, so a fetch always queries the layer the
    web map currently shows.

    Args:
        item_data_url: the web map item's ``/data`` URL.
        index: which of the map's ``operationalLayers`` holds the data.
        timeout: request timeout in seconds.
    """

    def __init__(self, item_data_url: str, *, index: int = 0, timeout: int = 30):
        self.item_data_url = item_data_url
        self.index = index
        self.timeout = timeout

    def __call__(self) -> str:
        r = requests.get(self.item_data_url, params={"f": "json"}, timeout=self.timeout)
        r.raise_for_status()
        return str(r.json()["operationalLayers"][self.index]["url"])


def _find_expression(node: Any, title: str) -> str | None:
    """Depth-first search of web map JSON for the Arcade expression named ``title``."""
    if isinstance(node, dict):
        if node.get("title") == title and isinstance(node.get("expression"), str):
            return str(node["expression"])
        children: Iterable[Any] = node.values()
    elif isinstance(node, list):
        children = node
    else:
        return None
    for child in children:
        found = _find_expression(child, title)
        if found is not None:
            return found
    return None


class ArcGisWebMapExpression(Preprocessor[Any, Any]):
    """Attach a web map's Arcade expression to the records that depend on it.

    Some councils keep their schedule rules (a cycle's anchor date, a holiday
    delay) not in a layer's attributes but in an Arcade expression of the public
    web map, which computes the "next pickup" pop-up text. That expression is
    live provider data, so reading it beats hard-coding the dates, and it is one
    request the source should not hand-roll. This stage fetches the web map item
    data once per fetch and appends the expression text to each
    ``(label, attributes)`` record, turning it into ``(label, attributes,
    expression)`` for a later ``describe`` to parse::

        preprocess = Compose(
            ArcGisWebMapExpression(WEBMAP_DATA_URL, "Recycle Pick up Days",
                                   labels=("Recycling",)),
            RecurrenceExpander(_describe),
        )

    Records whose label is not in ``labels`` get ``None`` and cause no request,
    so a stream that does not need the expression keeps working if the web map
    changes.

    Args:
        item_data_url: the web map item's ``/data`` URL.
        title: the expression's ``title`` in the web map's popup definitions.
        labels: the record labels that need the expression; ``None`` for all.
        timeout: request timeout in seconds.
    """

    def __init__(
        self,
        item_data_url: str,
        title: str,
        *,
        labels: Iterable[Any] | None = None,
        timeout: int = 30,
    ):
        self.item_data_url = item_data_url
        self.title = title
        self.labels = None if labels is None else tuple(labels)
        self.timeout = timeout

    def _needs(self, label: Any) -> bool:
        return self.labels is None or label in self.labels

    def __call__(
        self, records: Any, source: BaseSource | None = None
    ) -> list[tuple[Any, dict[str, Any], str | None]]:
        rows = list(records)
        expression: str | None = None
        if any(self._needs(label) for label, _ in rows):
            r = requests.get(
                self.item_data_url, params={"f": "json"}, timeout=self.timeout
            )
            r.raise_for_status()
            expression = _find_expression(r.json(), self.title)
            if expression is None:
                raise ArcGisError(
                    f"web map has no Arcade expression titled {self.title!r}"
                )
        return [
            (label, attrs, expression if self._needs(label) else None)
            for label, attrs in rows
        ]


def feature_query(
    feature_url: str,
    *,
    geometry: dict[str, Any] | None = None,
    where: str | None = None,
    out_fields: str = "*",
    in_sr: int = 4326,
    return_centroid: bool = False,
    result_record_count: int | None = None,
    count_only: bool = False,
    timeout: int = 20,
    headers: Mapping[str, str] | None = None,
) -> Response:
    """GET a FeatureServer ``/query`` and return the *raw* Response (unparsed).

    The low-level acquisition primitive — supports both a spatial point query
    (``geometry``) and an attribute query (``where``), and the two together for
    a spatial query narrowed by a clause. Pair with
    :class:`ArcGisFeatureParser`. A source that must hit several layers uses
    :class:`ArcGisMultiFeatureRetriever` rather than calling this per layer.

    Args:
        feature_url: Full FeatureServer layer URL (e.g. ``.../FeatureServer/0``).
        geometry: query point. ``x``/``y`` are read from it, and its
            ``spatialReference`` is carried through when it has one, for a
            service whose native reference is not the request's ``in_sr``.
        where: SQL where clause.
        out_fields: ``outFields`` for the query.
        in_sr: input spatial reference WKID for ``geometry``.
        return_centroid: ask for each matched feature's ``centroid``, which is
            how a polygon layer (a parcel, a zone) answers "where is it?"
            without returning the whole ring. See :func:`parcel_centroid`.
        result_record_count: cap on the features returned.
        count_only: ask only how many features match, giving a
            :class:`CountEnvelope` (``{"count": n}``) instead of features. The
            field list and ``returnGeometry`` are then left off the request,
            since a count carries neither.
        timeout: request timeout in seconds.
        headers: extra request headers, for a layer behind a proxy that checks
            where the request comes from (an ArcGIS Online ``utility.arcgis.com``
            proxy answers 403 without its web map's ``Referer``).
    """
    params: dict[str, Any] = {}
    if not count_only:
        params["outFields"] = out_fields
        params["returnGeometry"] = "false"
    params["f"] = "json"
    if geometry is not None:
        # Use only the point coordinates; geocode() returns a richer dict (with
        # an attributes map) and a caller may hand the whole thing straight in.
        point: dict[str, Any] = {"x": geometry["x"], "y": geometry["y"]}
        if geometry.get("spatialReference"):
            point["spatialReference"] = geometry["spatialReference"]
        params["geometry"] = json.dumps(point)
        params["geometryType"] = "esriGeometryPoint"
        params["spatialRel"] = "esriSpatialRelIntersects"
        params["inSR"] = str(in_sr)
    if where is not None:
        params["where"] = where
    if return_centroid:
        params["returnCentroid"] = "true"
    if result_record_count is not None:
        params["resultRecordCount"] = result_record_count
    if count_only:
        params["returnCountOnly"] = "true"
    extra: dict[str, Any] = {"headers": dict(headers)} if headers else {}
    return requests.get(
        f"{feature_url.rstrip('/')}/query", params=params, timeout=timeout, **extra
    )


def query_feature_layer(
    feature_url: str,
    *,
    geometry: dict[str, Any] | None = None,
    where: str | None = None,
    out_fields: str = "*",
    in_sr: int = 4326,
    timeout: int = 20,
) -> list[dict[str, Any]]:
    """Query a FeatureServer layer and return the feature attribute dicts.

    Backward-compatible convenience over :func:`feature_query` (which returns the
    raw Response) plus the standard envelope parse, for legacy sources that
    consume the attributes directly. Pipeline sources use ``ArcGisFeatureParser``
    instead. Raises :class:`ArcGisQueryError` when the query matches no features.
    """
    response = feature_query(
        feature_url,
        geometry=geometry,
        where=where,
        out_fields=out_fields,
        in_sr=in_sr,
        timeout=timeout,
    )
    response.raise_for_status()
    features = response.json().get("features", [])
    if not features:
        raise ArcGisQueryError("No features found for the given query.")
    return [f.get("attributes", {}) for f in features]


class ArcGisFeatureRetriever(RetrieverFunc):
    """GET a single FeatureServer layer and return the raw Response.

    Three modes (give exactly one):

    * ``address`` — geocode the address param to a point and run a spatial query;
    * ``point``   — run the same spatial query at a lat/lon already in
      ``source.params`` (see :func:`coords_point`), with nothing to geocode;
    * ``where``   — run an attribute query (a SQL clause; a string, or a callable
      resolved against ``**source.params``).

    Pair with :class:`ArcGisFeatureParser`. A source whose services are split
    across several layers declares :class:`ArcGisMultiFeatureRetriever` instead;
    one whose lookup and schedule are two different layers uses
    :class:`ArcGisTwoStepFeatureRetriever` with its ``lookup_url``. Neither needs
    a ``retrieve`` of its own.

    Args:
        feature_url: Full FeatureServer layer URL (e.g. ``.../FeatureServer/0``),
            or a callable resolving it per fetch (see :class:`WebMapLayer`).
        address: ``source.params`` field with the address, or a callable.
        where: SQL where clause (string) or a callable returning one.
        out_fields: Comma-separated field names, or ``"*"`` for all.
        in_sr: Input spatial reference WKID for the geocoded point.
        timeout: Request timeout in seconds.
        point: callable resolved against ``**source.params`` returning the
            ``{"x": lon, "y": lat}`` query point, bypassing the geocoder.
        headers: extra request headers for the layer query (see
            :func:`feature_query`).
        result_record_count: cap on the features returned, e.g. ``1`` where
            every match of a clause (the units of one building) carries the
            same schedule and only one should be projected.
        address_types: geocoder ``Addr_type`` values to accept, usually
            :data:`HOUSE_ADDRESS_TYPES`. The geocoder answers an unknown house
            number with the middle of the street or city, which still lies in
            some zone and would return a stranger's schedule. Any other match is
            reported as an unknown address. Only applies to ``address`` mode.
    """

    def __init__(
        self,
        feature_url: LayerUrl,
        address: str | Callable[..., str] | None = "address",
        where: str | Callable[..., str] | None = None,
        out_fields: str = "*",
        in_sr: int = 4326,
        timeout: int = 20,
        *,
        point: Callable[..., dict[str, Any]] | None = None,
        headers: Mapping[str, str] | None = None,
        result_record_count: int | None = None,
        address_types: Collection[str] | None = None,
    ):
        self.feature_url = feature_url
        self.address = None if where is not None or point is not None else address
        self.where = where
        self.out_fields = out_fields
        self.in_sr = in_sr
        self.timeout = timeout
        self.point = point
        self.headers = headers
        self.result_record_count = result_record_count
        self.address_types = address_types

    def __call__(self, source: BaseSource) -> Response:
        if self.where is not None:
            where = self.where(**source.params) if callable(self.where) else self.where
            return feature_query(
                _layer_url(self.feature_url),
                where=where,
                out_fields=self.out_fields,
                result_record_count=self.result_record_count,
                timeout=self.timeout,
                headers=self.headers,
            )

        location = _locate(
            source, self.address, self.point, address_types=self.address_types
        )
        return feature_query(
            _layer_url(self.feature_url),
            geometry=location,
            out_fields=self.out_fields,
            in_sr=self.in_sr,
            result_record_count=self.result_record_count,
            timeout=self.timeout,
            headers=self.headers,
        )


def parcel_centroid(
    feature_url: str,
    *,
    where: str | Callable[..., str],
    argument: str = "address",
    disambiguate_by: str | None = None,
    out_fields: str = "*",
    result_record_count: int | None = None,
    wkid: int | None = None,
    suggestions: Callable[..., list] | None = None,
    timeout: int = 20,
) -> Callable[..., dict[str, Any]]:
    """Build a ``point`` resolver that reads a centroid off the council's parcel layer.

    The council's own address layer is the geocoder: an attribute query with
    ``returnCentroid=true`` turns a house number and street into the point its
    zone layers are then queried at, with no Esri World geocode in the way and
    no dependence on how Esri spells the street. Pass the result as the
    ``point`` argument of :class:`ArcGisFeatureRetriever` or
    :class:`ArcGisMultiFeatureRetriever`, exactly like :func:`coords_point`::

        retrieve = ArcGisMultiFeatureRetriever(
            DAY_LAYERS,
            point=parcel_centroid(PARCELS_URL, where=_where, argument="address"),
        )

    Args:
        feature_url: Full FeatureServer layer URL of the parcel/address layer.
        where: SQL clause locating the property: a string, or a callable
            resolved against ``**source.params``. A callable may raise
            ``SourceArgumentNotFound`` itself for an address it cannot even
            build a clause from.
        argument: ``source.params`` field to blame when nothing matched.
        disambiguate_by: feature field naming one property. A parcel split
            across several polygons repeats the same value and collapses to a
            single match; genuinely different values mean the clause matched
            more than one property, which raises
            ``SourceArgAmbiguousWithSuggestions`` listing them rather than
            silently handing back a neighbour's point.
        out_fields: ``outFields`` for the lookup (needs ``disambiguate_by``).
        result_record_count: cap on the parcels considered.
        wkid: spatial reference of the returned centroid, carried into the
            follow-up spatial query. Leave unset for a layer already in 4326.
        suggestions: ``callable(**source.params) -> list`` listing the
            addresses the user could have meant, offered when nothing matched
            (typically :meth:`ArcGisDistinctValues.for_params` with a ``where``
            close to what was typed).
        timeout: request timeout in seconds.
    """

    def resolve(**params: Any) -> dict[str, Any]:
        clause = where(**params) if callable(where) else where
        value = params.get(argument)
        response = feature_query(
            feature_url,
            where=clause,
            out_fields=out_fields,
            return_centroid=True,
            result_record_count=result_record_count,
            timeout=timeout,
        )
        response.raise_for_status()
        data = response_shape.validate(response.json(), FeatureEnvelope)
        features = data["features"]
        if not features:
            if suggestions is not None:
                raise SourceArgumentNotFoundWithSuggestions(
                    argument, value, suggestions(**params)
                )
            raise SourceArgumentNotFound(argument, value)

        if disambiguate_by is not None:
            by_property: dict[str, Any] = {}
            for feature in features:
                name = feature.get("attributes", {}).get(disambiguate_by) or ""
                by_property.setdefault(name, feature)
            if len(by_property) > 1:
                raise SourceArgAmbiguousWithSuggestions(
                    argument, value, sorted(by_property)
                )
            features = list(by_property.values())

        centroid = features[0].get("centroid")
        if not centroid:
            raise SourceArgumentNotFound(argument, value)
        point: dict[str, Any] = {"x": centroid["x"], "y": centroid["y"]}
        if wkid is not None:
            point["spatialReference"] = {"wkid": wkid}
        return point

    return resolve


class ArcGisDistinctValues:
    """The distinct values of one field on a layer, as no-match suggestions.

    ArcGIS answers "what are the valid inputs?" itself: a ``/query`` with
    ``returnDistinctValues`` lists every value a field takes. Pass an instance as
    ``ArcGisFeatureParser(suggestions=...)`` so an attribute query that matched
    nothing tells the user the names the layer actually knows::

        parse = ArcGisFeatureParser(
            argument="area_name",
            suggestions=ArcGisDistinctValues(FEATURE_URL, "NOME"),
        )

    Best-effort: any failure yields no suggestions rather than masking the
    not-found error the user actually needs to see.

    Args:
        feature_url: Full FeatureServer layer URL (e.g. ``.../FeatureServer/0``),
            or a callable resolving it (see :class:`WebMapLayer`).
        field: Field whose distinct values are offered.
        where: SQL clause narrowing the candidates (default: every feature), or
            a callable resolved against ``**source.params``, to suggest only
            the values close to what the user typed.
        order_by: ``orderByFields`` for the query; defaults to ``field``.
        limit: cap on the suggestions returned.
        timeout: Request timeout in seconds.
    """

    def __init__(
        self,
        feature_url: LayerUrl,
        field: str,
        *,
        where: str | Callable[..., str] = "1=1",
        order_by: str | None = None,
        limit: int | None = None,
        timeout: int = 30,
    ):
        self.feature_url = feature_url
        self.field = field
        self.where = where
        self.order_by = order_by or field
        self.limit = limit
        self.timeout = timeout

    def __call__(self, source: BaseSource | None = None) -> list[str]:
        return self.for_params(**(source.params if source is not None else {}))

    def for_params(self, **params: Any) -> list[str]:
        """The suggestions for these ``source.params``, where no source is at hand.

        A ``point`` resolver such as :func:`parcel_centroid` sees only the
        params, not the source.
        """
        try:
            where = self.where(**params) if callable(self.where) else self.where
            query: dict[str, Any] = {
                "where": where,
                "outFields": self.field,
                "returnGeometry": "false",
                "returnDistinctValues": "true",
                "orderByFields": self.order_by,
                "f": "json",
            }
            if self.limit is not None:
                query["resultRecordCount"] = self.limit
            response = requests.get(
                f"{_layer_url(self.feature_url).rstrip('/')}/query",
                params=query,
                timeout=self.timeout,
            )
            response.raise_for_status()
            values = sorted(
                {
                    feature["attributes"][self.field]
                    for feature in response.json().get("features", [])
                    if feature.get("attributes", {}).get(self.field)
                }
            )
            return values[: self.limit] if self.limit is not None else values
        except Exception:
            _LOGGER.debug("Could not list distinct %s values", self.field)
            return []


class ArcGisFeatureParser(Parser[list[dict[str, Any]]]):
    """Extract feature-attribute dicts from an ArcGIS ``/query`` Response.

    Returns one ``attributes`` dict per matching feature. By default a query
    that matched nothing returns an empty list; set ``argument`` to report it as
    a bad input on that config field instead, which is what an address- or
    name-keyed attribute query wants (the value simply isn't in the layer).
    Pair with :class:`ArcGisFeatureRetriever`.

    Args:
        argument: ``source.params`` field to blame when nothing matched. Leave
            unset to return an empty list, as before.
        suggestions: callable ``(source) -> list`` producing the values the user
            could have used, typically :class:`ArcGisDistinctValues`. Only
            consulted when ``argument`` is set.
        require_complete: treat an ArcGIS error or a transfer-limited result as
            a failed fetch. Use when all matches are needed to resolve an input.
    """

    def __init__(
        self,
        *,
        argument: str | None = None,
        suggestions: Callable[..., list] | None = None,
        require_complete: bool = False,
    ):
        self.argument = argument
        self.suggestions = suggestions
        self.require_complete = require_complete

    def __call__(
        self, response: Response, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        response.raise_for_status()
        payload = response.json()
        if self.require_complete and isinstance(payload, Mapping):
            response_shape.expect(
                "error" not in payload and not payload.get("exceededTransferLimit"),
                source_name=response_shape.source_name(source),
                detail="ArcGIS request failed or its feature results are incomplete",
            )
        data = response_shape.validate(
            payload,
            FeatureEnvelope,
            source_name=response_shape.source_name(source),
        )
        features = [feature.get("attributes", {}) for feature in data["features"]]
        if not features and self.argument is not None:
            value = source.params.get(self.argument) if source is not None else None
            if self.suggestions is not None:
                raise SourceArgumentNotFoundWithSuggestions(
                    self.argument, value, self.suggestions(source)
                )
            raise SourceArgumentNotFound(self.argument, value)
        return features


def coded_values(
    layer_url: str,
    field: str,
    *,
    source: BaseSource | None = None,
    timeout: int = 20,
) -> dict[Any, str]:
    """The ``{code: label}`` map of one field's coded-value domain on a layer.

    An ArcGIS layer stores a categorical field as an integer and publishes the
    labels for those integers in its own field metadata, as a ``codedValue``
    domain. That metadata lives at the layer URL itself rather than at
    ``/query``, so this is the one ArcGIS request :func:`feature_query` cannot
    make, and it is the layer -- not the source -- that should be naming a
    provider's waste types.

    Returns an empty map when the layer has no such field, or when the field
    carries no coded-value domain, so a provider that stops publishing one
    degrades to whatever fallback the caller has rather than failing the fetch.

    Args:
        layer_url: full MapServer/FeatureServer layer URL.
        field: the coded field whose domain is wanted.
        source: the source, so the request reuses its session. Falls back to a
            plain ``requests.get`` when there is none.
        timeout: request timeout in seconds.
    """
    get = source.session.get if source is not None else requests.get
    response = get(layer_url, params={"f": "json"}, timeout=timeout)
    response.raise_for_status()
    values: dict[Any, str] = {}
    for candidate in response.json().get("fields", []):
        if candidate["name"] == field:
            domain = candidate.get("domain") or {}
            if domain.get("type") == "codedValue":
                values = {cv["code"]: cv["name"] for cv in domain["codedValues"]}
            break
    return values


class ArcGisCodedValueParser(Parser[list[dict[str, Any]]]):
    """Extract feature attributes, decoding one coded field to its label.

    :class:`ArcGisFeatureParser` plus the layer's own vocabulary: the features
    carry an integer in ``field``, :func:`coded_values` reads what that integer
    means off the layer's metadata, and the label is written onto each
    attributes dict under ``into`` for an ordinary transformer to map::

        parse = ArcGis.ArcGisCodedValueParser(
            f"{BASE_URL}/1", "AvfallId", into="AvfallNavn"
        )
        transform = JsonTransformer(
            date_key=lambda attrs: ArcGis.epoch_ms_to_date(attrs["Dato"]),
            type_key="AvfallNavn",
            type_value_map=_TYPE_MAP,
        )

    The domain is fetched once per fetch, and only after the features have
    parsed, so a query that matched nothing still costs the one extra request
    the layer metadata needs but no more.

    Args:
        layer_url: the layer whose metadata carries the domain, which for the
            usual case is the layer the features came from.
        field: the coded field on each feature.
        into: attributes key the decoded label is written to. Keep it distinct
            from ``field`` so the raw code survives for anything else to read.
        fallback: ``{code: label}`` consulted for a code the layer's domain does
            not name. For the provider whose domain is published incompletely,
            or in the wrong language, and whose real labels are only known from
            a resident's bug report: it is the source's data, not the layer's,
            so it stays declared in the source.
        unknown: format string naming a code neither the domain nor
            ``fallback`` covers, so an unrecognised stream still reaches the
            calendar under a label rather than being dropped.
        argument: forwarded to :class:`ArcGisFeatureParser`, to report a query
            that matched nothing as a bad value for that config field.
        timeout: request timeout in seconds for the metadata request.
    """

    def __init__(
        self,
        layer_url: str,
        field: str,
        *,
        into: str,
        fallback: dict[Any, str] | None = None,
        unknown: str = "{code}",
        argument: str | None = None,
        timeout: int = 20,
    ):
        self.layer_url = layer_url
        self.field = field
        self.into = into
        self.fallback = fallback or {}
        self.unknown = unknown
        self.timeout = timeout
        self._features = ArcGisFeatureParser(argument=argument)

    def __call__(
        self, response: Response, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        features = self._features(response, source)
        domain = coded_values(
            self.layer_url, self.field, source=source, timeout=self.timeout
        )
        for attrs in features:
            code = attrs[self.field]
            attrs[self.into] = domain.get(code) or self.fallback.get(
                code, self.unknown.format(code=code)
            )
        return features


class ArcGisTwoStepFeatureRetriever(RetrieverFunc):
    """Resolve a record id via one attribute query, then fetch the full record.

    The common ArcGIS "address ``LIKE`` -> ``OBJECTID`` -> full record" shape:
    one ``where`` clause locates the matching feature, a field is pulled from it
    (typically ``OBJECTID``), and a second ``where`` clause fetches the wanted
    fields for that id. Both requests run through :func:`feature_query` and the
    lookup response is validated by :class:`ArcGisFeatureParser`, so a no-match
    raises a clear argument error instead of an ``IndexError``.

    Leave ``lookup_where`` unset for the spatial variant: the ``argument``
    address is geocoded and the lookup is a point query (which zone polygon is
    this?), after which the schedule is read by that zone's name.

    Args:
        feature_url: Full FeatureServer layer URL (e.g. ``.../FeatureServer/0``)
            the schedule is read from.
        lookup_where: SQL where clause for the lookup (string or a callable
            resolved against ``**source.params``), or ``None`` to geocode the
            ``argument`` address and look up the feature at that point.
        schedule_where: ``callable(key, **source.params) -> str`` building the
            second where clause from the extracted key.
        argument: ``source.params`` field name reported in the not-found error,
            and the value shown with it. Without ``lookup_where`` it is also
            the field holding the address to geocode.
        id_field: feature field pulled from the first match (default ``OBJECTID``).
        lookup_fields: ``outFields`` for the lookup query.
        out_fields: ``outFields`` for the final schedule query.
        lookup_url: the layer the *lookup* query runs against, for a MapServer
            that splits the two halves across layers: an address index keyed by
            the provider's own account or agreement number, and a dated schedule
            keyed by that number. Defaults to ``feature_url``, which is the
            single-layer case above.
        timeout: request timeout in seconds.
    """

    def __init__(
        self,
        feature_url: str,
        *,
        lookup_where: str | Callable[..., str] | None = None,
        schedule_where: Callable[..., str],
        argument: str = "address",
        id_field: str = "OBJECTID",
        lookup_fields: str = "*",
        out_fields: str = "*",
        lookup_url: str | None = None,
        timeout: int = 20,
    ):
        self.feature_url = feature_url
        self.lookup_url = lookup_url or feature_url
        self.lookup_where = lookup_where
        self.schedule_where = schedule_where
        self.argument = argument
        self.id_field = id_field
        self.lookup_fields = lookup_fields
        self.out_fields = out_fields
        self.timeout = timeout

    def __call__(self, source: BaseSource) -> Response:
        where = (
            self.lookup_where(**source.params)
            if callable(self.lookup_where)
            else self.lookup_where
        )
        lookup = feature_query(
            self.lookup_url,
            geometry=_locate(source, self.argument) if where is None else None,
            where=where,
            out_fields=self.lookup_fields,
            timeout=self.timeout,
        )
        matches = ArcGisFeatureParser()(lookup, source)
        value = source.params.get(self.argument)
        if not matches:
            raise SourceArgumentNotFound(self.argument, value)
        key = matches[0][self.id_field]
        return feature_query(
            self.feature_url,
            where=self.schedule_where(key, **source.params),
            out_fields=self.out_fields,
            timeout=self.timeout,
        )


class ArcGisMultiFeatureRetriever(RetrieverFunc):
    """Geocode once, then spatially query several FeatureServer layers.

    For councils whose services live on separate layers (one per bin type, or
    per zone). Returns a list of ``(label, raw Response)`` pairs — one per layer
    — so multi-layer sources stay declarative instead of hand-rolling ``retrieve``.
    Pair with :class:`ArcGisMultiFeatureParser`.

    Args:
        layers: an iterable of ``(label, feature_url)`` or
            ``(label, feature_url, out_fields)`` — ``label`` is carried through to
            each record (typically the waste-type key). A ``dict`` of
            ``{label: feature_url}`` is also accepted.
        address: ``source.params`` field with the address, or a callable.
        out_fields: default field list for layers that don't specify their own.
        in_sr: input spatial reference WKID for the geocoded point.
        timeout: request timeout in seconds.
        point: callable resolved against ``**source.params`` returning the
            ``{"x": lon, "y": lat}`` query point, bypassing the geocoder (see
            :func:`coords_point`, :func:`parcel_centroid`).
        geocode_fields: ``outFields`` asked of the geocoder, for a source whose
            later stages need a field of the matched address (a city, a zone)
            and not only its point. Read it back with :func:`geocoded_location`.
        where: SQL clause applied to every layer alongside the point: a string,
            or a callable resolved as ``where(label, **source.params)`` when
            each layer needs its own. Pass ``address=None`` with it (and no
            ``point``) for layers keyed purely by attribute, with no geometry.
            The callable may return ``None`` to leave that layer unqueried, for
            a source whose layers each hang off their own optional parameter and
            where an unfiltered query would return the entire layer.
        count_only: query each layer with ``returnCountOnly``, for a scan that
            only asks *whether* the point falls in a layer. Pair with
            ``ArcGisMultiFeatureParser(count_only=True)``.
        first_match: stop at the first layer that matched, leaving the rest
            unqueried. For an ordered scan over mutually exclusive zone layers
            (one per collection weekday), where later layers cannot add
            anything. A failing layer then aborts the scan rather than being
            skipped, because an ordered scan that skipped a layer could report
            a later layer's answer as if it were the first.
        argument: with ``first_match``, the ``source.params`` field to blame
            when no layer matched. Leave unset to return no responses.
        headers: extra request headers for every layer query (see
            :func:`feature_query`).
    """

    def __init__(
        self,
        layers,
        address: str | Callable[..., str] | None = "address",
        out_fields: str = "*",
        in_sr: int = 4326,
        timeout: int = 20,
        *,
        point: Callable[..., dict[str, Any]] | None = None,
        geocode_fields: str | None = None,
        where: str | Callable[..., str | None] | None = None,
        count_only: bool = False,
        first_match: bool = False,
        argument: str | None = None,
        headers: Mapping[str, str] | None = None,
    ):
        # Normalise to (label, url, out_fields) triples.
        self.layers: list[tuple[Any, str, str]] = []
        if isinstance(layers, dict):
            self.layers = [(label, url, out_fields) for label, url in layers.items()]
        else:
            for entry in layers:
                parts: list[Any] = list(entry)
                fields = parts[2] if len(parts) > 2 else out_fields
                self.layers.append((parts[0], parts[1], fields))
        # A point resolver supersedes the address, and a purely attribute-keyed
        # set of layers has neither.
        self.address = None if point is not None else address
        self.in_sr = in_sr
        self.timeout = timeout
        self.point = point
        self.geocode_fields = geocode_fields
        self.where = where
        self.count_only = count_only
        self.first_match = first_match
        self.argument = argument
        self.headers = headers

    def _where_for(self, label: Any, params: dict[str, Any]) -> str | None:
        if callable(self.where):
            return self.where(label, **params)
        return self.where

    def _matched(self, response: Response) -> bool:
        """Did this layer answer with anything? (peeked at, for ``first_match``)."""
        data = response.json()
        if self.count_only:
            return bool(data.get("count", 0))
        return bool(data.get("features"))

    def __call__(self, source: BaseSource) -> list[tuple[Any, Response]]:
        located = self.point is not None or self.address is not None
        location = (
            _locate(source, self.address, self.point, fields=self.geocode_fields)
            if located
            else None
        )

        # Query each layer independently and tolerate a single failing layer
        # (HTTP/connection error) by skipping it, so one bad layer doesn't abort
        # the whole fetch — matching the per-layer try/except councils relied on.
        results: list[tuple[Any, Response]] = []
        last_error: requests.RequestException | None = None
        queried = 0
        failures = 0
        for label, url, fields in self.layers:
            where = self._where_for(label, source.params)
            # A per-layer where callable says "this layer has no key" with None;
            # querying it unfiltered would hand back the whole layer.
            if where is None and callable(self.where):
                continue
            queried += 1
            try:
                response = feature_query(
                    url,
                    geometry=location,
                    where=where,
                    out_fields=fields,
                    in_sr=self.in_sr,
                    count_only=self.count_only,
                    timeout=self.timeout,
                    headers=self.headers,
                )
                response.raise_for_status()
            except requests.RequestException as err:
                if self.first_match:
                    raise
                _LOGGER.debug("ArcGIS layer %s failed, skipping: %s", url, err)
                last_error = err
                failures += 1
                continue
            results.append((label, response))
            if self.first_match and self._matched(response):
                return results
        # Tolerating one bad layer is fine, but if EVERY layer failed the
        # provider is down or has moved: surface that instead of returning a
        # silently-empty schedule that reads to the user as "no collections".
        if queried and failures == queried:
            raise ArcGisError(
                f"all {queried} ArcGIS layers failed to load"
            ) from last_error
        if self.first_match:
            # Every layer answered and none contained the point.
            if self.argument is not None:
                raise SourceArgumentNotFound(
                    self.argument, source.params.get(self.argument)
                )
            return []
        return results


class ArcGisMultiFeatureParser(Parser[list[tuple[Any, dict[str, Any]]]]):
    """Extract ``(label, attributes)`` records from labelled multi-layer responses.

    Consumes the ``[(label, Response), ...]`` produced by
    :class:`ArcGisMultiFeatureRetriever` and yields one ``(label, attributes)``
    per matching feature; layers whose point matched nothing are skipped.

    Args:
        first_per_layer: keep only each layer's first feature. A point query
            against a route- or zone-polygon layer is meant to match exactly
            one polygon, and a council whose polygons overlap at the edges
            should not report the boundary twice.
        count_only: read a :class:`CountEnvelope` instead of features, for a
            retriever run with ``count_only=True``. Yields ``(label,
            {"count": n})`` for each layer that counted anything, so the label
            (the zone, the weekday) is the record.
        argument: the ``source.params`` field a layer is keyed by, blamed when
            that layer matched nothing: a ``str`` when every layer hangs off the
            same field, or ``callable(label) -> str`` when each layer has its
            own. A layer queried by a user-supplied id that matched nothing is a
            wrong id, not an empty schedule, and saying so names the field the
            HA UI should highlight. Leave unset (the default) for a spatial
            scan, where a layer not containing the point is simply not that
            user's zone.
        hint: guidance shown with that error.
    """

    def __init__(
        self,
        *,
        first_per_layer: bool = False,
        count_only: bool = False,
        argument: str | Callable[[Any], str] | None = None,
        hint: str = "",
    ):
        self.first_per_layer = first_per_layer
        self.count_only = count_only
        self.argument = argument
        self.hint = hint

    def _blame(self, label: Any, source: BaseSource | None) -> None:
        argument = str(
            self.argument(label) if callable(self.argument) else self.argument
        )
        value = source.params.get(argument) if source is not None else None
        raise SourceArgumentNotFound(argument, value, self.hint)

    def __call__(
        self,
        responses: list[tuple[Any, Response]],
        source: BaseSource | None = None,
    ) -> list[tuple[Any, dict[str, Any]]]:
        records: list[tuple[Any, dict[str, Any]]] = []
        name = response_shape.source_name(source)
        for label, response in responses:
            response.raise_for_status()
            if self.count_only:
                counted = response_shape.validate(
                    response.json(), CountEnvelope, source_name=name
                )
                if counted["count"]:
                    records.append((label, {"count": counted["count"]}))
                elif self.argument is not None:
                    self._blame(label, source)
                continue
            data = response_shape.validate(
                response.json(), FeatureEnvelope, source_name=name
            )
            features = data["features"]
            if not features and self.argument is not None:
                self._blame(label, source)
            if self.first_per_layer:
                features = features[:1]
            for feature in features:
                records.append((label, feature.get("attributes", {})))
        return records


def holiday_impacts(
    feature_url: str,
    *,
    where: str = "1=1",
    date_field: str = "HOLIDAYDATE",
    prefix: str = "IMPACT",
    parse_date: date_parsers.DateParser = EPOCH_MS,
    timeout: int = 20,
) -> dict[str, dict[date, date | None]]:
    """Reduce a holidays layer to ``{impact field: {holiday: adjusted or None}}``.

    Esri's municipal-services layout gives public holidays a layer of their own:
    one feature per holiday, its date in ``HOLIDAYDATE``, and one ``IMPACT*``
    column per collection stream saying what that stream does that week. The
    column's value comes from the coded domain the template ships
    (``piHolidayImpact``):

      ``"None"``       -> no change (skipped)
      ``"OneDayFrwd"`` -> +1 day
      ``"TwoDayFrwd"`` -> +2 days
      ``"Shift Forw"`` -> +1 day  (synonym)
      ``"OneDayBack"`` -> -1 day
      ``"Shift Back"`` -> -1 day  (synonym)
      ``"Cancel"``     -> collection cancelled (mapped to ``None``)
      anything else (Next Sat, Prev Sat, ...) -> logged and skipped

    Every ``IMPACT*`` column present on a feature is read, so a council adding a
    collection stream needs no change here. Pair with
    :class:`ArcGisHolidayShift`, which is what applies the result to a row.

    Args:
        feature_url: full layer URL of the holidays layer.
        where: SQL clause narrowing the holidays (default: every feature).
        date_field: feature field holding the holiday's own date.
        prefix: the per-stream impact columns' shared name prefix.
        parse_date: how ``date_field`` is read (default: an epoch-ms timestamp).
        timeout: request timeout in seconds.
    """
    result: dict[str, dict[date, date | None]] = {}
    response = feature_query(feature_url, where=where, out_fields="*", timeout=timeout)
    response.raise_for_status()
    for feature in response.json().get("features", []):
        attrs = feature.get("attributes", {})
        holiday_ms = attrs.get(date_field)
        if not holiday_ms:
            continue
        holiday_date = parse_date(holiday_ms)
        # Iterate over every IMPACT* field — robust to new collection types.
        for field in [k for k in attrs if k.startswith(prefix)]:
            val = (attrs.get(field) or "").strip()
            val_lower = val.lower()
            if not val_lower or val_lower == "none":
                continue
            adjusted: date | None
            if val_lower == "twodayfrwd":
                adjusted = holiday_date + timedelta(days=2)
            elif "frwd" in val_lower or "forward" in val_lower or "forw" in val_lower:
                adjusted = holiday_date + timedelta(days=1)
            elif "back" in val_lower:
                adjusted = holiday_date - timedelta(days=1)
            elif val_lower == "cancel":
                adjusted = None
            else:
                _LOGGER.debug(
                    "Unhandled holiday impact code %r for %s on %s",
                    val,
                    field,
                    holiday_date,
                )
                continue
            result.setdefault(field, {})[holiday_date] = adjusted
    return result


class ArcGisHolidayShift(Preprocessor[Any, "tuple[date, str]"]):
    """Shift or cancel ``(date, key)`` rows against an ArcGIS holidays layer.

    The preprocess-stage companion to :func:`holiday_impacts`: it fetches the
    holidays layer once per fetch, reduces it, and applies the result through
    the shared
    :class:`~waste_collection_schedule.preprocessors.HolidayShift`, so a council
    whose collections move around public holidays needs no ``retrieve`` of its
    own to load them::

        preprocess = Compose(
            RecurrenceExpander(_describe),
            ArcGis.ArcGisHolidayShift(HOLIDAYS_URL, impact_field=_impact_field),
        )

    A row whose date is not a holiday passes through unchanged, one whose
    holiday moves the collection comes out on the adjusted date, and one whose
    holiday cancels it is dropped.

    Args:
        impact_field: which ``IMPACT*`` column governs a row: a ``str`` where
            one column covers every stream, or ``callable(key, source) -> str |
            None`` where each of the council's data layers names its own. They
            publish that per feature (in a ``HOLIDAYFIELD`` attribute), so the
            key-to-column mapping is only known once the features have been
            read, and a source that reads it there records it for this callable
            to return. A column this layer does not publish, and a ``None``,
            both leave the row unchanged.
        feature_url / where / date_field / prefix / parse_date / timeout: passed
            to :func:`holiday_impacts`.
    """

    def __init__(
        self,
        feature_url: str,
        *,
        impact_field: str | Callable[..., str | None],
        where: str = "1=1",
        date_field: str = "HOLIDAYDATE",
        prefix: str = "IMPACT",
        parse_date: date_parsers.DateParser = EPOCH_MS,
        timeout: int = 20,
    ):
        self.feature_url = feature_url
        self.impact_field = impact_field
        self.where = where
        self.date_field = date_field
        self.prefix = prefix
        self.parse_date = parse_date
        self.timeout = timeout

    def __call__(
        self, records: Any, source: BaseSource | None = None
    ) -> Iterable[tuple[date, str]]:
        holidays = holiday_impacts(
            self.feature_url,
            where=self.where,
            date_field=self.date_field,
            prefix=self.prefix,
            parse_date=self.parse_date,
            timeout=self.timeout,
        )

        def adjust(
            collection_date: date, key: str, src: BaseSource | None
        ) -> date | None:
            field = (
                self.impact_field(key, src)
                if callable(self.impact_field)
                else self.impact_field
            )
            return holidays.get(field or "", {}).get(collection_date, collection_date)

        return HolidayShift(adjust)(records, source)


def point_in_polygon(x: float, y: float, ring: list) -> bool:
    """Ray-casting test: is ``(x, y)`` inside the ``[[x, y], ...]`` polygon ring?

    The geometry half of :class:`ArcGisZoneParser`, exposed because a council
    that ships its zones as polygons sometimes needs the test on its own.
    """
    n = len(ring)
    inside = False
    p1x, p1y = ring[0]
    for i in range(1, n + 1):
        p2x, p2y = ring[i % n]
        if min(p1y, p2y) < y <= max(p1y, p2y) and x <= max(p1x, p2x):
            if p1y != p2y:
                xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
            if p1x == p2x or x <= xinters:
                inside = not inside
        p1x, p1y = p2x, p2y
    return inside


class ArcGisZoneParser(Parser[list[dict[str, Any]]]):
    """Locate a geocoded address inside a GeoJSON polygon set from the response.

    For a council with no FeatureServer to query, publishing its collection
    zones as a GeoJSON FeatureCollection embedded in a page or a script instead.
    The address is geocoded through the shared World GeocodeServer, the zone
    whose polygon contains that point is found, and its ``properties`` are
    returned as a single record: the same record shape an attribute query would
    have produced, so the rest of the pipeline does not care which it was. An
    address that lands in no zone is reported as a not-found on its argument.

    Args:
        extract: ``callable(response, source) -> dict | list`` returning the
            GeoJSON FeatureCollection (or a bare feature list) from the response
            body. Defaults to parsing the body as JSON. Supply one when the
            GeoJSON is embedded in a larger document.
        address: ``source.params`` field holding the address, or a callable
            resolved against ``**source.params`` (use one to append the state or
            country the geocoder needs).
    """

    def __init__(
        self,
        *,
        extract: Callable[[Response, BaseSource | None], Any] | None = None,
        address: str | Callable[..., str] = "address",
    ):
        self.extract = extract
        self.address = address

    def __call__(
        self, response: Response, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        params = source.params if source is not None else {}
        query, field = _resolve_address(self.address, params)
        reported = params.get(field, query)
        try:
            location = geocode(query)
        except ArcGisError as e:
            raise SourceArgumentNotFound(field, reported) from e

        data = self.extract(response, source) if self.extract else response.json()
        features = data["features"] if isinstance(data, dict) else data
        for feature in features:
            ring = feature["geometry"]["coordinates"][0]
            if point_in_polygon(location["x"], location["y"], ring):
                return [feature["properties"]]
        raise SourceArgumentNotFound(field, reported)
