"""
Pozi GIS Service platform (BaseSource architecture).

Pozi hosts council waste-collection lookups two ways, both resolved by a
point (lat/lng):

  GeoJSON zones (e.g. Frankston, Bendigo):
      A static GeoJSON file of zone polygons is fetched once; the point
      (given directly, or geocoded from an address first) is matched
      client-side via point-in-polygon. ``PoziGeoJsonRetriever`` does the
      acquisition (the GeoJSON GET, plus an optional geocode GET);
      ``PoziGeoJsonParser`` does the point-in-polygon match (no I/O).

  WFS spatial query (e.g. Vincent):
      The point (geocoded from an address via the ArcGIS World GeocodeServer)
      is sent to a Pozi QGIS WFS endpoint as a server-side spatial-intersects
      filter. ``PoziWfsRetriever`` issues both requests; ``PoziWfsParser``
      extracts the matching feature's properties (no I/O).

  WFS address lookup (e.g. Bathurst):
      The layer holds one feature per property, with its address as an
      attribute, so no geocoding is needed. ``PoziAddressRetriever`` asks for
      the properties matching the house number, street and suburb;
      ``PoziAddressParser`` picks the property (no I/O).

The parsers return the matching zone's ``properties`` dict as a 0- or
1-item list (``[]`` when the point matched nothing), for a source's
``preprocess = preprocessors.RecurrenceExpander(_describe)`` to expand into
concrete collection dates. An address/lookup source built on either
retriever should set ``RAISE_ON_EMPTY = True`` so a point outside every zone
(or an address WFS finds nothing for) surfaces as a clear argument error
instead of a silently-empty schedule.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypedDict
from xml.sax.saxutils import escape

from waste_collection_schedule import response_shape
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc


class PoziError(Exception):
    """Base for a Pozi-platform failure that isn't a source argument error.

    E.g. a tenant's dataset-discovery API advertising no QGIS project for a
    layer a source expects to be there — an operational failure, not a bad
    address, so it isn't a SourceArgument* exception.
    """


if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.retrievers import Response

_LOGGER = logging.getLogger(__name__)


class _FeatureCollection(TypedDict):
    """The GeoJSON/WFS ``FeatureCollection`` shape every parser here relies on."""

    features: list


# --------------------------------------------------------------------------- #
# GeoJSON zone lookup (client-side point-in-polygon)
# --------------------------------------------------------------------------- #


class PoziGeoJsonRetriever(RetrieverFunc):
    """Fetch a Pozi GeoJSON zone file and return it alongside the query point.

    Two ways to get the point (give exactly one):

    * ``lat`` / ``lon`` -- ``source.params`` field names holding the point
      directly (e.g. a ``config_params.coords()`` param).
    * ``address`` -- a ``source.params`` field name holding a free-text
      address, resolved to a point by ``geocode`` (a
      ``callable(address, source) -> (lat, lng)``, e.g. :func:`geocode_earth`).

    Returns ``(response, lat, lng)`` raw -- the point-in-polygon match itself
    is pure computation, done by :class:`PoziGeoJsonParser` with no further
    I/O. Pair the two.
    """

    def __init__(
        self,
        url: str,
        *,
        lat: str | None = "lat",
        lon: str | None = "lon",
        address: str | None = None,
        geocode: Callable[[str, BaseSource], tuple[float, float]] | None = None,
        timeout: int = 20,
    ):
        self.url = url
        self.lat = None if address is not None else lat
        self.lon = None if address is not None else lon
        self.address = address
        self.geocode = geocode
        self.timeout = timeout

    def __call__(self, source: BaseSource) -> tuple[Response, float, float]:
        if self.address is not None:
            if self.geocode is None:
                raise SourceArgumentNotFound(
                    self.address, None, "no geocoder configured for this source"
                )
            address_value = source.params[self.address]
            lat, lng = self.geocode(address_value, source)
        else:
            assert self.lat is not None and self.lon is not None
            lat = float(source.params[self.lat])
            lng = float(source.params[self.lon])

        response = source.session.get(self.url, timeout=self.timeout)
        return response, lat, lng


class PoziGeoJsonParser(Parser["list[dict[str, Any]]"]):
    """Match the query point against GeoJSON zone polygons; no I/O.

    Returns the matching zone's ``properties`` as a 0- or 1-item list: ``[]``
    when the point falls outside every zone (an address/lookup source then
    relies on ``RAISE_ON_EMPTY`` to surface that as a clear argument error,
    rather than this parser guessing which argument was at fault).
    """

    def __call__(
        self,
        raw: tuple[Response, float, float],
        source: BaseSource | None = None,
    ) -> list[dict[str, Any]]:
        response, lat, lng = raw
        response.raise_for_status()
        data = response_shape.validate(
            response.json(),
            _FeatureCollection,
            source_name=response_shape.source_name(source),
        )
        features = data["features"]
        response_shape.expect(
            bool(features),
            source_name=response_shape.source_name(source),
            detail="Pozi GeoJSON zone file has no features",
            raw=data,
        )

        for feature in features:
            if _point_in_geometry(lat, lng, feature.get("geometry", {})):
                _LOGGER.debug(
                    "Point (%s, %s) matched zone: %s",
                    lat,
                    lng,
                    feature.get("properties", {}),
                )
                return [feature.get("properties", {})]
        return []


def geocode_earth(
    address: str,
    source: BaseSource,
    *,
    api_key: str,
    boundary_gid: str | None = None,
    layers: str = "address,street",
    timeout: int = 20,
) -> tuple[float, float]:
    """Geocode an address via geocode.earth's autocomplete endpoint.

    Ahead of a :class:`PoziGeoJsonRetriever` lookup for a provider whose Pozi
    widget resolves a point but not an address itself (e.g. Frankston).
    Returns ``(lat, lng)``. Raises ``SourceArgumentNotFound`` when no
    candidate is found.
    """
    params: dict[str, str] = {"text": address, "api_key": api_key, "layers": layers}
    if boundary_gid is not None:
        params["boundary.gid"] = boundary_gid

    response = source.session.get(
        "https://api.geocode.earth/v1/autocomplete", params=params, timeout=timeout
    )
    response.raise_for_status()

    features = response.json().get("features", [])
    if not features:
        raise SourceArgumentNotFound("address", address)

    lng, lat = features[0]["geometry"]["coordinates"]
    return lat, lng


def _point_in_geometry(lat: float, lng: float, geometry: dict) -> bool:
    """Check if a point lies within a GeoJSON geometry (Polygon or MultiPolygon)."""
    geom_type = geometry.get("type", "")
    coords = geometry.get("coordinates", [])

    if geom_type == "Polygon":
        return _point_in_polygon(lng, lat, coords[0])
    if geom_type == "MultiPolygon":
        return any(_point_in_polygon(lng, lat, ring[0]) for ring in coords)

    return False


def _point_in_polygon(x: float, y: float, polygon: list[list[float]]) -> bool:
    """Ray-casting point-in-polygon test.

    Args:
        x: X coordinate (longitude) of the point.
        y: Y coordinate (latitude) of the point.
        polygon: List of [x, y] coordinate pairs forming the polygon ring.

    Returns:
        True if the point is inside the polygon.
    """
    n = len(polygon)
    inside = False
    xinters = 0.0

    p1x, p1y = polygon[0]
    for i in range(1, n + 1):
        p2x, p2y = polygon[i % n]
        if y > min(p1y, p2y):
            if y <= max(p1y, p2y):
                if x <= max(p1x, p2x):
                    if p1y != p2y:
                        xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                    if p1x == p2x or x <= xinters:
                        inside = not inside
        p1x, p1y = p2x, p2y

    return inside


# --------------------------------------------------------------------------- #
# WFS spatial query (server-side intersects filter)
# --------------------------------------------------------------------------- #


class PoziWfsRetriever(RetrieverFunc):
    """Geocode an address (ArcGIS), then query a Pozi QGIS WFS layer.

    Pozi's WFS endpoint has no address lookup of its own, so this always
    geocodes first via ``waste_collection_schedule.service.ArcGis.geocode``
    (the shared ArcGIS World GeocodeServer helper), then issues a
    spatial-intersects ``GetFeature`` request against the given WFS layer.
    Returns the raw HTTP Response; pair with :class:`PoziWfsParser`.

    Args:
        base_url: Base URL of the QGIS WFS server, or of a Pozi tenant dataset
            proxy that already points at a project (e.g.
            'https://vincent.pozi.com/proxy/v1/maps/waste/datasets/<id>').
            A ``callable(source) -> str`` for a proxy URL that must be looked
            up live instead of being hard-coded (a tenant republishing the
            project changes its id) — see :class:`PoziDatasetProxyUrl`.
        typename: WFS typename / layer name (e.g. 'Waste_Collection').
        map_path: Server-side path to the QGIS project file, for a WFS server
            that takes a MAP parameter directly. Omit it (the default) for a
            dataset proxy, which already points at a project and rejects one.
        address: ``source.params`` field with the address.
        timeout: Request timeout in seconds.
    """

    def __init__(
        self,
        base_url: str | Callable[[BaseSource], str],
        typename: str,
        *,
        map_path: str | None = None,
        address: str = "address",
        timeout: int = 20,
    ):
        self.base_url = base_url
        self.typename = typename
        self.map_path = map_path
        self.address = address
        self.timeout = timeout

    def __call__(self, source: BaseSource) -> Response:
        from waste_collection_schedule.service.ArcGis import (
            ArcGisGeocodeError,
            geocode,
        )

        address_value = source.params[self.address]
        try:
            location = geocode(address_value)
        except ArcGisGeocodeError as e:
            raise SourceArgumentNotFound(self.address, address_value) from e

        wfs_filter = (
            "<Filter>"
            "<Intersects>"
            "<PropertyName>geom</PropertyName>"
            '<Point xmlns="http://www.opengis.net/gml" srsName="EPSG:4326">'
            f'<pos srsDimension="2">{location["x"]} {location["y"]}</pos>'
            "</Point>"
            "</Intersects>"
            "</Filter>"
        )
        params: dict[str, str] = {
            "TYPENAME": self.typename,
            "LAYERS": self.typename.replace("_", " "),
            "STYLES": "default",
            "SERVICE": "WFS",
            "REQUEST": "GetFeature",
            "VERSION": "1.1.0",
            "SRSNAME": "EPSG:4326",
            "OUTPUTFORMAT": "application/json",
            "FILTER": wfs_filter,
        }
        if self.map_path is not None:
            params["MAP"] = self.map_path

        base_url = self.base_url(source) if callable(self.base_url) else self.base_url
        return source.session.get(base_url, params=params, timeout=self.timeout)


class PoziDatasetProxyUrl:
    """Look up a Pozi tenant's dataset-proxy URL for a QGIS project, live.

    Some Pozi tenants stop serving a layer from their own QGIS WFS server but
    still publish it through their embedded Pozi viewer, which reads the
    project through the tenant's own dataset-discovery API instead of a fixed
    WFS endpoint. Pass an instance of this as :class:`PoziWfsRetriever`'s
    ``base_url`` to resolve it fresh on every request, since the id changes
    whenever the tenant republishes the project.
    """

    def __init__(
        self,
        datasets_api_url: str,
        *,
        dataset_type: int = 1,
        timeout: int = 20,
    ):
        self.datasets_api_url = datasets_api_url
        self.dataset_type = dataset_type
        self.timeout = timeout

    def __call__(self, source: BaseSource) -> str:
        r = source.session.get(self.datasets_api_url, timeout=self.timeout)
        r.raise_for_status()

        for group in r.json().get("mapdatasets", []):
            for dataset in group.get("datasets", []):
                if dataset.get("type") == self.dataset_type and dataset.get("url"):
                    return dataset["url"]

        raise PoziError(
            f"No QGIS project dataset advertised at {self.datasets_api_url}"
        )


class PoziWfsParser(Parser["list[dict[str, Any]]"]):
    """Extract the first matching feature's properties from a WFS response.

    No I/O. Returns ``[]`` when the spatial filter matched nothing -- a
    legitimate "address outside the service area" result, not a shape
    change, so an address/lookup source relies on ``RAISE_ON_EMPTY`` rather
    than this parser raising.
    """

    def __call__(
        self,
        response: Response,
        source: BaseSource | None = None,
    ) -> list[dict[str, Any]]:
        response.raise_for_status()
        data = response_shape.validate(
            response.json(),
            _FeatureCollection,
            source_name=response_shape.source_name(source),
        )
        features = data["features"]
        if not features:
            return []
        props = features[0].get("properties", {})
        _LOGGER.debug("WFS query matched: %s", props)
        return [props]


# --------------------------------------------------------------------------- #
# WFS address lookup (one feature per property)
# --------------------------------------------------------------------------- #


def _street_address(value: str) -> str:
    """The house number and street of an address, without a suburb after a comma."""
    return " ".join(value.split(",")[0].split())


class PoziAddressRetriever(RetrieverFunc):
    """Query a Pozi WFS layer that holds one feature per property, by address.

    The street type is left out of the query, because the layer spells it out
    ("Street") where users often abbreviate it ("St"). Returns the raw HTTP
    Response; pair with :class:`PoziAddressParser`, which picks the property.

    Args:
        base_url: WFS URL, or a ``callable(source) -> str`` looking it up live
            (see :class:`PoziDatasetProxyUrl`).
        typename: WFS typename / layer name (e.g. 'Waste_Collections').
        address: ``source.params`` field with the house number and street.
        suburb: ``source.params`` field with the suburb.
        address_property: Feature property holding the full address.
        max_features: Upper limit of properties to return.
        timeout: Request timeout in seconds.
    """

    def __init__(
        self,
        base_url: str | Callable[[BaseSource], str],
        typename: str,
        *,
        address: str = "address",
        suburb: str = "suburb",
        address_property: str = "Address",
        max_features: int = 50,
        timeout: int = 20,
    ):
        self.base_url = base_url
        self.typename = typename
        self.address = address
        self.suburb = suburb
        self.address_property = address_property
        self.max_features = max_features
        self.timeout = timeout

    def _pattern(self, source: BaseSource) -> str:
        words = _street_address(source.params[self.address]).split()
        if len(words) > 2:
            words = words[:-1]
        suburb = source.params[self.suburb].split()
        # Wildcards inside the suburb: the data is not consistent about spaces.
        return "%".join([" ".join(words) + " ", *suburb, ""])

    def __call__(self, source: BaseSource) -> Response:
        wfs_filter = (
            "<Filter>"
            '<PropertyIsLike wildCard="%" singleChar="_" escapeChar="!" '
            'matchCase="false">'
            f"<PropertyName>{self.address_property}</PropertyName>"
            f"<Literal>{escape(self._pattern(source))}</Literal>"
            "</PropertyIsLike>"
            "</Filter>"
        )
        base_url = self.base_url(source) if callable(self.base_url) else self.base_url
        return source.session.get(
            base_url,
            params={
                "SERVICE": "WFS",
                "REQUEST": "GetFeature",
                "VERSION": "1.1.0",
                "TYPENAME": self.typename,
                "OUTPUTFORMAT": "application/json",
                "MAXFEATURES": str(self.max_features),
                "FILTER": wfs_filter,
            },
            timeout=self.timeout,
        )


class PoziAddressParser(Parser["list[dict[str, Any]]"]):
    """Pick the property the user means from a :class:`PoziAddressRetriever` reply.

    A property whose address starts with what the user entered wins ("230 Howick
    St" for "230 Howick Street"). Otherwise the only match is taken, and several
    are offered as suggestions rather than guessing, without the suburb so that
    one can be entered as it is. Returns the ``properties`` as a 1-item list.
    """

    def __init__(
        self,
        address: str = "address",
        suburb: str = "suburb",
        address_property: str = "Address",
    ):
        self.address = address
        self.suburb = suburb
        self.address_property = address_property

    def __call__(
        self,
        response: Response,
        source: BaseSource | None = None,
    ) -> list[dict[str, Any]]:
        response.raise_for_status()
        data = response_shape.validate(
            response.json(),
            _FeatureCollection,
            source_name=response_shape.source_name(source),
        )
        found: dict[str, dict[str, Any]] = {}
        for feature in data["features"]:
            properties = feature.get("properties", {})
            name = " ".join(str(properties.get(self.address_property) or "").split())
            found.setdefault(name, properties)

        entered = source.params[self.address] if source is not None else ""
        suburb = source.params[self.suburb] if source is not None else ""
        wanted = _street_address(entered).casefold()
        exact = [name for name in found if name.casefold().startswith(wanted)]
        candidates = exact or list(found)
        if not candidates:
            raise SourceArgumentNotFound(self.address, entered)
        if len(candidates) > 1:
            suburb_onwards = rf"\s+{re.escape(' '.join(suburb.split()))}\b.*$"
            raise SourceArgumentNotFoundWithSuggestions(
                self.address,
                entered,
                [
                    re.sub(suburb_onwards, "", name, flags=re.IGNORECASE)
                    for name in candidates
                ],
            )
        return [found[candidates[0]]]
