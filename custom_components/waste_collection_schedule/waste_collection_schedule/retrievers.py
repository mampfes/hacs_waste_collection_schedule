"""Standard retrieval methods for waste collection sources.

Each retriever is a typed callable that takes a source instance and returns a
raw HTTP response. A retriever is configured either declaratively (passing the
URL/params/headers to its constructor, optionally as callables resolved against
``source.params``) or implicitly via the zero-config default instances, which
read ``API_URL`` / ``_params`` / ``_headers`` etc. from the source.

Every curl_cffi retriever issues its request through the single shared
``source.session`` (created once per source, browser-impersonating), so the
connection, cookies and TLS handshake are reused across the retrieve step and
any follow-up requests a parser makes. Retrievers never construct their own
session. A retriever only does HTTP: it must not inspect or parse the response
body (that is the parser's job), which keeps retrieve and parse orthogonal.

Preferred retrievers (curl_cffi, browser impersonation — works on
Cloudflare-protected sites and regular sites alike):

    retrieve = retrievers.http_get    # zero-config GET — default in BaseSource
    retrieve = retrievers.http_post   # zero-config POST

    # or configured explicitly:
    retrieve = retrievers.HttpGetRetriever(url="https://example.com/api")
    retrieve = retrievers.HttpGetRetriever(url=lambda uprn: f".../{uprn}")

Explicit fallback (plain requests — only use if curl_cffi causes a specific
problem):

    retrieve = retrievers.LegacyHttpGetRetriever(url=...)
    retrieve = retrievers.LegacyHttpPostRetriever(url=...)
    retrieve = retrievers.LegacySslHttpGetRetriever(url=...)
"""

from __future__ import annotations

import datetime
import json
import logging
import math
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol, TypeVar, cast
from urllib.parse import urljoin, urlparse
from weakref import WeakKeyDictionary

import requests as _plain_requests
from bs4 import BeautifulSoup, Tag
from curl_cffi.requests import RequestsError as _CurlRequestsError
from curl_cffi.requests.exceptions import HTTPError as _CurlHTTPError

from waste_collection_schedule import tls

if TYPE_CHECKING:
    from curl_cffi import requests as _cffi_requests

    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

T = TypeVar("T")

type Response = "_plain_requests.Response | _cffi_requests.Response"

type HeadersType = Mapping[str, str | None] | None
type ParamsType = dict | list | tuple | None
type JsonType = dict | list | None

type SourceParams = dict[str, Any]
type UrlArgs = Callable[..., str] | str
type ParamsArgs = Callable[..., ParamsType] | ParamsType
type HeadersArgs = Callable[..., HeadersType] | HeadersType
type AnyArgs = Callable[..., Any] | Any
type JsonArgs = Callable[..., JsonType] | JsonType


def _plain_headers(headers: HeadersType) -> dict[str, str] | None:
    """Drop ``None`` header values for plain ``requests``.

    curl_cffi treats a ``None`` value as "suppress this default header", which
    is why HeadersType allows it. requests has no such concept and its stubs
    reject it, so the Legacy* retrievers strip those entries instead.
    """
    if headers is None:
        return None
    return {key: value for key, value in headers.items() if value is not None}


# Maximum Retry-After delay (in seconds) that a shared retriever will sleep for
# before retrying once. Longer delays fail fast so Home Assistant's update loop
# is never blocked for long.
DEFAULT_MAX_RETRY_AFTER: float = 15.0

# Upper bound for a parsed Retry-After. A longer (or absurd) value would skip the
# host until Home Assistant restarts, or overflow the deadline's datetime.
_RETRY_AFTER_CEILING: float = 24 * 60 * 60

# Per-host rate-limit cooldowns: lowercase host -> (monotonic_deadline, wall_deadline).
_HOST_COOLDOWNS: dict[str, tuple[float, float]] = {}
_HOST_COOLDOWNS_LOCK = threading.Lock()


class RateLimitedError(_CurlHTTPError):
    """The provider rate-limited the request (HTTP 429 or 503 with Retry-After).

    Raised instead of a bare ``HTTPError`` when a provider replies with HTTP 429
    (or HTTP 503 carrying a ``Retry-After`` header) and the retry delay exceeds
    ``max_retry_after``, when a single retry after a short ``Retry-After`` is
    still rate-limited, when a 429 carries no ``Retry-After`` header, or when a
    request is skipped because the host is still within an active cooldown
    window. Still an ``HTTPError``, so callers handling an error status keep
    working.
    """

    def __init__(
        self,
        message: str,
        *,
        response: Response | None = None,
        retry_after: float | None = None,
        retry_at: datetime.datetime | None = None,
    ) -> None:
        super().__init__(message, response=response)
        self.retry_after = retry_after
        self.retry_at = retry_at


def clear_rate_limit_cooldowns() -> None:
    """Clear all remembered per-host Retry-After cooldowns."""
    with _HOST_COOLDOWNS_LOCK:
        _HOST_COOLDOWNS.clear()


def _get_retry_after_header(headers: Any) -> str | None:
    """Return the Retry-After header value (case-insensitive), or None."""
    if not isinstance(headers, Mapping):
        return None
    value = headers.get("Retry-After")
    if value is None:
        value = headers.get("retry-after")
    if value is None:
        for key, candidate in headers.items():
            if isinstance(key, str) and key.lower() == "retry-after":
                value = candidate
                break
    return value if isinstance(value, str) else None


def _parse_retry_after(headers: Any, *, now: float | None = None) -> float | None:
    """Parse an HTTP Retry-After header into a non-negative delay in seconds.

    Supports both delta-seconds (e.g. ``"120"``) and HTTP-date values per
    RFC 9110 §10.2.3. Past HTTP-dates clamp to ``0.0`` and delays above one day
    to one day; missing or invalid headers return ``None``.
    """
    raw = _get_retry_after_header(headers)
    if raw is None:
        return None
    raw = raw.strip()
    if not raw:
        return None

    try:
        seconds = float(raw)
    except ValueError:
        seconds = None
    if seconds is not None:
        if not math.isfinite(seconds) or seconds < 0:
            return None
        return min(seconds, _RETRY_AFTER_CEILING)

    try:
        retry_dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if retry_dt is None:
        return None
    if retry_dt.tzinfo is None:
        retry_dt = retry_dt.replace(tzinfo=datetime.UTC)
    now_ts = time.time() if now is None else now
    return min(max(0.0, retry_dt.timestamp() - now_ts), _RETRY_AFTER_CEILING)


def _cooldown_host(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    return host or None


def _check_host_cooldown(url: str) -> None:
    """Raise RateLimitedError immediately if ``url``'s host is in cooldown."""
    host = _cooldown_host(url)
    if not host:
        return
    with _HOST_COOLDOWNS_LOCK:
        entry = _HOST_COOLDOWNS.get(host)
        if entry is None:
            return
        mono_deadline, wall_deadline = entry
        remaining = mono_deadline - time.monotonic()
        if remaining <= 0:
            _HOST_COOLDOWNS.pop(host, None)
            return

    retry_at = datetime.datetime.fromtimestamp(wall_deadline, tz=datetime.UTC)
    raise RateLimitedError(
        f"Skipping request to {url}: host {host} is rate-limited for another "
        f"{math.ceil(remaining)} s (until {retry_at.strftime('%Y-%m-%dT%H:%M:%SZ')})",
        retry_after=remaining,
        retry_at=retry_at,
    )


def _record_host_cooldown(url: str, delay: float) -> datetime.datetime | None:
    """Record a per-host cooldown for ``delay`` seconds and return its UTC deadline."""
    if delay <= 0:
        return None
    mono_deadline = time.monotonic() + delay
    wall_deadline = time.time() + delay
    host = _cooldown_host(url)
    if host:
        with _HOST_COOLDOWNS_LOCK:
            existing = _HOST_COOLDOWNS.get(host)
            if existing is None or mono_deadline > existing[0]:
                _HOST_COOLDOWNS[host] = (mono_deadline, wall_deadline)
    return datetime.datetime.fromtimestamp(wall_deadline, tz=datetime.UTC)


def _build_rate_limited_error(
    url: str,
    status: int,
    response: Response,
    delay: float | None,
    retry_at: datetime.datetime | None,
) -> RateLimitedError:
    if delay is not None and retry_at is not None:
        message = (
            f"{url} rate-limited the request (HTTP {status}); "
            f"retry after {math.ceil(delay)} s "
            f"(around {retry_at.strftime('%Y-%m-%dT%H:%M:%SZ')})"
        )
    elif delay is not None:
        message = (
            f"{url} rate-limited the request (HTTP {status}); "
            f"retry after {math.ceil(delay)} s"
        )
    else:
        message = f"{url} rate-limited the request (HTTP {status})"
    return RateLimitedError(
        message,
        response=response,
        retry_after=delay,
        retry_at=retry_at,
    )


def _send_with_retry_after(
    send: Callable[[], Response],
    url: str,
    *,
    honor_retry_after: bool = True,
    max_retry_after: float = DEFAULT_MAX_RETRY_AFTER,
) -> Response:
    """Send a request while honoring HTTP 429 (and 503) Retry-After headers.

    If the host has an active cooldown, fail fast without sending a request.
    On HTTP 429 (or HTTP 503 with a valid ``Retry-After`` header), wait and
    retry once when the requested delay is at most ``max_retry_after`` seconds;
    otherwise record the host cooldown and raise :class:`RateLimitedError`.
    """
    if not honor_retry_after:
        return send()

    _check_host_cooldown(url)
    response = send()
    status = getattr(response, "status_code", None)
    if status not in (429, 503):
        return response

    delay = _parse_retry_after(getattr(response, "headers", None))
    if status == 503 and delay is None:
        return response

    # Waiting does not get past a challenge, and its own error is clearer.
    _raise_on_cloudflare_challenge(response, url)
    if delay is not None and delay <= max_retry_after:
        _LOGGER.debug(
            "%s returned HTTP %s with Retry-After=%.1fs; waiting and retrying once",
            url,
            status,
            delay,
        )
        if delay > 0:
            time.sleep(delay)
        response = send()
        status = getattr(response, "status_code", None)
        if status not in (429, 503):
            return response
        delay = _parse_retry_after(getattr(response, "headers", None))
        if status == 503 and delay is None:
            return response
        _raise_on_cloudflare_challenge(response, url)

    retry_at = _record_host_cooldown(url, delay) if delay is not None else None
    raise _build_rate_limited_error(url, status, response, delay, retry_at)


class RetrieverFunc(Protocol):
    """A callable that fetches a raw HTTP response for a source.

    This is the structural contract every retriever satisfies: a callable
    taking the source and returning a raw HTTP response. It carries only the
    ``__call__`` member so that a source can override ``retrieve`` with either a
    configured retriever instance or a plain ``def retrieve(self, source)``
    method without tripping ``reportIncompatibleVariableOverride``.
    """

    def __call__(self, source: BaseSource) -> Response: ...


class _BaseRetriever:
    """Concrete base for the configured HTTP retrievers.

    Provides the shared ``_resolve`` helper. The configured retriever classes
    inherit from this; service-specific retrievers that don't need ``_resolve``
    subclass :class:`RetrieverFunc` (the protocol) directly.
    """

    def _resolve(self, mapping: Callable[..., T] | T, source: BaseSource) -> T:
        """Resolve a constructor argument against the source's params.

        If ``mapping`` is callable, call it with ``**source.params`` so a
        source's user-supplied arguments flow into the URL/params/headers.
        Otherwise return the literal value.
        """
        if callable(mapping):
            return cast("T", mapping(**source.params))
        return cast("T", mapping)


class HttpGetRetriever(_BaseRetriever):
    """HTTP GET using curl_cffi (browser impersonation).

    Works on both regular endpoints and Cloudflare-protected sites. Each
    constructor argument may be a literal or a callable resolved against
    ``source.params``.
    """

    def __init__(
        self,
        url: UrlArgs,
        params: ParamsArgs = None,
        headers: HeadersArgs = None,
        timeout: int = 30,
        *,
        honor_retry_after: bool = True,
        max_retry_after: float = DEFAULT_MAX_RETRY_AFTER,
    ):
        if max_retry_after < 0:
            raise ValueError("max_retry_after must not be negative")
        self.url = url
        self.params = params
        self.headers = headers
        self.timeout = timeout
        self.honor_retry_after = honor_retry_after
        self.max_retry_after = max_retry_after

    def __call__(self, source: BaseSource) -> Response:
        url = self._resolve(self.url, source)
        params = self._resolve(self.params, source)
        headers = self._resolve(self.headers, source)
        return _send_with_retry_after(
            lambda: source.session.get(
                url,
                params=params,
                headers=headers,
                timeout=self.timeout,
            ),
            url,
            honor_retry_after=self.honor_retry_after,
            max_retry_after=self.max_retry_after,
        )


class HttpPostRetriever(_BaseRetriever):
    """HTTP POST using curl_cffi (browser impersonation).

    Works on both regular endpoints and Cloudflare-protected sites. Each
    constructor argument may be a literal or a callable resolved against
    ``source.params``.
    """

    def __init__(
        self,
        url: UrlArgs,
        params: ParamsArgs = None,
        data: AnyArgs = None,
        json: JsonArgs = None,
        headers: HeadersArgs = None,
        timeout: int = 30,
        *,
        honor_retry_after: bool = True,
        max_retry_after: float = DEFAULT_MAX_RETRY_AFTER,
    ):
        if max_retry_after < 0:
            raise ValueError("max_retry_after must not be negative")
        self.url = url
        self.params = params
        self.data = data
        self.json = json
        self.headers = headers
        self.timeout = timeout
        self.honor_retry_after = honor_retry_after
        self.max_retry_after = max_retry_after

    def __call__(self, source: BaseSource) -> Response:
        url = self._resolve(self.url, source)
        params = self._resolve(self.params, source)
        data = self._resolve(self.data, source)
        json_body = self._resolve(self.json, source)
        headers = self._resolve(self.headers, source)
        return _send_with_retry_after(
            lambda: source.session.post(
                url,
                params=params,
                data=data,
                json=json_body,
                headers=headers,
                timeout=self.timeout,
            ),
            url,
            honor_retry_after=self.honor_retry_after,
            max_retry_after=self.max_retry_after,
        )


class TwoStepRetriever(_BaseRetriever):
    """Resolve a key via a lookup request, then fetch the schedule with it.

    The common "address/postcode -> id -> collections" shape, used by ~50
    sources that currently hand-roll a two-request ``retrieve``. Provide:

    * ``lookup_url`` -- the lookup URL (or a callable resolved against
      ``source.params``), requested when no direct key is available;
    * ``extract`` -- ``callable(lookup_response, source) -> key``; it pulls the
      key out of the lookup response and may raise ``SourceArgumentNotFound`` /
      ``SourceArgumentNotFoundWithSuggestions`` to report a bad lookup;
    * ``schedule_url`` -- ``callable(key, **source.params) -> str`` for the
      final schedule request;
    * ``direct_key`` (optional) -- ``callable(source) -> key | None``; when it
      returns a key the lookup is skipped (e.g. the user supplied the id
      directly).

    Both requests use the shared ``source.session`` (curl_cffi)::

        retrieve = retrievers.TwoStepRetriever(
            lookup_url=lambda postcode, **_: f"{LOOKUP}/{postcode}",
            extract=_pick_uprn,
            schedule_url=lambda key, **_: f"{COLLECTIONS}/{key}",
            direct_key=lambda source: source.params.get("uprn"),
        )
    """

    def __init__(
        self,
        *,
        lookup_url: UrlArgs,
        extract: Callable[..., Any],
        schedule_url: Callable[..., str],
        direct_key: Callable[[BaseSource], Any] | None = None,
        headers: HeadersArgs = None,
    ):
        self.lookup_url = lookup_url
        self.extract = extract
        self.schedule_url = schedule_url
        self.direct_key = direct_key
        self.headers = headers

    def __call__(self, source: BaseSource) -> Response:
        # Same headers on both calls; e.g. an Accept: application/json that some
        # content-negotiating APIs need to return JSON rather than XML.
        headers = self._resolve(self.headers, source)
        key = self.direct_key(source) if self.direct_key else None
        if key is None:
            lookup = source.session.get(
                self._resolve(self.lookup_url, source), headers=headers
            )
            key = self.extract(lookup, source)
        return source.session.get(
            self.schedule_url(key, **source.params), headers=headers
        )


class LookupChainRetriever(_BaseRetriever):
    """Narrow an address through successive lookups, then fetch the schedule.

    :class:`TwoStepRetriever` generalised past a single lookup, for a provider
    whose address resolves one level at a time: municipality, then the street
    within that municipality, then whatever comes below it. Each level's answer
    is the input to the next, so the lookups cannot be issued in parallel or
    folded into one request.

    Each entry in ``steps`` is a ``callable(source, keys) -> key``, where
    ``keys`` is the tuple of ids resolved so far, raising
    ``SourceArgumentNotFound*`` / ``SourceArgAmbiguous*`` for a level that did
    not resolve. Declare it as a :class:`Lookup`: the level's request as
    configuration (one level a POST with form data, the next a GET with query
    params) and a ``pick`` that only reads the reply, which is where each
    level's own matching and normalisation rules go.

    What a step must not be is a function in the source module that issues the
    request itself. That is a retriever the next provider on the same platform
    cannot reach, and ``def`` rather than ``class`` does not change that:
    ``test_pipeline_sources_do_not_hand_roll_retrieval`` gates it (#7139). A
    platform's own multi-request conversation belongs in its ``service/``
    module (``service/Abfallkalender.py``'s ``AbfallkalenderRetriever``).

    A key is whatever the next request needs, not necessarily an id. A level
    that yields several values at once returns them together (verl_de reads a
    middleware key and a page id off one page, as a NamedTuple, because a
    second step would mean a second identical GET), and a level whose answer
    *is* the download address returns that, leaving ``url`` to hand it straight
    back (``url=lambda *keys, **_: keys[-1]``, as kwu_de does with a scraped
    link).

    The schedule request is built from every resolved key, positionally, plus
    the source's params. It is a GET by default::

        retrieve = retrievers.LookupChainRetriever(
            steps=(
                retrievers.Lookup(f"{API}/municipalities", pick=_municipality_id),
                retrievers.Lookup(
                    f"{API}/streets",
                    params=lambda municipality_id, **_: {"GemeindeID": municipality_id},
                    pick=_street_id,
                ),
            ),
            url=f"{API}/content.php",
            params=lambda municipality_id, street_id, **_: {
                "GemeindeID": municipality_id,
                "StreetID": street_id,
            },
        )

    and a POST when the calendar is behind a download form rather than a URL,
    which is just as common on the German municipal platforms::

        retrieve = retrievers.LookupChainRetriever(
            steps=(retrievers.Lookup(STREETS_URL, pick=_street_id),),
            url=CALENDAR_URL,
            method="POST",
            data=lambda street_id, house_number, **_: {
                "strasse": street_id,
                "hausnr": house_number,
            },
        )

    Args:
        steps: the ordered lookups. Must not be empty.
        url: the schedule URL: a literal, or
            ``callable(*keys, **source.params) -> str`` when an id goes in the
            path.
        params: optional ``callable(*keys, **source.params) -> params``, for the
            (at least as common) case of the ids going in the query string.
            Applies to a POST too, where a provider splits its ids between the
            query string and the form body.
        method: ``"GET"`` (default) or ``"POST"`` for the schedule request.
        data: optional ``callable(*keys, **source.params) -> data`` form body,
            for ``method="POST"``.
        json: optional ``callable(*keys, **source.params) -> object`` JSON
            body, for ``method="POST"``.
        headers: optional headers for the schedule request.
        encoding: response encoding forced on the schedule response before its
            ``.text`` is read. ``None`` (default) leaves the transport's
            auto-detected encoding alone; several providers mis-declare their
            charset and corrupt umlauts otherwise.
        raise_for_status: raise on an error status instead of handing the error
            body to the parser. Off by default so the existing callers are
            unaffected.
        timeout: schedule-request timeout in seconds.
    """

    def __init__(
        self,
        *,
        steps: Sequence[Callable[[BaseSource, tuple], Any]],
        url: UrlArgs,
        params: Callable[..., ParamsType] | None = None,
        method: str = "GET",
        data: Callable[..., Any] | None = None,
        headers: HeadersArgs = None,
        encoding: str | None = None,
        raise_for_status: bool = False,
        timeout: int = 30,
        json: Callable[..., Any] | None = None,
    ):
        if not steps:
            raise ValueError("LookupChainRetriever requires at least one step")
        if method.upper() not in ("GET", "POST"):
            raise ValueError(
                f"unknown LookupChainRetriever method {method!r}: expected GET or POST"
            )
        if (data is not None or json is not None) and method.upper() != "POST":
            raise ValueError("LookupChainRetriever data/json requires method='POST'")
        self.json = json
        self.steps = steps
        self.url = url
        self.params = params
        self.method = method.upper()
        self.data = data
        self.headers = headers
        self.encoding = encoding
        self.raise_for_status = raise_for_status
        self.timeout = timeout

    def __call__(self, source: BaseSource) -> Response:
        keys: tuple[Any, ...] = ()
        for step in self.steps:
            keys = (*keys, step(source, keys))

        url = self.url(*keys, **source.params) if callable(self.url) else self.url
        params = (
            self.params(*keys, **source.params) if self.params is not None else None
        )
        headers = self._resolve(self.headers, source)

        if self.method == "POST":
            response = source.session.post(
                url,
                params=params,
                data=(
                    self.data(*keys, **source.params) if self.data is not None else None
                ),
                json=(
                    self.json(*keys, **source.params) if self.json is not None else None
                ),
                headers=headers,
                timeout=self.timeout,
            )
        else:
            response = source.session.get(
                url, params=params, headers=headers, timeout=self.timeout
            )

        if self.raise_for_status:
            response.raise_for_status()
        if self.encoding is not None:
            response.encoding = self.encoding
        return response


class FanOutRetriever(_BaseRetriever):
    """Fetch one response per target and return them all.

    :class:`YearlyRetriever` fans out over years; this fans out over whatever
    the provider splits its calendar by. A municipality that publishes one ICS
    feed per waste type (four rounds, four downloads) has no single response to
    retrieve, and the list of feeds is usually not known until an address has
    been resolved. Returns a *list* of responses, so pair it with
    :class:`~waste_collection_schedule.parsers.EachResponse` around whatever
    parser reads one::

        retrieve = retrievers.FanOutRetriever(
            prepare=retrievers.Lookup(AREA_URL, params=..., pick=_feed_urls),
            targets=lambda source, feed_urls: feed_urls,
            fetch=retrievers.Request(lambda url, feed_urls, **_: url),
        )
        parse = parsers.EachResponse(parsers.IcsParser())

    As with :class:`YearlyRetriever`, ``prepare`` and ``fetch`` are retrieval:
    declare them (a :class:`Lookup` or :class:`Chain` of them, a
    :class:`Request`) rather than writing them as functions in the source
    module, which ``test_pipeline_sources_do_not_hand_roll_retrieval`` gates
    (#7139). ``targets`` only lists what ``prepare`` found; it issues nothing.

    Args:
        targets: ``callable(source, context) -> Sequence`` listing what to
            fetch, one response each. ``context`` is whatever ``prepare``
            returned, or ``None`` when there is no ``prepare``. Usually a list
            of URLs, but any value ``fetch`` understands will do.
        prepare: optional ``callable(source) -> context``, run once before the
            targets are listed. This is where an address is resolved to the ids
            (or the session state) the feeds need, so that lookup happens once
            rather than once per feed.
        fetch: optional ``callable(source, target, context) -> Response``,
            issuing the request for one target through ``source.session``.
            Defaults to a plain GET of the target as a URL; pass one when the
            requests need cookies or headers carried over from ``prepare``. It
            may return ``None`` for a target that has nothing for this
            household, which is dropped rather than reaching the parser: a
            platform publishing one calendar per year tends to have gaps around
            a boundary year, and a missing year is not a failed fetch.
        include_prepared: return the response ``prepare`` produced as the first
            of the list, before the fetched ones. For a lookup whose own reply
            holds dates and also points at a further document (a garden-waste
            calendar PDF), so both are read by one ``parse``. ``prepare`` must
            then return a response.
    """

    def __init__(
        self,
        *,
        targets: Callable[[BaseSource, Any], Sequence[Any]],
        prepare: Callable[[BaseSource], Any] | None = None,
        fetch: Callable[[BaseSource, Any, Any], Response | None] | None = None,
        include_prepared: bool = False,
    ):
        if include_prepared and prepare is None:
            raise ValueError("FanOutRetriever include_prepared requires prepare")
        self.targets = targets
        self.prepare = prepare
        self.fetch = fetch
        self.include_prepared = include_prepared

    def __call__(self, source: BaseSource) -> list[Response]:
        context = self.prepare(source) if self.prepare is not None else None
        responses = (
            (
                self.fetch(source, target, context)
                if self.fetch is not None
                else source.session.get(target)
            )
            for target in self.targets(source, context)
        )
        fetched: list[Response] = [
            response for response in responses if response is not None
        ]
        if self.include_prepared:
            fetched.insert(0, cast("Response", context))
        return fetched


class Together(_BaseRetriever):
    """Run several retrievers and return all their responses as one list.

    For a provider that publishes a part of the schedule somewhere else, where
    the requests differ in more than their target: a calendar API answering POSTs,
    and a page with the bulky waste days. A retriever that returns ``None`` (a
    :class:`Request` whose ``when`` is False) adds nothing. Pair it with
    :class:`~waste_collection_schedule.parsers.RoutedResponses`::

        retrieve = retrievers.Together(
            retrievers.FanOutRetriever(targets=_years, fetch=...),
            retrievers.Request(BULKY_URL, when=lambda bulky_sector=None, **_: ...),
        )
    """

    def __init__(self, *retrievers: Callable[[BaseSource], Any]):
        self.retrievers = retrievers

    def __call__(self, source: BaseSource) -> list[Response]:
        responses: list[Response] = []
        for retriever in self.retrievers:
            found = retriever(source)
            if found is None:
                continue
            responses.extend(found if isinstance(found, list) else [found])
        return responses


class SelectRetriever(RetrieverFunc):
    """Select one configured retrieval flow from the source's parameters.

    Only the chosen flow runs. Errors propagate without trying another input
    mode, so an upstream failure cannot be mistaken for an invalid address.
    """

    def __init__(
        self,
        choose: Callable[[BaseSource], str],
        choices: Mapping[str, RetrieverFunc],
    ):
        self.choose = choose
        self.choices = dict(choices)

    def __call__(self, source: BaseSource) -> Any:
        return self.choices[self.choose(source)](source)


class LinkedAssetRetriever(RetrieverFunc):
    """Fetch an asset linked by a page, with a known fallback asset URL.

    ``pattern`` captures the asset URL in group 1. A missing link or a page
    transport failure uses ``fallback_url``; failures of the asset itself
    propagate. The page need not be accessible when the static asset is.
    """

    def __init__(
        self, page_url: str, *, pattern: str, fallback_url: str, timeout: int = 30
    ):
        self.page_url = page_url
        self.pattern = re.compile(pattern)
        self.fallback_url = fallback_url
        self.timeout = timeout

    def __call__(self, source: BaseSource) -> Response:
        asset_url = self.fallback_url
        try:
            page = source.session.get(self.page_url, timeout=self.timeout)
            match = self.pattern.search(page.text)
            if match:
                asset_url = urljoin(str(page.url), match.group(1))
        except (_plain_requests.RequestException, _CurlRequestsError):
            pass
        response = source.session.get(asset_url, timeout=self.timeout)
        response.raise_for_status()
        return response


class FirstMatchRetriever(_BaseRetriever):
    """Try interchangeable candidate requests; keep the first that answers.

    For a provider that serves one address's calendar from more than one place
    and will only tell you which of them is live by answering: a load-balanced
    pair of hosts (as with karlsruhe_de), a per-year path where next year's file
    appears at its own time, or both axes at once. The candidates are
    equivalent, so unlike :class:`LookupChainRetriever` there is nothing to
    resolve up front, and unlike :class:`FanOutRetriever` (which fetches every
    target and keeps them all) the search stops at the first response that is
    the calendar.

    The same idea already sits in two narrow, hard-coded forms elsewhere:
    :class:`AthosWasteManagementRetriever`'s ``fallback_url`` (a second URL
    tried when the first 404s) and the ICS platform's
    ``IcsYearRetriever.fallback_url`` (a second URL tried when the first came
    back empty). This is that pattern with the candidate list left open and the
    acceptance test named.

    Mechanics: build and issue the request for each candidate in turn. A
    candidate that raises (DNS, TLS, timeout) is skipped and its error
    remembered. The first response ``accept`` returns True for is returned. If
    no candidate is accepted, the last response received is returned anyway, so
    the parser's own shape check reports what the provider actually said rather
    than a bare transport error; only if every candidate raised is the last
    error re-raised::

        retrieve = retrievers.FirstMatchRetriever(
            candidates=[4, 6],
            url=lambda candidate, **_: API_URL.format(i=candidate),
            method="POST",
            data=lambda candidate, street, **_: {"strasse_n": street},
            accept=_has_events,
        )

    Args:
        candidates: what to try, in order, as ``callable(**source.params) ->
            Sequence`` or a literal sequence. A candidate is whatever the
            request template needs: a URL, a year, a (year, host) pair. An
            empty list is a configuration error, and raises.
        url: the request URL, as ``callable(candidate, **source.params) -> str``
            or a literal (for candidates that vary only the body).
        accept: ``callable(response) -> bool``, deciding whether a response is
            the real calendar rather than the empty stand-in an unserved
            candidate returns. Required, and deliberately not defaulted: what
            "unserved" looks like is provider knowledge, and a wrong guess here
            silently settles on the wrong host.
        method: ``"GET"`` (default) or ``"POST"``.
        params: optional query arguments, as
            ``callable(candidate, **source.params)`` or a literal.
        data: optional form body for ``method="POST"``, same calling
            convention.
        headers: optional headers, same calling convention.
        timeout: per-request timeout in seconds.
    """

    def __init__(
        self,
        *,
        candidates: Callable[..., Sequence[Any]] | Sequence[Any],
        url: Callable[..., str] | str,
        accept: Callable[[Response], bool],
        method: str = "GET",
        params: Callable[..., ParamsType] | ParamsType = None,
        data: Callable[..., Any] | Any = None,
        headers: Callable[..., HeadersType] | HeadersType = None,
        timeout: int = 30,
    ):
        if method.upper() not in ("GET", "POST"):
            raise ValueError(
                f"unknown FirstMatchRetriever method {method!r}: expected GET or POST"
            )
        if data is not None and method.upper() != "POST":
            raise ValueError("FirstMatchRetriever data requires method='POST'")
        self.candidates = candidates
        self.url = url
        self.accept = accept
        self.method = method.upper()
        self.params = params
        self.data = data
        self.headers = headers
        self.timeout = timeout

    def _for(self, mapping: Callable[..., T] | T, candidate: Any, source: BaseSource):
        """Resolve a per-candidate argument: the candidate, then the params."""
        if callable(mapping):
            return mapping(candidate, **source.params)
        return mapping

    def _request(self, source: BaseSource, candidate: Any) -> Response:
        url = self._for(self.url, candidate, source)
        params = self._for(self.params, candidate, source)
        headers = self._for(self.headers, candidate, source)
        if self.method == "POST":
            return source.session.post(
                url,
                params=params,
                data=self._for(self.data, candidate, source),
                headers=headers,
                timeout=self.timeout,
            )
        return source.session.get(
            url, params=params, headers=headers, timeout=self.timeout
        )

    def __call__(self, source: BaseSource) -> Response:
        candidates = list(self._resolve(self.candidates, source))
        if not candidates:
            raise ValueError("FirstMatchRetriever was given no candidates to try")

        last_response: Response | None = None
        last_error: Exception | None = None
        for candidate in candidates:
            try:
                response = self._request(source, candidate)
            # A candidate that cannot even be reached is simply not the live
            # one; the next candidate is the whole point of the list.
            except Exception as error:
                last_error = error
                continue
            last_response = response
            if self.accept(response):
                return response

        if last_response is not None:
            return last_response
        raise cast("Exception", last_error)


class Branch(NamedTuple):
    """One alternative feed for :class:`FallbackRetriever`.

    Args:
        label: names the branch. :class:`~waste_collection_schedule.parsers.FirstNonEmptyBranch`
            reads it to pick the parser for whatever this branch came back with,
            so the two sides agree on the branch's shape without the retriever
            knowing how it is parsed.
        fetch: issues this branch's request(s). Called as ``fetch(source)``, or
            as ``fetch(source, context)`` when the retriever has a ``prepare``
            step. With no ``prepare``, any ordinary retriever instance is a
            valid ``fetch`` unchanged.
        when: optional ``callable(**source.params) -> bool``. A branch the user
            has not configured (they supplied the other feed's arguments) is
            skipped without a request, rather than being asked a question it
            has no key for.
    """

    label: Any
    fetch: Callable[..., Any]
    when: Callable[..., bool] | None = None


class Attempt(NamedTuple):
    """What one :class:`Branch` came back with: its raw data, or its error."""

    label: Any
    raw: Any = None
    error: Exception | None = None


def reuse_prepared(source: BaseSource, context: Any) -> Any:
    """Branch fetch that re-reads what ``prepare`` already fetched, issuing nothing.

    For the case where the fallback is not a second request at all but a second
    reading of the page the first branch was found on: the page carries a short
    preview of the schedule *and* a link to the full feed, so when the feed is
    unavailable the preview already in hand is the fallback.
    """
    return context


def follow_link(
    pattern: str,
    *,
    selector: str = "a",
    attribute: str = "href",
    timeout: int = 30,
) -> Callable[..., Response]:
    """Branch fetch: GET the first link on the prepared page whose href matches.

    The "the page tells you where the real feed is" step, for a provider that
    mints the calendar's URL per address or per week and links to it from the
    address's page. The link is resolved against the page's own URL, so a
    relative href works. Nothing matching the pattern raises, which a
    :class:`FallbackRetriever` treats as this branch not working out::

        retrieve = retrievers.FallbackRetriever(
            retrievers.Branch("ics", retrievers.follow_link(r"\\.ics$")),
            retrievers.Branch("page", retrievers.reuse_prepared),
            prepare=_collection_page,
        )

    Args:
        pattern: regex searched against the attribute's value.
        selector: CSS selector for the candidate elements (default ``"a"``).
        attribute: the attribute holding the URL (default ``"href"``).
        timeout: request timeout in seconds.
    """
    compiled = re.compile(pattern)

    def fetch(source: BaseSource, context: Any) -> Response:
        soup = BeautifulSoup(context.text, "html.parser")
        for tag in soup.select(selector):
            value = tag.get(attribute)
            if isinstance(value, str) and compiled.search(value):
                return source.session.get(
                    urljoin(getattr(context, "url", "") or "", value), timeout=timeout
                )
        raise LookupError(
            f"no {selector}[{attribute}] matching {pattern!r} on the retrieved page"
        )

    return fetch


class FallbackRetriever(_BaseRetriever):
    """Try alternative feeds in order, stopping at the first that has the schedule.

    :class:`FirstMatchRetriever` chooses between interchangeable *requests*: one
    URL template, one parser, one ``accept`` test on the raw response. This
    chooses between whole *feeds* — an unofficial community API and the
    council's official map server, or a downloadable calendar and the preview
    already rendered on the page that links to it. They answer in different
    shapes, so each branch brings its own parser, and whether a branch worked
    out is only knowable once it has been parsed.

    That makes the decision span retrieve and parse, so retrieve hands over a
    *lazy* stream of :class:`Attempt`s and
    :class:`~waste_collection_schedule.parsers.FirstNonEmptyBranch` drives it —
    the same arrangement a paginating parser already uses to control how much of
    a lazy retriever it consumes. A later branch is never requested when an
    earlier one answered::

        retrieve = retrievers.FallbackRetriever(
            retrievers.Branch("community", _COMMUNITY_FEED, when=_has_record_id),
            retrievers.Branch("official", _OFFICIAL_LAYERS, when=_has_object_ids),
        )
        parse = parsers.FirstNonEmptyBranch(
            {"community": parsers.LabelledSections(...), "official": ArcGisMultiFeatureParser()}
        )

    A branch that raises is reported as a failed attempt rather than aborting
    the fetch, so an outage on the preferred feed falls through to the next one.
    The last branch attempted has the last word: if no branch produced records,
    its error (or its empty result) is what the source sees, so the user hears
    about the feed that was actually meant to serve them.

    Args:
        *branches: the :class:`Branch`es to try, in order. At least one is
            required; an empty list is a configuration error and raises.
        prepare: optional ``callable(source) -> context``, run once before any
            branch. This is where shared state is fetched exactly once — a
            resolved address, or the page both branches read — instead of each
            branch repeating it. When given, each branch's ``fetch`` is called
            as ``fetch(source, context)``; without it, as ``fetch(source)``.
    """

    def __init__(
        self,
        *branches: Branch,
        prepare: Callable[[BaseSource], Any] | None = None,
    ):
        if not branches:
            raise ValueError("FallbackRetriever was given no branches to try")
        self.branches = branches
        self.prepare = prepare

    def _fetch(self, branch: Branch, source: BaseSource, context: Any) -> Any:
        if self.prepare is not None:
            return branch.fetch(source, context)
        return branch.fetch(source)

    def _attempts(self, source: BaseSource, context: Any) -> Iterator[Attempt]:
        for branch in self.branches:
            if branch.when is not None and not branch.when(**source.params):
                continue
            try:
                raw = self._fetch(branch, source, context)
            # A branch that cannot be reached has not answered; the next branch
            # is the whole point of the list.
            except Exception as error:
                _LOGGER.debug(
                    "FallbackRetriever: branch %r did not answer: %s",
                    branch.label,
                    error,
                )
                yield Attempt(branch.label, None, error)
                continue
            yield Attempt(branch.label, raw, None)

    def __call__(self, source: BaseSource) -> Iterator[Attempt]:  # type: ignore[override]
        # prepare runs eagerly (it is this retriever's own request); the
        # branches are pulled by the parser, one at a time.
        context = self.prepare(source) if self.prepare is not None else None
        return self._attempts(source, context)


#: Default pattern for the JS chunks a Next.js page loads. Chunks have lived
#: under both ``/_next/static/chunks/`` and ``/_next/static/immutable/chunks/``,
#: so this accepts any ``.js`` path below ``/_next/static/``. Group 1 is the
#: chunk's href, resolved against the page URL; any ``?v=`` cache-buster after
#: the ``.js`` is dropped so the same chunk is only fetched once.
NEXT_CHUNK_PATTERN = r'src="([^"]*/_next/static/[^"?]+\.js)(?:\?[^"]*)?"'


# Statuses that mean a block, a rate limit or an outage rather than a stale
# Next.js action id or a missing chunk.
_UPSTREAM_ERROR_STATUSES = (403, 429, 502, 503, 504)


class NextActionRetriever(_BaseRetriever):
    """Call a Next.js "server action", then fetch the schedule with its result.

    Same two-step shape as :class:`TwoStepRetriever` (lookup -> key -> schedule)
    for sites whose address search is a React Server Component *server action*
    rather than a documented REST endpoint. There is no stable URL to call: the
    action is addressed by a 40+ hex-character id that Next.js mints at build
    time and only ever emits inside the page's JS bundle, so it has to be read
    out of the bundle and changes with every deployment.

    Mechanics:

    1. GET ``page_url`` and collect the JS chunk hrefs it loads
       (``chunk_pattern``, resolved against the page URL).
    2. GET the chunks one at a time and regex out every action id tagged with
       ``action_name``. Several stale ids from older deployments usually sit
       alongside the current one, and a chunk that fails to download is
       skipped.
    3. POST ``arguments`` to ``page_url`` as a JSON array with the
       ``next-action`` header set to each candidate id as it is found, until
       one is accepted (HTTP 200); the chunks after it are never downloaded.
       The winning id is remembered on the source instance, so a long-lived
       source (Home Assistant re-polls the same instance) skips the bundle scan
       on later fetches. When the remembered id is rejected (a new deployment
       rotated it), the bundle is scanned again straight away.

    A 403, 429, 502, 503 or 504 on a chunk or on the action call is raised
    rather than read as a stale id: it is a block, rate limit or outage, and
    trying more candidates would only add to the burst.
    4. Decode the RSC "flight" line prefixed ``result_prefix`` into the action's
       return value, hand it to ``extract`` to pull out the key, and GET
       ``schedule_url(key, **source.params)``.

    ``extract`` receives ``None`` when no candidate id was accepted or no result
    line came back, so a source can raise its own ``SourceArgumentNotFound*``
    for a bad address rather than a bare transport error::

        retrieve = retrievers.NextActionRetriever(
            page_url=BASE_URL,
            action_name="searchAddressAction",
            arguments=lambda street, house_number, **_: [f"{street} {house_number}"],
            extract=_first_address_id,
            schedule_url=lambda key, **_: f"{BASE_URL}/{key}/calendar.ics",
            direct_key=lambda source: source.params.get("uuid"),
        )

    Args:
        page_url: the page hosting the action; also the POST target (literal or
            ``callable(**source.params) -> str``).
        action_name: the exported action's name as it appears in the bundle,
            e.g. ``"searchAddressAction"``.
        arguments: the action's argument array (literal, or
            ``callable(**source.params) -> list``), sent as the JSON body.
        extract: ``callable(result, source) -> key``; ``result`` is the decoded
            action return value, or ``None`` if the call did not succeed.
        schedule_url: ``callable(key, **source.params) -> str`` for the final GET.
        direct_key: optional ``callable(source) -> key | None``; when it returns
            a key the whole action dance is skipped (the user supplied the id).
        chunk_pattern: regex whose group 1 is a JS chunk href
            (default :data:`NEXT_CHUNK_PATTERN`).
        result_prefix: the flight-line prefix carrying the return value
            (default ``"1:"``).
        headers: optional extra headers merged into every request.
        timeout: per-request timeout in seconds.
    """

    def __init__(
        self,
        *,
        page_url: UrlArgs,
        action_name: str,
        arguments: Callable[..., list] | list,
        extract: Callable[..., Any],
        schedule_url: Callable[..., str],
        direct_key: Callable[[BaseSource], Any] | None = None,
        chunk_pattern: str = NEXT_CHUNK_PATTERN,
        result_prefix: str = "1:",
        headers: HeadersArgs = None,
        timeout: int = 30,
    ):
        self.page_url = page_url
        self.action_name = action_name
        self.arguments = arguments
        self.extract = extract
        self.schedule_url = schedule_url
        self.direct_key = direct_key
        self.chunk_pattern = re.compile(chunk_pattern)
        self.action_pattern = re.compile(
            r'"([0-9a-f]{40,})"[\s\S]{0,120}?' + re.escape(action_name)
        )
        self.result_prefix = result_prefix
        self.headers = headers
        self.timeout = timeout
        # A retriever is a class attribute shared by every instance of the
        # source, so the accepted id is kept per source instance (weakly, so
        # a discarded source is not held alive by its cache entry).
        self._cache_by_source: WeakKeyDictionary[BaseSource, dict[str, Any]] = (
            WeakKeyDictionary()
        )

    def _cache(self, source: BaseSource) -> dict[str, Any]:
        """Per-source-instance store for the accepted action id."""
        cache = self._cache_by_source.get(source)
        if cache is None:
            cache = {"winner": None}
            self._cache_by_source[source] = cache
        return cache

    def _iter_candidates(
        self, source: BaseSource, page_url: str, headers: HeadersType
    ) -> Iterator[str]:
        """Yield the bundle's action ids one by one, downloading chunks lazily.

        The caller stops as soon as an id is accepted, so the remaining chunks
        are never fetched: fewer requests keep a rate-limited host (AWISTA's
        Vercel front answers bursts with HTTP 429) from blocking the lookup.
        """
        page = source.session.get(page_url, headers=headers, timeout=self.timeout)
        page.raise_for_status()

        seen: set[str] = set()
        for href in dict.fromkeys(self.chunk_pattern.findall(page.text)):
            try:
                chunk = source.session.get(
                    urljoin(page_url, href), headers=headers, timeout=self.timeout
                )
            # A single unavailable chunk must not sink the whole lookup: the
            # action id is only ever in one of them, and which one varies.
            except Exception:
                continue
            if chunk.status_code in _UPSTREAM_ERROR_STATUSES:
                # A block or an outage, not a missing chunk: the next chunk
                # would fail the same way.
                chunk.raise_for_status()
            if chunk.status_code != 200:
                continue
            for match in self.action_pattern.finditer(chunk.text):
                if match.group(1) not in seen:
                    seen.add(match.group(1))
                    yield match.group(1)

    def _invoke(
        self,
        source: BaseSource,
        page_url: str,
        action: str,
        body: str,
        headers: HeadersType,
    ) -> Any:
        response = source.session.post(
            page_url,
            headers={
                "content-type": "text/plain;charset=UTF-8",
                "accept": "text/x-component",
                "next-action": action,
                **(headers or {}),
            },
            data=body,
            timeout=self.timeout,
        )
        if response.status_code in _UPSTREAM_ERROR_STATUSES:
            # Rate limiting or an outage says nothing about the id; trying the
            # next candidate would only add to the burst.
            response.raise_for_status()
        if response.status_code != 200:
            return None
        for line in response.text.splitlines():
            if line.startswith(self.result_prefix):
                return json.loads(line[len(self.result_prefix) :])
        return None

    def _call_action(
        self, source: BaseSource, page_url: str, headers: HeadersType
    ) -> Any:
        body = json.dumps(self._resolve(self.arguments, source))
        cache = self._cache(source)

        tried: set[str] = set()
        if winner := cache["winner"]:
            tried.add(winner)
            result = self._invoke(source, page_url, winner, body, headers)
            if result is not None:
                return result
            # The deployment rotated the id: scan the current bundle again.
            cache["winner"] = None

        for action in self._iter_candidates(source, page_url, headers):
            if action in tried:
                continue
            tried.add(action)
            result = self._invoke(source, page_url, action, body, headers)
            if result is not None:
                cache["winner"] = action
                return result
        return None

    def __call__(self, source: BaseSource) -> Response:
        headers = self._resolve(self.headers, source)
        page_url = self._resolve(self.page_url, source)

        key = self.direct_key(source) if self.direct_key else None
        if key is None:
            key = self.extract(self._call_action(source, page_url, headers), source)

        schedule = source.session.get(
            self.schedule_url(key, **source.params),
            headers=headers,
            timeout=self.timeout,
        )
        schedule.raise_for_status()
        return schedule


class PdfLinkRetriever(_BaseRetriever):
    """Find a document link on an HTML index page, then download it.

    For a provider whose calendar file (typically a PDF) is linked from a
    stable landing page under a URL that rotates -- usually per year, often on
    an opaque host or hashed path. Rather than hardcode a URL that breaks every
    January, this fetches the index page, scans its ``<a href>`` values for
    ``pattern``, picks one, resolves it against the index URL (or the page's
    ``<base href>``), and GETs it. Both
    requests use the shared curl_cffi session.

    Like :class:`TwoStepRetriever` this reads the first response's body (to find
    the link); that is the sanctioned exception to "a retriever only does HTTP".

        retrieve = retrievers.PdfLinkRetriever(
            index_url="https://www.berdorf.lu/service-citoyens/dechets",
            pattern=r"offallkalenner-(\\d{4})\\.pdf",
        )

    The chosen PDF's URL travels back on the returned response (``response.url``),
    so a parser can read the calendar year off it without a second lookup.

    Args:
        index_url: the stable landing page (literal or
            ``callable(**source.params) -> str``).
        pattern: regex searched against each ``href`` (case-insensitive). A
            capturing group's text drives ``select`` (typically a 4-digit year);
            without a group, ``select`` sees the whole matched href.
        select: which match to keep when several hrefs match. ``"newest_current"``
            (default): read the captured group as an int and pick the largest
            that is ``>=`` the current year, so a future calendar wins and a
            stale past-year link is ignored (falls back to the newest overall if
            none are current). ``"max"``: largest captured int overall.
            ``"first"``: first in document order. Or a
            ``callable(list[re.Match]) -> re.Match``.
        headers: optional headers applied to both requests.
        timeout: per-request timeout in seconds.
    """

    def __init__(
        self,
        *,
        index_url: UrlArgs,
        pattern: str,
        select: str | Callable[[list[re.Match]], re.Match] = "newest_current",
        headers: HeadersArgs = None,
        timeout: int = 30,
    ):
        self.index_url = index_url
        self.pattern = re.compile(pattern, re.IGNORECASE)
        self.select = select
        self.headers = headers
        self.timeout = timeout

    @staticmethod
    def _captured_int(match: re.Match) -> int | None:
        try:
            return int(match.group(1))
        except (IndexError, ValueError):
            return None

    def _choose(self, matches: list[re.Match]) -> re.Match:
        if callable(self.select):
            return self.select(matches)
        if self.select == "first":
            return matches[0]
        keyed = [(self._captured_int(m), m) for m in matches]
        valid = [(value, m) for value, m in keyed if value is not None]
        if self.select == "max":
            return max(valid, key=lambda vm: vm[0])[1] if valid else matches[0]
        if self.select == "newest_current":
            current_year = datetime.date.today().year
            current = [(value, m) for value, m in valid if value >= current_year]
            if current:
                return max(current, key=lambda vm: vm[0])[1]
            # No current-or-future link: fall back to the newest we saw.
            return max(valid, key=lambda vm: vm[0])[1] if valid else matches[0]
        raise ValueError(f"unknown PdfLinkRetriever select strategy {self.select!r}")

    def __call__(self, source: BaseSource) -> Response:
        headers = self._resolve(self.headers, source)
        index_url = self._resolve(self.index_url, source)

        index = source.session.get(index_url, headers=headers, timeout=self.timeout)
        index.raise_for_status()

        soup = BeautifulSoup(index.text, "html.parser")
        matches = [
            match
            for tag in soup.find_all("a", href=True)
            if (match := self.pattern.search(str(tag["href"])))
        ]
        if not matches:
            raise ValueError(
                f"no link matching {self.pattern.pattern!r} found on {index_url}; "
                "the page layout may have changed."
            )

        # Relative links resolve against the page's <base href> when it has one.
        base = soup.find("base", href=True)
        page_url = urljoin(index_url, str(base["href"])) if base else index_url
        pdf_url = urljoin(page_url, self._choose(matches).string)
        pdf = source.session.get(pdf_url, headers=headers, timeout=self.timeout)
        pdf.raise_for_status()
        return pdf


def yearly_links(
    pattern: str | Callable[..., str],
    *,
    argument: str | None = None,
    link_name: Callable[[str], str] | None = None,
    lookback: int = 0,
) -> Callable[..., list[str]]:
    """A :class:`Lookup` ``pick`` listing an index page's calendars from this year on.

    The many-documents sibling of :class:`PdfLinkRetriever`, for a provider that
    links next year's calendar months before this year's runs out (an Austrian
    municipality posting its 2027 PDF in October 2026). Picking only the newest
    link would drop the rest of this year, so this returns every link whose
    year is the current year or later (one per year, the first in page order),
    oldest first, and a :class:`FanOutRetriever` fetches each::

        retrieve = retrievers.FanOutRetriever(
            prepare=retrievers.Lookup(INDEX_URL, pick=retrievers.yearly_links(
                r"Abfuhrkalender[^/]*?(20\\d\\d)\\.pdf"
            )),
            targets=lambda source, urls: urls,
            fetch=retrievers.Request(lambda url, urls, **_: url),
        )
        parse = parsers.EachResponse(...)

    When no link is current (the provider has not published this year's yet),
    the newest one is returned on its own, so the source still reports the last
    dates it knows. No matching link at all raises ``ValueError``: the page
    layout changed.

    Args:
        pattern: regex searched (case-insensitively) against each ``<a href>``;
            its first group that matched is the four-digit year (so a provider
            that moved the year within its file names can be matched with two
            alternative groups). Links are resolved against the index page's
            URL (or its ``<base href>``) and de-duplicated. Or ``callable(**source.params) -> str`` for
            a pattern naming the configured calendar.
        argument: for an index listing one calendar per area, the
            ``source.params`` field naming the area as the page's link text
            prints it. Only links whose text matches (ignoring case, accents,
            hyphens and punctuation) are kept; no match raises
            ``SourceArgumentNotFoundWithSuggestions`` listing the link texts.
        link_name: optional ``callable(link_text) -> name`` applied before
            matching ``argument``, for link texts that carry the year
            ("Ameno 2026 (UFF.)" -> "Ameno"), so the configured name keeps
            matching next year's link.
        lookback: how many years before the current one to keep as well, for
            calendars that run into the next year (March to February): in
            January the previous year's document still holds the dates.
    """

    def pick(response: Response, *_keys: Any, **params: Any) -> list[str]:
        from waste_collection_schedule import lookups

        compiled = re.compile(
            pattern(**params) if callable(pattern) else pattern, re.IGNORECASE
        )
        if not compiled.groups:
            raise ValueError(
                f"yearly_links pattern {compiled.pattern!r} has no group for the year"
            )
        page_url = getattr(response, "url", "") or ""
        soup = BeautifulSoup(response.text, "html.parser")
        # Relative links resolve against the page's <base href> when it has one.
        base_tag = soup.find("base", href=True)
        base = urljoin(page_url, str(base_tag["href"])) if base_tag else page_url
        by_text: dict[str, dict[str, int]] = {}
        for tag in soup.find_all("a", href=True):
            href = str(tag["href"])
            match = compiled.search(href)
            year = (
                next((group for group in match.groups() if group), None)
                if match
                else None
            )
            if year is not None:
                text = tag.get_text(" ", strip=True) if argument else ""
                if text and link_name is not None:
                    text = link_name(text)
                by_text.setdefault(text, {}).setdefault(urljoin(base, href), int(year))
        if not by_text:
            raise ValueError(
                f"no link matching {compiled.pattern!r} found on {base}; "
                "the page layout may have changed."
            )
        if argument:
            found = lookups.resolve(
                {text: links for text, links in by_text.items() if text},
                params.get(argument),
                argument=argument,
                normalize=lookups.normalize_loose,
            )
        else:
            found = by_text[""]
        # One document per year: the first link in page order wins, so a
        # corrected re-upload linked next to the original is not read twice.
        per_year: dict[int, str] = {}
        for url, year in found.items():
            per_year.setdefault(year, url)
        this_year = datetime.date.today().year
        current = [
            per_year[year] for year in sorted(per_year) if year >= this_year - lookback
        ]
        return current or [per_year[max(per_year)]]

    return pick


# One step of an AthosWasteManagementRetriever wizard: a dict with keys
#
#   submit_action -- (required) the ``SubmitAction`` form value posted for
#       this step: a literal str, or ``callable(**source.params) -> str``.
#   fields        -- (optional) ``callable(**source.params) -> dict[str, Any]``
#       returning field overrides/additions merged into the running form
#       state before this step's POST. Omit for a step that only advances
#       ``SubmitAction`` (e.g. a plain "forward").
#   remove        -- (optional) iterable of field names dropped from the
#       running state before this step's POST (a step that must not resend
#       fields an earlier step set, e.g. the final step of the bmv_at
#       variant).
#   when          -- (optional) ``callable(response, source) -> bool`` given the
#       previous step's response; False skips the step. For a page the servlet
#       only inserts for some addresses (bmv_at's customer number prompt). A
#       step that runs posts that page's own hidden inputs, and the step after
#       it re-seeds from its response in the same way (unless ``state`` is
#       "none").
#   reset         -- (optional) True to empty the running state before this
#       step's `fields` are applied, so the step posts only its own fields
#       (a deployment whose download step takes a fresh two-field payload
#       rather than the whole accumulated form, e.g. zakb_de).
#
# Not a TypedDict: `submit_action` is required while the rest are not, and
# PEP 655 Required/NotRequired needs a newer typing than this module's
# pyright target -- a plain dict keeps step access unchecked but simple; see
# AthosWasteManagementRetriever's docstring for the worked shape.
type AthosStep = "dict[str, Any]"


def form_inputs(
    page: str | BeautifulSoup,
    *,
    hidden_only: bool = False,
    required: Sequence[str] = (),
) -> dict[str, str]:
    """Read named form inputs for a subsequent request in the same session.

    WebForms postbacks and servlet wizards both carry server-generated state
    in their page's inputs. ``hidden_only`` matches input types without regard
    to case. ``required`` rejects missing fields or values, while an explicitly
    empty value remains valid (for example an initial event argument).
    """
    soup = BeautifulSoup(page, "html.parser") if isinstance(page, str) else page
    fields: dict[str, str] = {}
    for tag in soup.find_all("input"):
        if hidden_only and str(tag.get("type", "")).lower() != "hidden":
            continue
        name = tag.get("name")
        if name:
            value = tag.get("value", "")
            if name in required and not isinstance(tag.get("value"), str):
                raise ValueError(f"Could not find value for form field: {name}")
            fields[str(name)] = str(value)
    for name in required:
        if name not in fields:
            raise ValueError(f"Could not find form field: {name}")
    return fields


def _scrape_hidden_inputs(html: str) -> dict[str, str]:
    """Read Athos wizard state, including uppercase ``HIDDEN`` inputs."""
    return form_inputs(html, hidden_only=True)


def _scrape_input_values(html: str, name: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    return [
        str(tag["value"])
        for tag in soup.find_all("input", {"name": name})
        if tag.get("value")
    ]


class AthosWasteManagementRetriever(_BaseRetriever):
    """Data-driven engine for the Athos "WasteManagementServlet" wizard.

    Shared mechanics behind ~15 German/Austrian providers (awn_de, bielefeld_de,
    bmv_at, ...): an initial GET returns a page seeded with ``<input
    type=hidden>`` form state; the site then advances through a small, fixed
    number of POSTs (changing city/street, selecting containers, ...) before a
    final POST downloads the ICS calendar. Every deployment follows the same
    request/response shape; only the field names, field values and number of
    steps differ (see the bmv_at variant, which uses ``Focus``-driven steps
    instead of ``CITYCHANGED``/``STREETCHANGED``/``forward``). The whole flow
    is therefore expressed as data (``steps``), not per-source control flow.

    Mechanics:

    1. GET ``url`` with ``initial_params``. If it 404s and ``fallback_url`` is
       set, retry there instead (a servlet that moved host/path while old
       deployments still link the previous one). Run ``initial_validate`` on
       the response, if set.
    2. Scrape the response's ``<input type=hidden>`` fields into the running
       form state (the wizard's server-side session key/values). See
       ``state`` for the two deployments that seed it differently.
    3. For each entry in ``steps`` (in order): merge ``fields(**source.params)``
       into the running state, drop any ``remove`` keys, set the submit-action
       field (``SubmitAction`` by default) to ``submit_action`` (resolved
       against ``source.params`` if callable), then POST the accumulated state
       back to the servlet URL. Run that step's ``validate``, if set, on the
       response before moving to the next step.
    4. Return the *last* step's response (the ICS download) unparsed. When
       ``iterate_field`` is set and matching inputs are present, run all steps
       once per input value and return the final responses as a list. Pair a
       single response with ``parsers.IcsParser()`` /
       ``parsers.IcsEventsParser()``, or a response list with
       ``parsers.EachResponse(...)``.

    A step whose ``fields`` only sets *part* of the address (e.g. the Ort
    alone) lets a later step's ``validate`` inspect that response's own
    ``<select>`` options before the next step submits the rest: some
    deployments silently accept an address field that does not exactly match
    their internal spelling, downstream failing deep inside ICS parsing
    instead of with a clear argument error (zakb_de, #7365).

    The form state accumulates across steps (a later step inherits every
    earlier step's fields unless a step's ``remove`` drops them, or its
    ``reset`` empties it) because the servlet is itself stateless between
    POSTs — the growing form *is* the session.

    Example (the awn_de shape: one field-setting step, one container-selection
    step, one download step)::

        retrieve = AthosWasteManagementRetriever(
            url="https://athos.awn-online.de/WasteManagementNeckarOdenwald/WasteManagementServlet",
            initial_params={"SubmitAction": "wasteDisposalServices", "InFrameMode": "TRUE"},
            steps=[
                {
                    "submit_action": "CITYCHANGED",
                    "fields": lambda city, street, house_number, address_suffix="", **_: {
                        "Ort": city,
                        "Strasse": street,
                        "Hausnummer": str(house_number),
                        "Hausnummerzusatz": address_suffix,
                    },
                },
                {
                    "submit_action": "forward",
                    "fields": lambda **_: {
                        f"ContainerGewaehlt_{i}": "on" for i in range(1, 8)
                    },
                },
                {
                    "submit_action": "filedownload_ICAL",
                    "fields": lambda **_: {
                        "ApplicationName": "com.athos.kd.neckarodenwald.abfuhrtermine.AbfuhrTerminModel",
                    },
                },
            ],
        )

    Args:
        url: the servlet URL (``callable(**source.params) -> str``, or a literal).
        steps: ordered list of :class:`AthosStep` dicts (see above). Must not
            be empty.
        initial_params: query params for the initial GET (default:
            ``{"SubmitAction": "wasteDisposalServices"}``).
        fallback_url: optional second URL (callable or literal), retried if
            the initial GET 404s.
        headers: optional headers applied to every request (GET and POST).
        encoding: response encoding forced on every response before reading
            ``.text`` (default ``"utf-8"``; several deployments mis-declare
            their charset, corrupting umlauts otherwise). Pass ``None`` to
            leave the transport's auto-detected encoding alone.
        submit_action_field: form field carrying the step's action (default
            ``"SubmitAction"``). A deployment fronted by a CMS rather than the
            servlet itself renames it (zakb_de posts ``submitAction``).
        state: how the running form state is seeded between steps.

            * ``"accumulate"`` (default) — scrape the hidden inputs of the
              initial GET once, then carry that state forward through every
              step, which is what most deployments here need.
            * ``"rescrape"`` — re-seed from *each step's own response* before
              the next POST, so the page's current ``ApplicationName`` /
              ``PageName`` / ``IsLastPage`` are echoed back rather than the
              values the wizard started with. This is what the servlet's own
              JavaScript does; deployments on ``"accumulate"`` compensate by
              naming those fields per step instead (see the awn_de example
              above).
            * ``"none"`` — never scrape; the state is only what the steps'
              ``fields`` put there. For a deployment whose page carries
              unrelated hidden inputs that must *not* be posted back (zakb_de
              sits inside a TYPO3 page whose hidden inputs are login-form
              tokens).

        verify: TLS verification for every request (default ``True``). A
            path to a CA bundle uses that bundle instead; :data:`tls.AIA`
            completes the chain of a host whose server omits its issuing
            intermediate from the leaf's AIA URL (awg_de), see
            :mod:`waste_collection_schedule.tls`. ``False`` disables
            verification and is not for new deployments.
        initial_validate: optional ``callable(response, source)``, run on the
            response to the initial GET before any step. Raise a
            ``SourceArgument*`` exception to reject a value the site's own
            page already lists as invalid (e.g. an Ort ``<select>``) instead
            of letting a bad value silently fail several requests later.
        iterate_field:
            Optional input field whose multiple values from the initial page
            are iterated. When set, the retriever returns a list of responses
            and should be paired with parsers.EachResponse(...).
    """

    def __init__(
        self,
        *,
        url: UrlArgs,
        steps: list[AthosStep],
        initial_params: ParamsType = None,
        fallback_url: UrlArgs | None = None,
        headers: HeadersArgs = None,
        encoding: str | None = "utf-8",
        submit_action_field: str = "SubmitAction",
        state: str = "accumulate",
        verify: tls.Verify = True,
        initial_validate: Callable[[Response, BaseSource], None] | None = None,
        iterate_field: str | None = None,
    ):
        if not steps:
            raise ValueError("AthosWasteManagementRetriever requires at least one step")
        if state not in ("accumulate", "rescrape", "none"):
            raise ValueError(
                f"unknown Athos state mode {state!r}: "
                "expected 'accumulate', 'rescrape' or 'none'"
            )
        self.url = url
        self.steps = steps
        self.initial_params = (
            initial_params
            if initial_params is not None
            else {"SubmitAction": "wasteDisposalServices"}
        )
        self.fallback_url = fallback_url
        self.headers = headers
        self.encoding = encoding
        self.submit_action_field = submit_action_field
        self.state = state
        self.verify = verify
        self.initial_validate = initial_validate
        self.iterate_field = iterate_field

    def _apply_encoding(self, response: Response) -> Response:
        if self.encoding is not None:
            response.encoding = self.encoding
        return response

    def _run_steps(
        self,
        source: BaseSource,
        url: str,
        headers: HeadersType,
        initial: Response,
        *,
        field_override: tuple[str, str] | None = None,
    ) -> Response:
        state: dict[str, Any] = (
            {} if self.state == "none" else _scrape_hidden_inputs(initial.text)
        )

        response = initial
        after_conditional = False

        for index, step in enumerate(self.steps):
            when = step.get("when")
            if when is not None and not when(response, source):
                continue

            rescrape = self.state == "rescrape" and index
            # Entering or leaving a conditional page: the carried state belongs
            # to the page before it, so take the current page's instead.
            detour = self.state != "none" and (when is not None or after_conditional)
            if rescrape or detour:
                state = _scrape_hidden_inputs(response.text)
            after_conditional = when is not None

            if step.get("reset"):
                state = {}

            if field_override is not None:
                state[field_override[0]] = field_override[1]

            state.update(step["fields"](**source.params) if "fields" in step else {})

            for key in step.get("remove", ()):
                state.pop(key, None)

            state[self.submit_action_field] = self._resolve(
                step["submit_action"],
                source,
            )

            response = tls.send(
                source.session.post,
                url,
                self.verify,
                data=dict(state),
                headers=headers,
            )

            response.raise_for_status()
            self._apply_encoding(response)

            if "validate" in step:
                step["validate"](response, source)

        return response

    def __call__(self, source: BaseSource) -> Response | list[Response]:
        headers = self._resolve(self.headers, source)
        url = self._resolve(self.url, source)

        initial = tls.send(
            source.session.get,
            url,
            self.verify,
            params=self.initial_params,
            headers=headers,
        )

        if initial.status_code == 404 and self.fallback_url is not None:
            url = self._resolve(self.fallback_url, source)
            initial = tls.send(
                source.session.get,
                url,
                self.verify,
                params=self.initial_params,
                headers=headers,
            )

        initial.raise_for_status()
        self._apply_encoding(initial)

        if self.initial_validate is not None:
            self.initial_validate(initial, source)

        if self.iterate_field is not None:
            values = _scrape_input_values(
                initial.text,
                self.iterate_field,
            )

            if values:
                responses = []

                for value in values:
                    responses.append(
                        self._run_steps(
                            source,
                            url,
                            headers,
                            initial,
                            field_override=(self.iterate_field, value),
                        )
                    )

                return responses

        return self._run_steps(
            source,
            url,
            headers,
            initial,
        )


class AthosNoticeFilter:
    """Drop the notice events an Athos calendar carries beside its collections.

    The servlet's ICS export can contain an announcement VEVENT rather than a
    collection: bielefeld_de's calendar carries one summarised "Die neue
    ICal...", which the transformer would otherwise publish as a waste type of
    its own. This is the preprocess half of the Athos platform, so declare it
    alongside :class:`AthosWasteManagementRetriever` on a deployment whose
    export carries one::

        retrieve = AthosWasteManagementRetriever(...)
        parse = parsers.IcsParser()
        preprocess = retrievers.AthosNoticeFilter()
        transform = ICSTransformer(type_value_map={...})

    Opt-in, and deliberately narrow: only one of the ~15 deployments here is
    known to emit a notice, so a source that does not declare this keeps the
    default preprocessor and is unaffected. ``marker`` is the substring that
    identifies the notice, defaulting to that deployment's wording, so a
    deployment wording its own notice differently passes its own marker rather
    than needing new code.

    Records are matched at index 1, which is the title in both record shapes an
    ICS parser yields: the ``(date, summary)`` tuple of ``parsers.IcsParser``
    and the ``IcsEvent(date, title, ...)`` of ``parsers.IcsEventsParser``.

    Satisfies the ``preprocessors.Preprocessor`` protocol structurally; it is
    not imported here, so this module keeps depending on nothing downstream of
    retrieve.
    """

    def __init__(self, marker: str = "Die neue ICal"):
        self.marker = marker

    def __call__(
        self, records: Iterable[Any], source: BaseSource | None = None
    ) -> Iterator[Any]:
        return (r for r in records if self.marker not in r[1])


def _is_transient_year_error(err: Exception) -> bool:
    """Return True when a year fetch failed due to a transient transport/server error.

    Network timeouts, connection errors, rate limits, Cloudflare challenges and
    5xx/408/429 HTTP responses indicate a temporary upstream problem rather than
    an expired year with no remaining collections, so :class:`YearlyRetriever`
    must not silently drop the current year's data by falling back to next year.
    """
    if isinstance(err, (RateLimitedError, CloudflareChallengeError)):
        return True
    if isinstance(err, (_plain_requests.HTTPError, _CurlHTTPError)):
        status = getattr(getattr(err, "response", None), "status_code", None)
        return status is None or status >= 500 or status in (408, 429)
    return isinstance(
        err,
        (
            _plain_requests.RequestException,
            _CurlRequestsError,
            TimeoutError,
            ConnectionError,
        ),
    )


class YearlyRetriever(_BaseRetriever):
    """Fetch one calendar per year, rolling into next year late in the year.

    For a provider that publishes a separate, year-scoped calendar: a
    ``/abfuhrtermine/2026/...`` page, or an ICS generator that takes a year as a
    form field. The current year is always fetched; from ``rollover_month`` the
    following year is fetched too, so a schedule polled on 28 December does not
    run dry on 1 January. Either fetch may fail during the rollover window —
    next year's calendar may not be published yet, or a provider that only lists
    upcoming collections may stop serving the current year once its last
    collection has passed — so a non-transient error on the current year is only
    raised if both years fail, and falling back to next year logs a warning.
    Transient transport or server errors (timeouts, connection errors, HTTP 5xx
    or 408/429) on the current year are always raised immediately so a temporary
    outage cannot overwrite remaining dates from the current year.

    Returns a *list* of responses, so pair it with
    :class:`~waste_collection_schedule.parsers.EachResponse` around whatever
    parser reads one year::

        retrieve = retrievers.YearlyRetriever(
            prepare=retrievers.Chain(
                retrievers.Lookup(STREETS_URL, params=..., pick=_street_id),
                retrievers.Lookup(NUMBERS_URL, params=..., pick=_number_id),
            ),
            fetch=retrievers.Request(
                CALENDAR_URL,
                method="POST",
                data=lambda year, ids, **_: {"jahr": year, "id": ids[-1]},
            ),
            refresh_on_failure=True,
        )
        parse = parsers.EachResponse(parsers.IcsParser())

    ``prepare`` and ``fetch`` are retrieval, wherever they are written. Declare
    them as above rather than as functions in the source module, which puts the
    provider's HTTP conversation where the next provider on the same platform
    cannot reuse it and is what ``test_pipeline_sources_do_not_hand_roll_retrieval``
    gates (#7139). A platform's whole conversation is a component in its
    ``service/`` module: ``service/Abfallkalender.py``'s
    ``AbfallkalenderRetriever`` is this retriever, configured once for the
    vendor module every deployment runs.

    Args:
        fetch: ``callable(source, year, context) -> Response``; issues the
            request for one year through ``source.session``. ``context`` is
            whatever ``prepare`` returned, or ``None`` when there is no
            ``prepare``. Raise to signal that year is unavailable.
        prepare: optional ``callable(source) -> context``, run once before the
            year fetches. This is where an address is resolved to the ids the
            calendar request needs, so that lookup happens once rather than
            once per year.
        rollover_month: calendar month (1-12) from and including which the
            following year is also attempted (default 12, December). Set it
            earlier for a provider that publishes early; pass ``None`` to fetch
            only the current year.
        refresh_on_failure: when True (and ``prepare`` is set), a failure of the
            year fetches re-runs ``prepare`` once and retries them. For a
            provider whose dropdown ids drift between polls, so a stale id is
            corrected rather than surfaced to the user as an error. Off by
            default: a retry doubles the request count on a genuinely broken
            endpoint.
    """

    def __init__(
        self,
        *,
        fetch: Callable[..., Response],
        prepare: Callable[[BaseSource], Any] | None = None,
        rollover_month: int | None = 12,
        refresh_on_failure: bool = False,
    ):
        self.fetch = fetch
        self.prepare = prepare
        self.rollover_month = rollover_month
        self.refresh_on_failure = refresh_on_failure

    def _all_years(self, source: BaseSource, context: Any) -> list[Response]:
        now = datetime.datetime.now()
        if self.rollover_month is None or now.month < self.rollover_month:
            return [self.fetch(source, now.year, context)]

        responses: list[Response] = []
        first_error: Exception | None = None
        try:
            responses.append(self.fetch(source, now.year, context))
        except Exception as err:
            if _is_transient_year_error(err):
                raise
            first_error = err

        try:
            responses.append(self.fetch(source, now.year + 1, context))
        except Exception:
            if first_error is not None:
                raise first_error from None

        if first_error is not None:
            _LOGGER.warning(
                "%s: current year (%d) fetch failed (%s); falling back to %d",
                getattr(source, "TITLE", type(source).__name__),
                now.year,
                first_error,
                now.year + 1,
            )

        return responses

    def __call__(self, source: BaseSource) -> Any:
        context = self.prepare(source) if self.prepare is not None else None
        try:
            return self._all_years(source, context)
        except Exception:
            if not (self.refresh_on_failure and self.prepare is not None):
                raise
            context = self.prepare(source)
            return self._all_years(source, context)


class JsonIndexLookup:
    """Resolve a user-supplied name to an id from an index the provider publishes.

    Many providers answer "which towns (streets, districts) are there?" with a
    JSON list of ``{"name": ..., "id": ...}`` rows, and the calendar request
    wants the id. This fetches that list, matches the configured name against it
    (case- and whitespace-insensitive, via :func:`lookups.resolve`) and raises
    the argument error listing every name the index holds when nothing matches.

    It is a lookup step, usable wherever one is taken: as
    :class:`YearlyRetriever`'s ``prepare`` or as a :class:`LookupChainRetriever`
    step::

        retrieve = retrievers.YearlyRetriever(
            prepare=retrievers.JsonIndexLookup(INDEX_URL, argument="town", items=("towns",)),
            fetch=retrievers.YearUrl("https://example.org/{year}/{key}.json"),
        )

    Args:
        url: the index URL.
        argument: the ``source.params`` field holding the name, blamed on a miss.
        items: path of keys leading to the list of rows (empty for a bare list).
        name: the row field holding the name to match.
        key: the row field holding the id to return.
        timeout: request timeout in seconds.
    """

    def __init__(
        self,
        url: str,
        *,
        argument: str,
        items: Sequence[str | int] = (),
        name: str = "name",
        key: str = "id",
        timeout: int = 30,
    ):
        self.url = url
        self.argument = argument
        self.items = tuple(items)
        self.name = name
        self.key = key
        self.timeout = timeout

    def __call__(self, source: BaseSource, keys: tuple = ()) -> Any:
        from waste_collection_schedule import lookups

        response = source.session.get(self.url, timeout=self.timeout)
        response.raise_for_status()
        rows: Any = response.json()
        for item in self.items:
            rows = rows[item]
        mapping = {str(row[self.name]): row[self.key] for row in rows}
        return lookups.resolve(
            mapping, source.params.get(self.argument), argument=self.argument
        )


class YearUrl:
    """:class:`YearlyRetriever` ``fetch`` that GETs one URL per year.

    The template is formatted with ``year``, ``key`` (whatever ``prepare``
    returned, e.g. a :class:`JsonIndexLookup` id) and the source's params::

        fetch=retrievers.YearUrl("https://example.org/{year}/calendar-{key}.json")

    An error status raises, which is how a year the provider has not published
    yet (a 404) is skipped by the rollover fetch.

    Args:
        template: the URL template.
        timeout: request timeout in seconds.
    """

    def __init__(self, template: str, *, timeout: int = 30):
        self.template = template
        self.timeout = timeout

    def __call__(self, source: BaseSource, year: int, context: Any) -> Response:
        url = self.template.format(year=year, key=context, **source.params)
        response = source.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        return response


class CloudflareChallengeError(_CurlHTTPError):
    """The provider answered with a Cloudflare challenge page, not its data.

    A challenge (``cf-mitigated: challenge``, usually HTTP 403) means the site
    blocks automated clients, so no request this integration can make will get
    through until the provider changes its settings. Raised in place of the
    bare ``HTTP Error 403`` so the log says what happened. It is still an
    ``HTTPError``, so code that handles an error status keeps working.
    """


def _raise_on_cloudflare_challenge(response: Response, url: str) -> None:
    headers = getattr(response, "headers", None) or {}
    if headers.get("cf-mitigated") == "challenge":
        raise CloudflareChallengeError(
            f"{url} answered with a Cloudflare challenge (HTTP "
            f"{response.status_code}): the provider's website blocks automated "
            "requests, so collection dates cannot be fetched. This is a change "
            "on the provider's side.",
            response=response,
        )


def _with(value: Any, args: tuple, params: Mapping[str, Any]) -> Any:
    """A declared request field: a literal, or ``callable(*args, **params)``."""
    return value(*args, **params) if callable(value) else value


class Request(_BaseRetriever):
    """One HTTP request, declared rather than written.

    The lookup and fan-out components hand a request to a callback: a
    :class:`YearlyRetriever` ``fetch``, a :class:`FanOutRetriever` ``fetch``, a
    :class:`LookupChainRetriever` step. Written as a function in the source
    module, that callback is a retriever the next provider cannot reach, and
    ``test_pipeline_sources_do_not_hand_roll_retrieval`` gates it (#7139). This
    is the same request as configuration: what to send, with the source keeping
    only the provider knowledge of which values go where.

    Every field is a literal or a ``callable(*args, **source.params)``, where
    ``args`` are whatever the calling component passes after the source: the
    year and the prepared context for a :class:`YearlyRetriever` ``fetch``, the
    target and context for a :class:`FanOutRetriever` ``fetch``. Name those
    positional arguments apart from the source's own parameters: a callable
    taking ``street_number`` positionally fails with "multiple values" when
    ``street_number`` is also a configured param::

        retrieve = retrievers.YearlyRetriever(
            prepare=retrievers.Lookup(STREETS_URL, pick=_street_id, ...),
            fetch=retrievers.Request(
                CALENDAR_URL,
                method="POST",
                data=lambda year, street_id, **_: {"jahr": year, "strasse": street_id},
            ),
        )

    Some requests can only be addressed once another has answered: a per-year
    download token, a link scraped off the page that lists it. ``before`` runs
    those :class:`Lookup` steps first, each one's result appended to ``args``
    for the steps after it and for this request's own fields.

    Args:
        url: the request URL.
        method: ``"GET"`` (default) or ``"POST"``.
        params: query string.
        data: form body (``method="POST"`` only).
        json: JSON body (``method="POST"`` only).
        headers: request headers.
        cookies: cookies sent with this request, on top of the session's.
        allow_redirects: follow redirects (default). Off for a provider that
            hands its answer back in the redirect itself.
        before: :class:`Lookup` steps run first, see above.
        when: optional ``callable(*args, **source.params) -> bool``, checked
            once ``before`` has run. When it is False no request is made and
            the call returns ``None``, which a :class:`FanOutRetriever` drops:
            a target that has nothing for this household (a published year
            the address is not listed in) rather than a failed fetch.
        optional: ``True``, or a ``callable(*args, **source.params) -> bool``
            for a fan-out where only some targets are. When such a request
            fails, by an error status or without an answer, that is logged and
            the call returns ``None`` as for ``when``: for a document that only
            adds to what the others give.
        retry_if: optional ``callable(response) -> bool``. A response it
            flags is requested once more, in the same session: for a page that
            answers the first hit with an interstitial or consent overlay and
            the real content on the second.
        retries: how many times a flagged response is requested again
            (default 1). The last response is returned whether or not it is
            still flagged, so the ``pick`` or parser reports what came back.
        retry_delay: seconds to wait before each repeat (default 0), for an
            interstitial that only lets the client through after a pause
            ("One moment, please...", reloading itself after 5 s).
        encoding: forced on the response before its ``.text`` is read.
        raise_for_status: raise on an error status (default). Off for a
            provider whose error status is itself the answer a ``pick`` reads.
            A Cloudflare challenge page raises :class:`CloudflareChallengeError`
            instead, naming the block rather than a bare 403.
        timeout: request timeout in seconds.
        verify: TLS verification. ``True`` (default) verifies against the
            session's trust store; a path uses that CA bundle
            (:func:`tls.ca_bundle`); :data:`tls.AIA` verifies normally and,
            for a host that omits its intermediate certificate, completes the
            chain from the leaf's AIA ``caIssuers`` URL and retries once (see
            :mod:`waste_collection_schedule.tls`). Never ``False`` in a new
            source.
        honor_retry_after: honor HTTP 429 (and HTTP 503 with ``Retry-After``)
            rate-limit responses (default ``True``). Short delays (at most
            ``max_retry_after`` seconds) sleep and retry once; longer delays
            record a per-host cooldown and raise :class:`RateLimitedError`.
        max_retry_after: maximum ``Retry-After`` delay in seconds to wait and
            retry (default :data:`DEFAULT_MAX_RETRY_AFTER`).
    """

    def __init__(
        self,
        url: Callable[..., str] | str,
        *,
        method: str = "GET",
        params: Callable[..., ParamsType] | ParamsType = None,
        data: Callable[..., Any] | Any = None,
        json: Callable[..., JsonType] | JsonType = None,
        headers: Callable[..., HeadersType] | HeadersType = None,
        cookies: Callable[..., Mapping[str, str] | None]
        | Mapping[str, str]
        | None = None,
        allow_redirects: bool = True,
        before: Sequence[Callable[[BaseSource, tuple], Any]] = (),
        when: Callable[..., bool] | None = None,
        optional: Callable[..., bool] | bool = False,
        retry_if: Callable[[Response], bool] | None = None,
        retries: int = 1,
        retry_delay: float = 0,
        encoding: str | None = None,
        raise_for_status: bool = True,
        timeout: int = 30,
        verify: tls.Verify = True,
        honor_retry_after: bool = True,
        max_retry_after: float = DEFAULT_MAX_RETRY_AFTER,
    ):
        if method.upper() not in ("GET", "POST"):
            raise ValueError(f"unknown Request method {method!r}: expected GET or POST")
        if retries < 0:
            raise ValueError("Request retries must not be negative")
        if max_retry_after < 0:
            raise ValueError("Request max_retry_after must not be negative")
        if (data is not None or json is not None) and method.upper() != "POST":
            raise ValueError("Request data/json requires method='POST'")
        self.url = url
        self.method = method.upper()
        self.params = params
        self.data = data
        self.json = json
        self.headers = headers
        self.cookies = cookies
        self.allow_redirects = allow_redirects
        self.before = tuple(before)
        self.when = when
        self.optional = optional
        self.retry_if = retry_if
        self.retries = retries
        self.retry_delay = retry_delay
        self.encoding = encoding
        self.raise_for_status = raise_for_status
        self.timeout = timeout
        self.verify = verify
        self.honor_retry_after = honor_retry_after
        self.max_retry_after = max_retry_after

    def __call__(self, source: BaseSource, *args: Any) -> Any:
        """The response, or ``None``: ruled out by ``when``, or optional and failed."""
        for step in self.before:
            args = (*args, step(source, args))
        if self.when is not None and not self.when(*args, **source.params):
            return None
        if not _with(self.optional, args, source.params):
            return self._answer(source, args)
        try:
            return self._answer(source, args)
        except (_plain_requests.RequestException, _CurlRequestsError) as error:
            _LOGGER.warning(
                "Left out %s: %s", _with(self.url, args, source.params), error
            )
            return None

    def _answer(self, source: BaseSource, args: tuple) -> Response:
        response = self._send(source, args)
        if self.retry_if is not None:
            for _ in range(self.retries):
                if not self.retry_if(response):
                    break
                if self.retry_delay:
                    time.sleep(self.retry_delay)
                response = self._send(source, args)
        if self.encoding is not None:
            response.encoding = self.encoding
        return response

    def _send(self, source: BaseSource, args: tuple) -> Response:
        params = source.params
        kwargs: dict[str, Any] = {
            "params": _with(self.params, args, params),
            "headers": _with(self.headers, args, params),
            "cookies": _with(self.cookies, args, params),
            "allow_redirects": self.allow_redirects,
            "timeout": self.timeout,
        }
        url = _with(self.url, args, params)
        if self.method == "POST":
            data = _with(self.data, args, params)
            json_body = _with(self.json, args, params)

            def _do_send() -> Response:
                return tls.send(
                    source.session.post,
                    url,
                    self.verify,
                    data=data,
                    json=json_body,
                    **kwargs,
                )
        else:

            def _do_send() -> Response:
                return tls.send(source.session.get, url, self.verify, **kwargs)

        response = _send_with_retry_after(
            _do_send,
            url,
            honor_retry_after=self.honor_retry_after,
            max_retry_after=self.max_retry_after,
        )
        if self.raise_for_status:
            _raise_on_cloudflare_challenge(response, url)
            response.raise_for_status()
        return response


def detached_source(params: Mapping[str, Any] | None = None) -> BaseSource:
    """A stand-in source, for issuing declared requests before any Source exists.

    ``get_choices`` / ``get_parent_choices`` fill the config flow's dropdowns
    at config-flow time, when there is no Source and so no ``source.session``.
    Handing the same :class:`Request` objects the fetch uses this stand-in
    (a fresh browser-impersonating session, and ``params`` as the source's
    params) keeps the dropdowns and the fetch reading the provider through one
    declaration::

        @classmethod
        def get_choices(cls, parent_value: str) -> list[str]:
            response = _STREETS(retrievers.detached_source(), parent_value)
            return _street_names(response)
    """
    from types import SimpleNamespace

    from curl_cffi import requests as cffi_requests

    return cast(
        "BaseSource",
        SimpleNamespace(
            session=cffi_requests.Session(impersonate="chrome"),
            params=dict(params or {}),
        ),
    )


class Lookup:
    """A lookup step: one declared :class:`Request`, then a pure ``pick``.

    The step every address-resolving component takes (a
    :class:`LookupChainRetriever` step, a :class:`YearlyRetriever` or
    :class:`FanOutRetriever` ``prepare``, a :class:`Request` ``before``), with
    the request declared and only the reading left to the source. ``pick`` sees
    the response and never issues a request of its own, so what stays in the
    source module is provider knowledge (which field holds the id, how names
    compare) rather than a retriever (#7139)::

        retrieve = retrievers.LookupChainRetriever(
            steps=(
                retrievers.Lookup(f"{API}/city/all", pick=_city_id),
                retrievers.Lookup(
                    lambda city_id, **_: f"{API}/street/filter/{city_id}",
                    pick=_street_id,
                ),
            ),
            url=lambda city_id, street_id, **_: f"{API}/pickup/{street_id}/ics",
        )

    :class:`JsonIndexLookup` is the fully configured special case of this, for
    a provider whose index is a plain JSON list of names and ids.

    Args:
        url: the lookup URL, as for :class:`Request`. Every request field is
            called as ``callable(*keys, **source.params)``, ``keys`` being the
            ids resolved by the steps before this one. Or a whole
            :class:`Request`, for one the source also issues elsewhere (a
            ``get_choices`` walking the same cascade at config-flow time).
        pick: ``callable(response, *keys, **source.params) -> key``. Raises
            ``SourceArgumentNotFound*`` / ``SourceArgAmbiguous*`` for a value
            that did not resolve.
        given: optional ``callable(*keys, **source.params) -> key | None``. A
            key it returns is used as-is and no request is made: the user
            supplied the id directly, or already knows the answer.
        when: optional ``callable(*keys, **source.params) -> bool``. When it
            is False the step makes no request and resolves to ``None``: an
            optional level the user left out.
        **request: the remaining :class:`Request` arguments (``method``,
            ``params``, ``data``, ``json``, ``headers``, ``cookies``,
            ``allow_redirects``, ``retry_if``, ``retries``, ``retry_delay``,
            ``encoding``, ``raise_for_status``, ``timeout``, ``verify``,
            ``honor_retry_after``, ``max_retry_after``).
    """

    def __init__(
        self,
        url: Callable[..., str] | str | Request,
        *,
        pick: Callable[..., Any],
        given: Callable[..., Any] | None = None,
        when: Callable[..., bool] | None = None,
        **request: Any,
    ):
        if isinstance(url, Request):
            if request:
                raise ValueError("Lookup takes a Request or its arguments, not both")
            self.request = url
        else:
            self.request = Request(url, **request)
        self.pick = pick
        self.given = given
        self.when = when

    def __call__(self, source: BaseSource, keys: Sequence[Any] = ()) -> Any:
        keys = tuple(keys)
        if self.given is not None:
            value = self.given(*keys, **source.params)
            if value is not None:
                return value
        if self.when is not None and not self.when(*keys, **source.params):
            return None
        return self.pick(self.request(source, *keys), *keys, **source.params)


class Chain:
    """Several lookup steps run as one, resolving to the tuple of their keys.

    :class:`LookupChainRetriever` runs its steps itself, but the
    :class:`YearlyRetriever` and :class:`FanOutRetriever` ``prepare`` is a
    single callable. This runs an address resolution that takes more than one
    lookup there, each step seeing the keys resolved before it::

        prepare=retrievers.Chain(
            retrievers.Lookup(STREETS_URL, pick=_street_id),
            retrievers.Lookup(NUMBERS_URL, params=..., pick=_number_id),
        )

    The prepared context is then the ``(street_id, number_id)`` tuple.
    """

    def __init__(self, *steps: Callable[[BaseSource, tuple], Any]):
        if not steps:
            raise ValueError("Chain requires at least one step")
        self.steps = steps

    def __call__(self, source: BaseSource, keys: Sequence[Any] = ()) -> tuple:
        resolved = tuple(keys)
        for step in self.steps:
            resolved = (*resolved, step(source, resolved))
        return resolved


class Suggestions:
    """The "did you mean" list for a bad argument, fetched from the provider.

    The ``suggestions`` hook of ``parsers.ArgumentGuard``,
    ``preprocessors.RequireRecords`` and ``service.ICS.IcsFeedsParser``: called
    only on the error path, it asks the provider which values it does know.
    ``pick`` reads them off the response::

        suggestions=retrievers.Suggestions(
            INDEX_URL, pick=lambda response, **_: response.json()["names"]
        )

    Args:
        url: as for :class:`Request`, with fields called as
            ``callable(**source.params)``.
        pick: ``callable(response, **source.params) -> Iterable[str]``.
        fallback: what to answer when the request or ``pick`` fails. ``None``
            (default) lets the error through, which the argument guards turn
            into a plain not-found; pass ``[]`` for a hook whose caller does
            not catch.
        **request: the remaining :class:`Request` arguments.
    """

    def __init__(
        self,
        url: Callable[..., str] | str,
        *,
        pick: Callable[..., Iterable[str]],
        fallback: Sequence[str] | None = None,
        **request: Any,
    ):
        self.request = Request(url, **request)
        self.pick = pick
        self.fallback = fallback

    def __call__(self, source: BaseSource | None) -> list[str]:
        if source is None:
            return list(self.fallback or [])
        try:
            return list(self.pick(self.request(source), **source.params))
        except Exception:
            if self.fallback is None:
                raise
            return list(self.fallback)


def submit_page_form(
    source: BaseSource,
    url: str,
    *,
    marker: str,
    base_url: str = "",
    encoding: str | None = None,
    headers: HeadersType = None,
) -> Response:
    """GET a page, scrape the form carrying ``marker``, and POST it straight back.

    For a download that sits behind a same-page form rather than a link: the
    page renders a small self-submitting form and the file only comes back from
    POSTing it. Rather than hardcode a body that goes stale, this replays what
    the page itself would send: every ``<input>`` in that form, by name and
    current value, posted to the form's own ``action``.

    A page usually carries several forms (search, newsletter, the download), so
    ``marker`` names an ``<input>`` unique to the one wanted and the form is
    found as that input's parent.

    Args:
        source: the source, for its shared curl_cffi session.
        url: the page carrying the form.
        marker: the ``name`` of an ``<input>`` identifying which form to submit.
        base_url: prefix for a root-relative ``action``, i.e. the scheme and
            host to put back in front of an ``/foo`` action.
        encoding: forced on the POST response before its ``.text`` is read.
            Several providers mis-declare their charset and corrupt umlauts
            otherwise. ``None`` leaves the transport's detection alone.
        headers: optional headers applied to both requests.

    Raises:
        ValueError: the page did not load, or carries no such form.
    """
    response = source.session.get(url, headers=headers)
    if response.status_code != 200:
        raise ValueError(
            f"Error loading page {url}, status code {response.status_code}."
        )

    soup = BeautifulSoup(response.text, "html.parser")
    input_element = soup.find("input", {"name": marker})
    if not input_element:
        raise ValueError(f"Didn't find the input named {marker}.")
    form = input_element.find_parent("form")
    if not isinstance(form, Tag):
        raise ValueError(f"Didn't find the form around the input named {marker}.")

    form_data = {
        input_tag.get("name"): input_tag.get("value", "")
        for input_tag in form.find_all("input")
    }
    action = form.get("action")
    if not isinstance(action, str):
        raise ValueError("Didn't find the form action URL.")

    result = source.session.post(base_url + action, data=form_data, headers=headers)
    result.raise_for_status()
    if encoding is not None:
        result.encoding = encoding
    return result


class PollingIcsRetriever(_BaseRetriever):
    """GET a property page, poll an async calendar job, then fetch the ``.ics``.

    Common UK council shape: the property page kicks off server-side
    calendar generation; the client polls the ``.ics`` endpoint (the site's
    own JS does this via an htmx ``hx-trigger="every 2s"`` element) until the
    job finishes, exactly mirroring the polling the website itself performs.

    Mechanics:

    1. GET ``url`` once, to establish whatever session/cookie state the
       property page sets up server-side (some deployments key the async job
       off it).
    2. GET ``url`` + ``calendar_suffix`` repeatedly (up to ``max_attempts``
       times, sleeping ``delay`` seconds between attempts) until ``is_ready``
       returns ``True`` for a response, or attempts are exhausted.
    3. Return the last response received (ready or not; a parser's
       ``min_events`` catches a genuinely exhausted poll).

    Args:
        url: the property page URL (``callable(**source.params) -> str``, or
            a literal); also the base the calendar URL is built from.
        calendar_suffix: appended to ``url`` to build the polling endpoint
            (default ``"/calendar.ics"``).
        max_attempts: maximum polls before giving up (default 15).
        delay: seconds slept between attempts (default 2, matching the
            ``hx-trigger="every 2s"`` cadence observed on these sites).
        is_ready: ``callable(response) -> bool`` deciding whether a poll
            response is the finished calendar. Default: a ``VEVENT`` block is
            present (a real, populated ICS body rather than a pending stub).
            This is a shallow text check, not an ICS parse — parsing is still
            the parser's job.
        headers: optional headers applied to every request.
    """

    def __init__(
        self,
        *,
        url: UrlArgs,
        calendar_suffix: str = "/calendar.ics",
        max_attempts: int = 15,
        delay: float = 2,
        is_ready: Callable[[Response], bool] | None = None,
        headers: HeadersArgs = None,
    ):
        self.url = url
        self.calendar_suffix = calendar_suffix
        self.max_attempts = max_attempts
        self.delay = delay
        self.is_ready = is_ready or (lambda response: "BEGIN:VEVENT" in response.text)
        self.headers = headers

    def __call__(self, source: BaseSource) -> Response:
        headers = self._resolve(self.headers, source)
        base_url = self._resolve(self.url, source)
        calendar_url = f"{base_url}{self.calendar_suffix}"

        # Establishes any session state the property page's async job keys off.
        source.session.get(base_url, headers=headers)

        # Attempt 1 of max_attempts (no leading sleep).
        response = source.session.get(calendar_url, headers=headers)
        for _ in range(self.max_attempts - 1):
            if self.is_ready(response):
                return response
            time.sleep(self.delay)
            response = source.session.get(calendar_url, headers=headers)
        return response


class LegacyHttpGetRetriever(HttpGetRetriever):
    """HTTP GET using plain requests. Explicit non-preferred fallback.

    Only use this if curl_cffi causes a specific, documented problem with this
    source. Prefer HttpGetRetriever (curl_cffi) in all other cases.
    """

    def __call__(self, source: BaseSource) -> _plain_requests.Response:
        url = self._resolve(self.url, source)
        params = self._resolve(self.params, source)
        headers = _plain_headers(self._resolve(self.headers, source))
        return cast(
            "_plain_requests.Response",
            _send_with_retry_after(
                lambda: _plain_requests.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                ),
                url,
                honor_retry_after=self.honor_retry_after,
                max_retry_after=self.max_retry_after,
            ),
        )


class LegacySslHttpGetRetriever(LegacyHttpGetRetriever):
    """HTTP GET using a legacy SSL session.

    Use only for endpoints that require UNSAFE_LEGACY_RENEGOTIATION (SSL
    compatibility mode).
    """

    def __call__(self, source: BaseSource) -> _plain_requests.Response:
        from waste_collection_schedule.service.SSLError import get_legacy_session

        url = self._resolve(self.url, source)
        params = self._resolve(self.params, source)
        headers = _plain_headers(self._resolve(self.headers, source))
        session = get_legacy_session()
        return cast(
            "_plain_requests.Response",
            _send_with_retry_after(
                lambda: session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                ),
                url,
                honor_retry_after=self.honor_retry_after,
                max_retry_after=self.max_retry_after,
            ),
        )


class LegacyHttpPostRetriever(HttpPostRetriever):
    """HTTP POST using plain requests. Explicit non-preferred fallback.

    Only use this if curl_cffi causes a specific, documented problem with this
    source. Prefer HttpPostRetriever (curl_cffi) in all other cases.
    """

    def __call__(self, source: BaseSource) -> _plain_requests.Response:
        url = self._resolve(self.url, source)
        params = self._resolve(self.params, source)
        data = self._resolve(self.data, source)
        json_body = self._resolve(self.json, source)
        headers = _plain_headers(self._resolve(self.headers, source))
        return cast(
            "_plain_requests.Response",
            _send_with_retry_after(
                lambda: _plain_requests.post(
                    url,
                    params=params,
                    data=data,
                    json=json_body,
                    headers=headers,
                    timeout=self.timeout,
                ),
                url,
                honor_retry_after=self.honor_retry_after,
                max_retry_after=self.max_retry_after,
            ),
        )


class _DefaultHttpGetRetriever(RetrieverFunc):
    """Zero-config GET that reads request settings from the source instance.

    Reads ``API_URL``, ``_params``, ``_headers`` and ``TIMEOUT`` from the
    source so that sources which only declare ``API_URL`` keep working without
    declaring a retriever explicitly.
    """

    def __call__(self, source: BaseSource) -> Response:
        url = source.API_URL
        params = getattr(source, "_params", None)
        headers = getattr(source, "_headers", None)
        timeout = getattr(source, "TIMEOUT", 30)
        return _send_with_retry_after(
            lambda: source.session.get(
                url,
                params=params,
                headers=headers,
                timeout=timeout,
            ),
            url,
        )


class _DefaultHttpPostRetriever(RetrieverFunc):
    """Zero-config POST that reads request settings from the source instance.

    Reads ``API_URL``, ``_params``, ``_data``, ``_json``, ``_headers`` and
    ``TIMEOUT`` from the source.
    """

    def __call__(self, source: BaseSource) -> Response:
        url = source.API_URL
        params = getattr(source, "_params", None)
        data = getattr(source, "_data", None)
        json_body = getattr(source, "_json", None)
        headers = getattr(source, "_headers", None)
        timeout = getattr(source, "TIMEOUT", 30)
        return _send_with_retry_after(
            lambda: source.session.post(
                url,
                params=params,
                data=data,
                json=json_body,
                headers=headers,
                timeout=timeout,
            ),
            url,
        )


# Zero-config default instances (used by BaseSource and simple sources).
http_get = _DefaultHttpGetRetriever()
http_post = _DefaultHttpPostRetriever()


class WithParams(RetrieverFunc):
    """Bind provider configuration without adding an unused config-form field.

    A shallow source view keeps the shared HTTP session and component context;
    the caller's params are never changed. Bound values take precedence.
    """

    def __init__(self, retrieve: RetrieverFunc, **params: Any):
        self.retrieve = retrieve
        self.params = params

    def __call__(self, source: BaseSource) -> Any:
        from copy import copy

        session = source.session
        view = copy(source)
        view.params = {**source.params, **self.params}
        view._session = session
        return self.retrieve(view)
