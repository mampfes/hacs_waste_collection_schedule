"""Record/replay HTTP at the session layer, for offline source tests.

Both HTTP stacks the sources use (curl_cffi for retrievers, plain ``requests``
for many services) route most calls through ``Session.request``, so patching
that one method on each stack intercepts the bulk of traffic (multi-request
handshakes, any follow-up fetches a parser makes). A few services bypass it and
call ``requests`` ``Session.send`` directly with a prepared request (e.g.
``AppAbfallplusDe``); ``Session.send`` is patched too so that traffic is
captured, with a re-entrancy guard so the normal ``request -> send`` path is not
recorded twice.

* ``recording(path)`` wraps a live ``fetch()``: real requests go through, and
  each (request -> response) interaction is saved to a cassette JSON file, with
  the recording date.
* ``replaying(path)`` serves those recorded responses instead of hitting the
  network, and freezes the clock to the recording date so date-windowed sources
  (ICS feeds, recurrence projections) stay deterministic.

Cassettes are matched by method + URL (+ a body hash for POSTs), consumed in
order so repeated identical requests replay correctly.

A recorded interaction also stores the request body, canonically rendered (see
``_body``), and replay rejects a request whose body differs from the recorded
one. Cassettes recorded before that field existed have no ``body`` key and are
matched exactly as they were, so nothing has to be re-recorded; the two gates in
``tests/test_offline_fixtures.py`` (``UNPINNED_INTERACTIONS``, kept in
``tests/unpinned_interactions.py``, and ``FALLBACK_BUDGET``) are what stop that unpinned remainder growing while
fixtures are refreshed.

One consequence is worth knowing before re-recording anything. A source that
puts a value in its request that changes from run to run cannot be pinned: the
recorded body holds the value from recording day and will never be sent again,
so the cassette stops replaying. A clock-derived value is safe, because replay
freezes the clock to the recording date, but a nonce or a uuid is not
(``EcoHarmonogramPL`` sends a fresh ``randrange`` hex as ``clientId``). Keep the
comparison strict. For AbfallPlus, replay supplies the recorded handshake's
client UUIDs to the service's ``_new_client_id`` seam; every request still has
to match in full.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import threading
from collections.abc import Callable
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode
from uuid import UUID

import curl_cffi.requests as _cffi
import requests
import requests.sessions as _requests_sessions
from curl_cffi.requests.exceptions import HTTPError
from freezegun import freeze_time

# How many requests each replayed cassette served off the loose method+url
# fallback rather than the exact key, keyed by absolute cassette path. A
# fallback match is a request the cassette did not really pin, so the total is a
# debt figure the gate in tests/test_offline_fixtures.py holds to a budget.
# Keyed by path (rather than a running total) because more than one test module
# replays the same cassettes in a run, and a per-path count is the same whoever
# produced it, so re-replaying a cassette overwrites rather than double-counts.
REPLAY_FALLBACKS: dict[str, int] = {}

# How many requests each replayed cassette served in total, same keying, so the
# fallback figure can be reported as a share rather than a bare count.
REPLAY_MATCHES: dict[str, int] = {}


def _body_hash(kwargs: dict) -> str:
    body = kwargs.get("json")
    if body is None:
        body = kwargs.get("data")
    if body is None:
        body = kwargs.get("params")
    if body is None:
        return ""
    return hashlib.sha1(repr(body).encode("utf-8")).hexdigest()[:10]


def _key(method: str, url: str, kwargs: dict) -> str:
    return f"{method.upper()} {url} {_body_hash(kwargs)}"


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return "base64:" + base64.b64encode(raw).decode("ascii")


def _canonical(value: Any) -> Any:
    """``value`` with every mapping key-sorted, so key order cannot matter.

    Sequences keep their order, because for a payload a list is a list. Anything
    that is not JSON-representable (a file handle, a generator) falls back to
    ``repr``, which is stable enough to compare within one process and is not
    something a source should be sending anyway.
    """
    if isinstance(value, dict):
        return {
            str(k): _canonical(v)
            for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    if isinstance(value, bytes):
        return _decode(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return repr(value)


def _form_pairs(text: str) -> list[list[str]] | None:
    """``text`` as sorted key/value pairs if it is a query string, else None."""
    stripped = text.strip()
    if not stripped or "\n" in stripped or "\r" in stripped:
        return None
    try:
        pairs = parse_qsl(stripped, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        return None
    return sorted([k, v] for k, v in pairs)


def _normalise_multipart(text: str) -> str:
    """A multipart body with its random boundary replaced by a fixed token.

    ``requests`` invents a fresh boundary for every multipart request, so the
    same logical body is never byte-identical twice. Left alone, such a body
    could never match its own recording.
    """
    if not text.startswith("--"):
        return text
    boundary = text[2:].split("\n", 1)[0].strip()
    if not boundary:
        return text
    return text.replace(boundary, "MULTIPART-BOUNDARY")


def _payload(value: Any) -> Any:
    """An already-encoded or about-to-be-encoded payload, canonically rendered.

    The same HTTP request can be written several ways: ``data={"a": 1}``,
    ``data="a=1"``, or a ``PreparedRequest`` whose ``body`` is ``b"a=1"``. All
    three must render identically, or a refactor that only changes how a body is
    built would read as a behaviour change.
    """
    if isinstance(value, bytes):
        value = _decode(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped[:1] in ("{", "["):
            try:
                return _canonical(json.loads(stripped))
            except ValueError:
                pass
        pairs = _form_pairs(value)
        return _normalise_multipart(value) if pairs is None else pairs
    if isinstance(value, dict):
        items: Any = value.items()
    elif isinstance(value, (list, tuple)):
        try:
            items = [(k, v) for k, v in value]
        except (TypeError, ValueError):
            return _canonical(value)
    else:
        return _canonical(value)
    out: list[list[str]] = []
    for k, v in items:
        if isinstance(v, (list, tuple)):
            out.extend([str(k), str(x)] for x in v)
        else:
            out.append([str(k), str(v)])
    return sorted(out)


def _render(parts: dict[str, Any]) -> str:
    return json.dumps(
        parts, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=repr
    )


def _body(kwargs: dict, with_params: bool = True) -> str:
    """Everything the request carries beyond method and URL, as one string.

    Unlike ``_body_hash``, which returns on the first of ``json``/``data``/
    ``params`` it finds, this covers every payload slot at once. That is the
    half of #7102 the hash could not see: a source sending ``json=`` alongside
    ``params=`` had its params in neither the key nor anywhere else, so
    changing them was invisible.

    ``with_params=False`` drops the ``params`` slot, for the one match path that
    compares params inside the URL instead (see ``_url_with_params``).
    """
    parts: dict[str, Any] = {}
    if kwargs.get("json") is not None:
        parts["body"] = _canonical(kwargs["json"])
    if kwargs.get("data") is not None:
        parts["data" if "body" in parts else "body"] = _payload(kwargs["data"])
    if kwargs.get("files") is not None:
        parts["files"] = _canonical(kwargs["files"])
    if with_params and kwargs.get("params") is not None:
        parts["params"] = _payload(kwargs["params"])
    return _render(parts) if parts else ""


def _url_with_params(url: str, kwargs: dict) -> str:
    """``url`` with any ``params`` folded into its query string.

    A cassette recorded from a source that built its own query string stores
    the whole thing in ``url``; the same request issued as ``url`` plus
    ``params=`` records a bare ``url`` instead. The two are the same HTTP
    request, so this gives the replay matcher a way to see that (a refactor
    moving a hand-built query onto ``params=`` must not need a re-recording).
    """
    params = kwargs.get("params")
    if not params:
        return url
    try:
        query = urlencode(params, doseq=True)
    except TypeError:
        return url
    return f"{url}{'&' if '?' in url else '?'}{query}"


class CassetteResponse:
    """Stand-in for an HTTP response, backed by a recorded interaction."""

    def __init__(self, interaction: dict):
        self.status_code: int = interaction["status"]
        self._content: bytes = base64.b64decode(interaction["content_b64"])
        self.encoding: str = interaction.get("encoding") or "utf-8"
        self.headers = requests.structures.CaseInsensitiveDict(
            interaction.get("headers") or {}
        )
        self.url: str = interaction.get("final_url") or interaction.get("url", "")

    @property
    def content(self) -> bytes:
        return self._content

    @property
    def text(self) -> str:
        return self._content.decode(self.encoding, errors="replace")

    @property
    def apparent_encoding(self) -> str:
        """Charset detected from the body, mirroring requests' Response."""
        try:
            from charset_normalizer import from_bytes

            best = from_bytes(self._content).best()
            if best and best.encoding:
                return best.encoding
        except Exception:
            pass
        return self.encoding or "utf-8"

    @property
    def ok(self) -> bool:
        return self.status_code < 400

    @property
    def reason(self) -> str:
        return "" if self.ok else f"HTTP {self.status_code}"

    def json(self) -> Any:
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise HTTPError(
                f"cassette response status {self.status_code}", response=self
            )


def _requests_response(interaction: dict) -> requests.Response:
    """Build a genuine ``requests.Response`` from a recorded interaction.

    The ``Session.send`` path replays a real Response (not the CassetteResponse
    stand-in) because some services type-check with ``isinstance(r,
    requests.Response)`` (e.g. AppAbfallplusDe's ``extract_onclicks``).
    """
    resp = requests.Response()
    resp.status_code = interaction["status"]
    resp._content = base64.b64decode(interaction["content_b64"])
    resp.encoding = interaction.get("encoding") or "utf-8"
    resp.headers.update(interaction.get("headers") or {})
    resp.url = interaction.get("final_url") or interaction.get("url", "")
    return resp


def _capture(resp: Any, method: str, url: str, kwargs: dict) -> dict:
    try:
        headers = dict(resp.headers)
    except Exception:
        headers = {}
    # The request URL and the URL the response came back from differ whenever
    # the provider redirected, and a source may read state out of the latter (a
    # customer id in the query string, say). Recording only the request URL made
    # such a source unreplayable: on replay it saw the pre-redirect URL and the
    # id was simply absent. Kept as a separate field so cassettes recorded
    # before this still load, with the request URL as the fallback.
    final_url = str(getattr(resp, "url", "") or "") or url
    # The body the request actually carried. Recorded because the key holds only
    # a hash of it, and only of one payload slot, so replay could not tell a
    # changed body from an unchanged one and matched it anyway (#7102). Always
    # written, empty string included, so that a missing key means "recorded
    # before this existed" rather than "carried nothing".
    return {
        "key": _key(method, url, kwargs),
        "method": method.upper(),
        "url": url,
        "final_url": final_url,
        "body": _body(kwargs),
        "status": resp.status_code,
        "encoding": getattr(resp, "encoding", None),
        "headers": headers,
        "content_b64": base64.b64encode(resp.content).decode("ascii"),
    }


def _prepared_key(request: Any) -> str:
    """Cassette key for a requests ``PreparedRequest`` (the ``Session.send`` path).

    At send time params are already folded into ``request.url`` and the body is
    the encoded ``request.body``, so the key is built from those rather than from
    the ``request()``-level kwargs.
    """
    body = getattr(request, "body", None)
    body_hash = (
        hashlib.sha1(repr(body).encode("utf-8")).hexdigest()[:10]
        if body is not None
        else ""
    )
    return f"{request.method.upper()} {request.url} {body_hash}"


def _prepared_body(request: Any) -> str:
    """The ``body`` field for a ``PreparedRequest``.

    Rendered into the same ``body`` slot the ``request()`` path uses, so a
    ``json=``/``data=`` call and the prepared request it becomes render the same
    string. Params are already in ``request.url`` here, so there is no params
    slot to render.
    """
    body = getattr(request, "body", None)
    return _render({"body": _payload(body)}) if body is not None else ""


def _capture_prepared(resp: Any, request: Any) -> dict:
    try:
        headers = dict(resp.headers)
    except Exception:
        headers = {}
    return {
        "key": _prepared_key(request),
        "method": request.method.upper(),
        "url": request.url,
        "body": _prepared_body(request),
        "status": resp.status_code,
        "encoding": getattr(resp, "encoding", None),
        "headers": headers,
        "content_b64": base64.b64encode(resp.content).decode("ascii"),
    }


@contextlib.contextmanager
def recording(
    path: str,
    today: str,
    extra: dict | None = None,
    expect_exception: type[BaseException]
    | tuple[type[BaseException], ...]
    | None = None,
    scrub: Callable[[list[dict]], None] | None = None,
):
    """Patch both stacks to pass through and record interactions to ``path``.

    ``extra`` is merged into the saved cassette JSON (e.g. the parent/child
    values a ``get_choices`` replay test asserts against). ``replaying`` ignores
    any keys beyond ``interactions``/``recorded_at``.

    ``expect_exception`` records a *failure* path (e.g. an ``ArgumentGuard``
    rejecting an out-of-area address): when the wrapped code raises one of
    these types, the interactions captured up to that point are persisted
    (with an ``expected_error`` entry recording the exception's type and
    message) and the exception is then re-raised, rather than being discarded
    the way an unexpected exception still is.

    ``scrub`` is called with the captured interactions just before they are
    written, and may trim them in place (see ``cassette_scrubbers.py``). It is
    for a provider whose response cannot be narrowed server side, so the
    cassette keeps only the part of it the test case reads.
    """
    interactions: list[dict] = []
    orig_cffi_request = _cffi.Session.request
    orig_request = _requests_sessions.Session.request
    orig_send = _requests_sessions.Session.send
    # requests' Session.request calls Session.send internally, so when both are
    # patched a normal request would be captured twice. This guard marks the
    # window inside our request wrapper so the nested send passes through
    # silently; only a *direct* Session.send call (no request wrapper around it,
    # e.g. AppAbfallplusDe) records at the send layer.
    guard = threading.local()

    def request_wrapper(orig):
        def wrapper(self, method, url, *args, **kwargs):
            outer = not getattr(guard, "active", False)
            if outer:
                guard.active = True
            try:
                resp = orig(self, method, url, *args, **kwargs)
            finally:
                if outer:
                    guard.active = False
            try:
                interactions.append(_capture(resp, method, url, kwargs))
            except Exception:
                pass
            return resp

        return wrapper

    def send_wrapper(self, request, **kwargs):
        resp = orig_send(self, request, **kwargs)
        if not getattr(guard, "active", False):
            try:
                interactions.append(_capture_prepared(resp, request))
            except Exception:
                pass
        return resp

    _cffi.Session.request = request_wrapper(orig_cffi_request)  # type: ignore[method-assign]
    _requests_sessions.Session.request = request_wrapper(orig_request)  # type: ignore[method-assign]
    _requests_sessions.Session.send = send_wrapper  # type: ignore[method-assign]
    success = False
    error_info: dict[str, str] | None = None
    try:
        yield interactions
        success = True
    except BaseException as exc:
        if expect_exception is not None and isinstance(exc, expect_exception):
            success = True
            error_info = {"type": type(exc).__name__, "message": str(exc)}
        raise
    finally:
        _cffi.Session.request = orig_cffi_request  # type: ignore[method-assign]
        _requests_sessions.Session.request = orig_request  # type: ignore[method-assign]
        _requests_sessions.Session.send = orig_send  # type: ignore[method-assign]
        # Only persist a cassette for a clean run (or one that raised an
        # expected exception), so an unexpected failure never leaves a
        # partial/misleading recording behind.
        if success:
            if scrub is not None:
                scrub(interactions)
            payload: dict[str, Any] = {
                "recorded_at": today,
                "interactions": interactions,
            }
            if error_info:
                payload["expected_error"] = error_info
            if extra:
                payload.update(extra)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(payload, fh, indent=2)
                fh.write("\n")


@contextlib.contextmanager
def replaying(path: str):
    """Serve recorded responses (no network) with the clock frozen to record day."""
    with open(path, encoding="utf-8") as fh:
        cassette = json.load(fh)
    interactions = cassette["interactions"]
    used = [False] * len(interactions)
    fallbacks = 0
    matches = 0

    def _body_ok(recorded: dict, sent: tuple[str, ...], rejected: list[str]) -> bool:
        """Whether ``recorded``'s body permits it to serve this request.

        A cassette recorded before bodies were stored has no ``body`` key, and
        must keep replaying exactly as it did, so an absent field waives the
        check. Present, it has to match one of the renderings of what was sent.
        """
        body = recorded.get("body")
        if body is None or body in sent:
            return True
        rejected.append(body)
        return False

    def _find(
        key: str,
        method: str,
        url: str,
        full_url: str | None = None,
        body: str = "",
        body_sans_params: str | None = None,
    ) -> dict:
        nonlocal fallbacks, matches
        matches += 1
        rejected: list[str] = []
        for i, it in enumerate(interactions):
            if not used[i] and it["key"] == key and _body_ok(it, (body,), rejected):
                used[i] = True
                return it
        # Fall back to method+url (body may not reproduce byte-for-byte), then
        # to the url with any params folded in (recorded as a hand-built query).
        # The second candidate compares params inside the URL, so the body it
        # accepts is the one with the params slot dropped.
        folded = body if body_sans_params is None else body_sans_params
        candidates: tuple[tuple[str | None, tuple[str, ...]], ...] = (
            (url, (body,)),
            (full_url, (body, folded)),
        )
        for candidate, sent in candidates:
            if candidate is None:
                continue
            for i, it in enumerate(interactions):
                if (
                    not used[i]
                    and it["method"] == method.upper()
                    and it["url"] == candidate
                    and _body_ok(it, sent, rejected)
                ):
                    used[i] = True
                    fallbacks += 1
                    return it
        if rejected:
            raise AssertionError(
                f"recorded request body does not match what was sent for "
                f"{method.upper()} {url}\n"
                f"  recorded: {' | '.join(dict.fromkeys(rejected))}\n"
                f"  sent:     {body}"
            )
        raise AssertionError(f"no recorded interaction for {method.upper()} {url}")

    def _find_by_kwargs(method: str, url: str, kwargs: dict) -> dict:
        return _find(
            _key(method, url, kwargs),
            method,
            url,
            _url_with_params(url, kwargs),
            _body(kwargs),
            _body(kwargs, with_params=False),
        )

    def lookup(method: str, url: str, kwargs: dict) -> CassetteResponse:
        return CassetteResponse(_find_by_kwargs(method, url, kwargs))

    def lookup_prepared(request: Any) -> requests.Response:
        return _requests_response(
            _find(
                _prepared_key(request),
                request.method,
                request.url,
                body=_prepared_body(request),
            )
        )

    def lookup_request_real(method: str, url: str, kwargs: dict) -> requests.Response:
        return _requests_response(_find_by_kwargs(method, url, kwargs))

    orig_cffi_request = _cffi.Session.request
    orig_request = _requests_sessions.Session.request
    orig_send = _requests_sessions.Session.send

    def cffi_request_wrapper(self, method, url, *args, **kwargs):
        return lookup(method, url, kwargs)

    def requests_request_wrapper(self, method, url, *args, **kwargs):
        # Serve the requests stack a genuine requests.Response so services that
        # type-check with isinstance(r, requests.Response) still work.
        return lookup_request_real(method, url, kwargs)

    def send_wrapper(self, request, **kwargs):
        # A request()-based call is served (and short-circuited) by the request
        # wrapper, so send is only reached by a direct Session.send call.
        return lookup_prepared(request)

    _cffi.Session.request = cffi_request_wrapper  # type: ignore[method-assign]
    _requests_sessions.Session.request = requests_request_wrapper  # type: ignore[method-assign]
    _requests_sessions.Session.send = send_wrapper  # type: ignore[method-assign]
    try:
        with contextlib.ExitStack() as stack:
            # Replay the client identities from the AbfallPlus handshake. The
            # full request body remains pinned, including app and address IDs;
            # production clients still get a fresh identity for each wizard.
            client_ids = []
            for interaction in interactions:
                if interaction["url"] != "https://app.abfallplus.de/config.xml":
                    continue
                body = interaction.get("body")
                if body is not None:
                    values = dict(json.loads(body).get("body", []))
                    if "client" in values:
                        client_ids.append(str(UUID(values["client"])))
            if client_ids:
                # Patch the service's own seam, not uuid.uuid4: the uuid module
                # is shared, so patching it would hand these IDs to any caller.
                stack.enter_context(
                    patch(
                        "waste_collection_schedule.service.AppAbfallplusDe._new_client_id",
                        side_effect=client_ids,
                    )
                )
            stack.enter_context(freeze_time(cassette["recorded_at"]))
            yield
    finally:
        _cffi.Session.request = orig_cffi_request  # type: ignore[method-assign]
        _requests_sessions.Session.request = orig_request  # type: ignore[method-assign]
        _requests_sessions.Session.send = orig_send  # type: ignore[method-assign]
        REPLAY_FALLBACKS[os.path.abspath(path)] = fallbacks
        REPLAY_MATCHES[os.path.abspath(path)] = matches
