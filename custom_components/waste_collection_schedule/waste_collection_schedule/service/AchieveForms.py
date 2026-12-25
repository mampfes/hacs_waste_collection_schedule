"""
AchieveForms (Firmstep) shared session and lookup helpers.

Many UK council waste-collection sources are built on the AchieveForms
(formerly Firmstep) self-service portal hosted at
``<council>-self.achieveservice.com``.  They all share the same two-step
handshake before data can be retrieved:

1. **Session initialisation** – obtain a ``sid`` (session key) by visiting
   the service landing page and calling ``authapi/isauthenticated``.
   An optional third GET to ``apibroker/domain/<hostname>`` warms the
   session on servers that require it.

2. **Lookup run** – POST to ``apibroker/runLookup`` with the ``sid`` and a
   ``formValues`` payload to retrieve the collection data.

Newer servers reject a lookup with 403 ``missing_context_token`` until it
carries a ``lookupContextToken``. The service page embeds a
``lookupLoadTicket``, which ``apibroker/issueContextToken`` exchanges for that
token. :class:`AchieveFormsRetriever` does this only when a server asks for it.

Usage::

    import requests
    from waste_collection_schedule.service.AchieveForms import init_session, run_lookup

    session = requests.Session()
    sid = init_session(
        session,
        initial_url="https://council-self.achieveservice.com/en/service/Bin_days",
        auth_url="https://council-self.achieveservice.com/authapi/isauthenticated",
        hostname="council-self.achieveservice.com",
        auth_test_url="https://council-self.achieveservice.com/apibroker/domain/council-self.achieveservice.com",
    )
    result = run_lookup(
        session,
        api_url="https://council-self.achieveservice.com/apibroker/runLookup",
        sid=sid,
        lookup_id="<lookup_id>",
        form_values={"Section 1": {"UPRN": {"value": "100012345678"}}},
    )
"""

import datetime
import json
import re
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import requests

from waste_collection_schedule import preprocessors, response_shape
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource


def _cache_buster() -> int:
    """The ``_`` query parameter the AchieveForms frontend adds to its calls.

    It only defeats browser caching, and the servers do not check it, so it is
    derived from today's date rather than the wall clock: the same value all
    day, which lets a recorded cassette pin the request (replay freezes the
    clock to the recording date).
    """
    today = datetime.date.today()
    midnight = datetime.datetime(
        today.year, today.month, today.day, tzinfo=datetime.UTC
    )
    return int(midnight.timestamp() * 1000)


def init_session(
    session: requests.Session,
    initial_url: str,
    auth_url: str,
    hostname: str,
    *,
    auth_test_url: str | None = None,
    timeout: int = 30,
    skip_landing_page: bool = False,
) -> str:
    """
    Perform the AchieveForms session handshake.

    Steps:
      1. GET ``initial_url`` (follows redirects; the final URL is passed as the
         ``uri`` parameter in the next step).
      2. GET ``auth_url`` with ``uri=<final_url>``, ``hostname=<hostname>``,
         ``withCredentials=true`` → extract ``r.json()["auth-session"]`` as
         the session key (sid).
      3. (Optional) GET ``auth_test_url`` with ``sid=<sid>`` and
         ``_=<timestamp_ms>`` to warm the session / perform a domain check.

    Parameters
    ----------
    session:
        A ``requests.Session`` that will be reused for subsequent API calls.
    initial_url:
        The service landing page URL.  The final URL after any redirects is
        used as the ``uri`` value when fetching the auth endpoint.
    auth_url:
        The ``authapi/isauthenticated`` endpoint URL.
    hostname:
        The AchieveForms hostname (e.g. ``council-self.achieveservice.com``).
    auth_test_url:
        Optional ``apibroker/domain/<hostname>`` URL.  When supplied, a GET
        is made after the auth call to warm the session.
    timeout:
        HTTP request timeout in seconds (default 30).
    skip_landing_page:
        When True, don't GET ``initial_url`` at all — use it verbatim as the
        ``uri`` value for the auth call. Some councils front the AchieveForms
        landing page itself with a bot-check that 403s a non-browser request,
        while the ``authapi`` endpoint accepts the same URL merely referenced
        as a query parameter (matching what a browser session would already
        have resolved it to). Default False preserves the original two-request
        behaviour for every existing caller.

    Returns
    -------
    str
        The session key (``auth-session`` value) to use in subsequent calls.

    Raises
    ------
    requests.HTTPError
        If any of the HTTP requests returns a non-2xx status code.
    """
    if skip_landing_page:
        uri = initial_url
    else:
        r = session.get(initial_url, timeout=timeout)
        r.raise_for_status()
        uri = r.url

    params: dict[str, str] = {
        "uri": uri,
        "hostname": hostname,
        "withCredentials": "true",
    }
    r = session.get(auth_url, params=params, timeout=timeout)
    r.raise_for_status()
    sid: str = r.json()["auth-session"]

    if auth_test_url is not None:
        params_test: dict[str, str | int] = {
            "sid": sid,
            "_": _cache_buster(),
        }
        r = session.get(auth_test_url, params=params_test, timeout=timeout)
        r.raise_for_status()

    return sid


_FORM_DEFINITION = re.compile(r"FS\.FormDefinition\s*=\s*")


def _form_data(page: str) -> "dict[str, Any]":
    """Return the form data a service page embeds in ``FS.FormDefinition``."""
    match = _FORM_DEFINITION.search(page)
    if match is None:
        return {}
    try:
        definition = json.JSONDecoder().raw_decode(page, match.end())[0]
    except ValueError:
        return {}
    if not isinstance(definition, dict):
        return {}
    for form in definition.values():
        data = form.get("data") if isinstance(form, dict) else None
        if isinstance(data, dict) and data.get("lookupLoadTicket"):
            return data
    return {}


class ContextToken:
    """The ``lookupContextToken`` of one fetch, issued when first demanded.

    ``value`` stays empty, and no request is made, for a server that accepts
    lookups without a token.

    Args:
        session: the session :func:`init_session` set up.
        sid: the session key it returned.
        page_url: the service page that embeds the ``lookupLoadTicket``.
        api_url: the ``apibroker/runLookup`` URL; the token endpoints sit
            beside it.
        timeout: per-request timeout in seconds.
    """

    def __init__(
        self,
        session: requests.Session,
        sid: str,
        page_url: str,
        api_url: str,
        *,
        timeout: int = 30,
    ):
        self.value = ""
        self._session = session
        self._sid = sid
        self._page_url = page_url
        self._broker_url = api_url.rsplit("/", 1)[0]
        self._timeout = timeout

    def _get(self, url: str, params: "dict[str, str] | None" = None) -> Any:
        r = self._session.get(url, params=params, timeout=self._timeout)
        r.raise_for_status()
        return r

    def _ticket(self) -> "tuple[str, str]":
        """Return the ``(form_uri, lookupLoadTicket)`` for the service page."""
        page = self._get(self._page_url).text
        data = _form_data(page)
        # A page offering to sign in first only renders the form once the
        # visitor has chosen to continue without an account.
        if not data and "anonymousLoginScreen" in page:
            separator = "&" if "?" in self._page_url else "?"
            data = _form_data(self._get(f"{self._page_url}{separator}accept=yes").text)
        if data:
            return data.get("form_uri", ""), data["lookupLoadTicket"]
        return "", ""

    def issue(self) -> str:
        """Exchange the page's load ticket for a new token and remember it.

        Returns an empty string when the page offers no ticket.
        """
        form_uri, ticket = self._ticket()
        if not ticket:
            return ""
        response = self._get(
            f"{self._broker_url}/issueContextToken",
            {
                "ctxType": "form",
                "uri": form_uri,
                "lookupLoadTicket": ticket,
                "sid": self._sid,
            },
        ).json()
        self.value = response.get("lookupContextToken", "")
        return self.value


def run_lookup(
    session: requests.Session,
    api_url: str,
    sid: str,
    lookup_id: str,
    form_values: dict,
    *,
    timeout: int = 30,
    no_retry: str = "false",
    app_name: str = "AF-Renderer::Self",
    method: str = "POST",
    headers: "dict[str, str] | None" = None,
    context_token: "ContextToken | None" = None,
) -> dict:
    """
    Call ``apibroker/runLookup`` and return the parsed JSON response.

    Parameters
    ----------
    session:
        The ``requests.Session`` previously initialised with
        :func:`init_session`.
    api_url:
        The full ``apibroker/runLookup`` endpoint URL.
    sid:
        The session key obtained from :func:`init_session`.
    lookup_id:
        The AchieveForms lookup identifier (the ``id`` query-string parameter).
    form_values:
        The dictionary to nest under ``"formValues"`` in the JSON request body.
        Ignored when ``method="GET"`` (no body is sent).
    timeout:
        HTTP request timeout in seconds (default 30).
    no_retry:
        Value for the ``noRetry`` query-string parameter (default ``"false"``).
    app_name:
        Value for the ``app_name`` query-string parameter
        (default ``"AF-Renderer::Self"``).
    method:
        ``"POST"`` (default) sends ``form_values`` as the JSON body, the
        normal runLookup call. ``"GET"`` issues a bare GET against the same
        URL/query-params with no body, for a council whose flow fetches a
        token via a GET to the runLookup endpoint rather than a POST (see
        :class:`LookupStep`'s ``method`` argument).
    headers:
        Optional extra request headers for this call (e.g. a CSRF token a
        prior step obtained), merged over the session's defaults.
    context_token:
        Optional :class:`ContextToken`. When the server answers 403
        ``..._context_token``, a token is issued and the call repeated once.

    Returns
    -------
    dict
        Parsed JSON response from the API.

    Raises
    ------
    requests.HTTPError
        If the HTTP request returns a non-2xx status code.
    """
    params: dict[str, str | int] = {
        "id": lookup_id,
        "repeat_against": "",
        "noRetry": no_retry,
        "getOnlyTokens": "undefined",
        "log_id": "",
        "app_name": app_name,
        "_": _cache_buster(),
        "sid": sid,
    }

    def send() -> Any:
        if context_token is not None and context_token.value:
            params["lookupContextToken"] = context_token.value
        if method == "GET":
            return session.get(api_url, params=params, headers=headers, timeout=timeout)
        return session.post(
            api_url,
            params=params,
            json={"formValues": form_values},
            headers=headers,
            timeout=timeout,
        )

    r = send()
    if (
        context_token is not None
        and r.status_code == 403
        and "context_token" in r.text
        and context_token.issue()
    ):
        r = send()
    r.raise_for_status()
    return r.json()


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
# Every AchieveForms/Firmstep council performs the same init_session()
# handshake before any data can be fetched, then POSTs one or more
# apibroker/runLookup calls with a {section: {field: {"value": ...}}} payload.
# Where councils genuinely differ:
#
#   * how many runLookup calls are needed (one; or a "get a token" call
#     followed by the real data call, the token/session threaded from the
#     first response into the second's formValues);
#   * the shape of the *final* call's rows_data (one row per collection; a
#     single wide "row 0" with a separate date field per waste type; a JSON
#     string embedded inside a field of row 0).
#
# AchieveFormsRetriever covers the handshake-plus-N-lookups acquisition (HTTP
# only, still returns the raw response); LookupStep declares one call in that
# chain. AchieveFormsRowsParser does the one universal bit of interpretation
# (unwrap integration.transformed.<key>) with no I/O. The shape preprocessors
# below cover the response shapes found across the ~25 dependent sources:
#
#   * one row per collection, whole row  (AchieveFormsRowsPreprocessor)
#   * one row per collection, date + label field(s) read off each row
#     (AchieveFormsRowFieldsPreprocessor)
#   * a wide single row with a date field per waste type
#     (AchieveFormsFieldMapPreprocessor; DateList when one field holds a whole
#     run of dates)
#   * a wide single row whose key names carry the labels
#     (AchieveFormsDynamicRowsPreprocessor)
#   * records JSON-encoded inside a field  (AchieveFormsJsonRowsPreprocessor)
#   * a "<waste type> - <date>" dropdown option list
#     (AchieveFormsLabelSplitPreprocessor)
#
# A council publishing an HTML fragment inside a field needs no AchieveForms
# component at all: parsers.HtmlParser(from_json_key=...) reads the fragment
# straight out of the raw response. A council that projects a next-collection
# date forward composes preprocessors.RecurrenceExpander after one of the
# above with preprocessors.Compose.
# --------------------------------------------------------------------------- #


#: Attribute :class:`AchieveFormsRetriever` publishes its chain context under.
CONTEXT_ATTR = "achieveforms_context"


def lookup_context(source: "BaseSource | None") -> "dict[str, Any]":
    """Return the retrieve chain's context for the fetch in progress.

    A :class:`LookupStep`'s ``extract`` can only reach the chain's own context
    dict, which used to end at ``retrieve``: a council whose *first* lookup
    discovers something the *records* need (a per-property service-name map,
    say) had no way to hand it to ``preprocess``. :class:`AchieveFormsRetriever`
    now publishes the same dict on the source for the rest of the pipeline to
    read, and this is the accessor::

        label_lookup=lambda source: lookup_context(source).get("map", {})

    Returns an empty dict when the source did not run an AchieveForms chain
    (or has not run one yet), so a caller never has to guard the attribute.
    """
    return getattr(source, CONTEXT_ATTR, None) or {}


class LookupStep:
    """One ``apibroker/runLookup`` call in an :class:`AchieveFormsRetriever` chain.

    Args:
        lookup_id: the runLookup ``id`` query parameter for this call.
        form_values: ``(context, source) -> dict``, building the fields nested
            under ``section`` (e.g. ``{"UPRN": {"value": ...}}``). ``context``
            is a plain dict shared across every step of the chain: it starts
            empty and carries whatever an earlier step's ``extract`` stored
            (e.g. a token this step's ``form_values`` must include). Optional
            when ``method="GET"`` (a GET call sends no body); defaults to an
            empty dict.
        section: the outer form key this call's fields nest under. AchieveForms
            panels vary here ("Section 1", "Property details", "Address", ...).
        extract: optional ``(response, context) -> None``. Mutates ``context``
            in place with a value read out of this step's raw JSON response
            (typically via ``response["integration"]["transformed"]["rows_data"]``)
            for a later step's ``form_values`` to consume. Omit for the last
            (or only) step, whose response is returned as-is.
        timeout: per-call timeout in seconds.
        method: ``"POST"`` (default), the normal runLookup call, or ``"GET"``
            for a council that fetches a token via a bare GET to the same
            runLookup endpoint (same ``id``/query-params, no JSON body) rather
            than a POST -- e.g. a one-time token issued ahead of the real
            lookup. See :func:`run_lookup`.
        no_retry: value for the ``noRetry`` query-string parameter (default
            ``"false"``; some councils' token calls require ``"true"``).
        headers: optional ``(context, source) -> dict`` of extra request
            headers for this call (e.g. a CSRF token read out of an earlier
            step's response via ``extract`` and required as a header, not a
            form field, on a later step).
        label: optional waste-type label for this step, used only when the
            retriever accumulates every step's response
            (``AchieveFormsRetriever(collect_all=True)``) -- see
            :class:`AchieveFormsMultiLookupRowsParser`. Unused otherwise.
        date_field: optional row field name holding this step's date, also
            only consumed by :class:`AchieveFormsMultiLookupRowsParser`.
        when: optional ``(context, source) -> bool``; the step is skipped when
            it returns False (a bin the property does not have, whose id an
            earlier step left empty). A skipped step contributes an empty
            response, so ``collect_all`` results stay aligned with the steps.
    """

    def __init__(
        self,
        lookup_id: str,
        form_values: "Callable[[dict[str, Any], BaseSource], dict] | None" = None,
        *,
        section: str = "Section 1",
        extract: "Callable[[dict, dict[str, Any]], None] | None" = None,
        timeout: int = 30,
        method: str = "POST",
        no_retry: str = "false",
        headers: "Callable[[dict[str, Any], BaseSource], dict[str, str]] | None" = None,
        label: "str | None" = None,
        date_field: "str | None" = None,
        when: "Callable[[dict[str, Any], BaseSource], bool] | None" = None,
    ):
        self.lookup_id = lookup_id
        self.form_values = form_values
        self.section = section
        self.extract = extract
        self.timeout = timeout
        self.method = method
        self.no_retry = no_retry
        self.headers = headers
        self.label = label
        self.date_field = date_field
        self.when = when


class GetStep:
    """A bare, authenticated GET call in an :class:`AchieveFormsRetriever` chain.

    For a council whose flow needs a plain GET to an endpoint that isn't a
    ``apibroker/runLookup`` call -- e.g. a CSRF/nonce token fetched from a
    council-specific endpoint before the main lookup. Unlike :class:`LookupStep`,
    no ``id``/``formValues`` plumbing is applied: the URL is used as given, with
    ``sid`` always added to the query params.

    Args:
        url: the URL to GET. A literal string, or a ``(context, source) ->
            str`` callable for a URL built from an earlier step's context or
            source.params.
        extract: ``(response, context) -> None``. Mutates ``context`` in
            place with a value read out of this call's raw JSON response, for
            a later step's ``form_values``/``headers``/``params`` to consume.
            A ``GetStep`` with no ``extract`` has no observable effect on the
            chain, so one is required.
        params: optional ``(context, source) -> dict`` for extra query params
            beyond ``sid``.
        headers: optional ``(context, source) -> dict`` of extra request
            headers for this call.
        timeout: per-call timeout in seconds.
    """

    def __init__(
        self,
        url: "str | Callable[[dict[str, Any], BaseSource], str]",
        *,
        extract: "Callable[[dict, dict[str, Any]], None]",
        params: "Callable[[dict[str, Any], BaseSource], dict] | None" = None,
        headers: "Callable[[dict[str, Any], BaseSource], dict[str, str]] | None" = None,
        timeout: int = 30,
    ):
        self.url = url
        self.extract = extract
        self.params = params
        self.headers = headers
        self.timeout = timeout


class AchieveFormsRetriever(RetrieverFunc):
    """Perform the AchieveForms handshake, then one or more runLookup calls.

    Wire a source with::

        retrieve = AchieveFormsRetriever(
            hostname="tendring-self.achieveservice.com",
            service_page="Rubbish_and_recycling_collection_days",
            steps=[
                LookupStep(
                    "6347acbadc425",
                    section="Address",
                    form_values=lambda ctx, source: {
                        "selectedUPRN": {"value": source.params["uprn"]}
                    },
                ),
            ],
        )

    A two-call ("get a token, then fetch") council adds a second step and an
    ``extract`` on the first::

        def _extract_token(response, context):
            context["token"] = response["integration"]["transformed"]["rows_data"]["0"]["token"]

        steps = [
            LookupStep("<token-lookup-id>", form_values=lambda ctx, source: {...}, extract=_extract_token),
            LookupStep("<data-lookup-id>", form_values=lambda ctx, source: {
                "token": {"value": ctx["token"]},
                "uprn": {"value": source.params["uprn"]},
            }),
        ]

    Args:
        hostname: the AchieveForms hostname (e.g.
            ``"tendring-self.achieveservice.com"``). Used for the session
            handshake and, unless overridden below, to derive the standard
            endpoint URLs.
        steps: one :class:`LookupStep` (or :class:`GetStep`, for a plain GET
            mid-chain) per call, run in order. The last step's raw JSON
            response is returned unparsed, unless ``collect_all`` is set.
        service_page: shorthand for the common landing-page path,
            ``https://{hostname}/en/service/{service_page}``. Ignored when
            ``initial_url`` is given directly.
        initial_url: the service landing page GET, when the council's path
            doesn't fit the ``service_page`` shorthand (e.g. an
            ``/en/AchieveForms/?form_uri=...`` landing URL). One of
            ``initial_url`` / ``service_page`` is required.
        auth_url / api_url: override the derived
            ``https://{hostname}/authapi/isauthenticated`` /
            ``https://{hostname}/apibroker/runLookup`` endpoints, for a council
            that proxies them under a different host/path.
        auth_test_url: optional ``apibroker/domain/<hostname>`` warm-up GET,
            passed straight through to :func:`init_session`.
        skip_landing_page: when True, don't GET ``initial_url`` — use it
            verbatim as the auth call's ``uri`` value. For a council whose
            landing page itself 403s a non-browser GET (a bot-check in front
            of the page, but not in front of ``authapi``); see
            :func:`init_session`.
        timeout: handshake timeout in seconds. Each step has its own timeout
            for its runLookup call.
        collect_all: when True, return a ``list`` of every step's raw response
            (in step order) instead of just the last one. For a council that
            needs one independent runLookup per bin type rather than a
            token-passing chain -- pair with
            :class:`AchieveFormsMultiLookupRowsParser`, which reads each
            step's ``label``/``date_field`` back off ``source.retrieve.steps``
            to know which response is which.
    """

    def __init__(
        self,
        *,
        hostname: str,
        steps: "list[LookupStep | GetStep]",
        service_page: "str | None" = None,
        initial_url: "str | None" = None,
        auth_url: "str | None" = None,
        api_url: "str | None" = None,
        auth_test_url: "str | None" = None,
        skip_landing_page: bool = False,
        timeout: int = 30,
        collect_all: bool = False,
    ):
        if not initial_url and not service_page:
            raise ValueError(
                "AchieveFormsRetriever requires either initial_url or service_page"
            )
        self.hostname = hostname
        self.steps = steps
        self.service_page = service_page
        self._initial_url = initial_url
        self._auth_url = auth_url
        self._api_url = api_url
        self.auth_test_url = auth_test_url
        self.skip_landing_page = skip_landing_page
        self.timeout = timeout
        self.collect_all = collect_all

    @property
    def initial_url(self) -> str:
        return (
            self._initial_url
            or f"https://{self.hostname}/en/service/{self.service_page}"
        )

    @property
    def auth_url(self) -> str:
        return self._auth_url or f"https://{self.hostname}/authapi/isauthenticated"

    @property
    def api_url(self) -> str:
        return self._api_url or f"https://{self.hostname}/apibroker/runLookup"

    def __call__(self, source: "BaseSource") -> "dict | list[dict]":
        session = source.session
        sid = init_session(
            session,
            self.initial_url,
            self.auth_url,
            self.hostname,
            auth_test_url=self.auth_test_url,
            timeout=self.timeout,
            skip_landing_page=self.skip_landing_page,
        )
        context_token = ContextToken(
            session, sid, self.initial_url, self.api_url, timeout=self.timeout
        )
        context: dict[str, Any] = {}
        # Publish the chain's context on the source so the pipeline steps that
        # run after retrieve can read what an earlier LookupStep discovered.
        # The same dict object is mutated as the steps run, so a reader in
        # preprocess sees the finished state. See :func:`lookup_context`.
        setattr(source, CONTEXT_ATTR, context)
        result: dict = {}
        results: list[dict] = []
        for step in self.steps:
            if isinstance(step, GetStep):
                url = step.url(context, source) if callable(step.url) else step.url
                params: dict[str, Any] = {"sid": sid}
                if step.params is not None:
                    params.update(step.params(context, source))
                headers = step.headers(context, source) if step.headers else None
                r = session.get(
                    url, params=params, headers=headers, timeout=step.timeout
                )
                r.raise_for_status()
                result = r.json()
                step.extract(result, context)
            elif step.when is not None and not step.when(context, source):
                result = {}
            else:
                form_values = (
                    step.form_values(context, source) if step.form_values else {}
                )
                headers = step.headers(context, source) if step.headers else None
                result = run_lookup(
                    session,
                    self.api_url,
                    sid,
                    step.lookup_id,
                    {step.section: form_values},
                    timeout=step.timeout,
                    no_retry=step.no_retry,
                    method=step.method,
                    headers=headers,
                    context_token=context_token,
                )
                if step.extract is not None:
                    step.extract(result, context)
            results.append(result)
        return results if self.collect_all else result


class AchieveFormsRowsParser(Parser[Any]):
    """Unwrap ``integration.transformed.<key>`` from an AchieveForms response.

    Does no further interpretation: ``rows_data`` comes back from the platform
    as either a dict keyed by row index (``{"0": {...}, "1": {...}}``) or,
    less often, a bare list — this returns it unchanged so a preprocessor can
    handle whichever shape this council's lookup returns. No I/O, so it runs
    standalone against a cached JSON fixture.

    Args:
        key: which ``integration.transformed`` collection to unwrap. Defaults
            to ``"rows_data"``, the platform's normal per-record payload. Set
            it to ``"select_data"`` for a council that publishes the schedule
            as the option list behind a dropdown instead (a list of
            ``{"label": ..., "value": ...}`` entries, the label combining the
            waste type and the date) — pair that with
            :class:`AchieveFormsLabelSplitPreprocessor`.

    Also reads the response list of an ``AchieveFormsRetriever(collect_all=True)``
    whose lookups all return the same row shape, the waste type sitting in the
    rows themselves (e.g. one lookup per bin stream, each naming the bins it
    collects). The rows of every response are merged into one list, in step
    order; a step skipped by its ``when`` (an empty response) adds none. Use
    :class:`AchieveFormsMultiLookupRowsParser` instead when the label is a
    property of the step rather than of the row.
    """

    def __init__(self, key: str = "rows_data"):
        self.key = key

    def __call__(
        self, raw: "dict | list[dict]", source: "BaseSource | None" = None
    ) -> Any:
        if isinstance(raw, list):
            merged: list[dict] = []
            for response in raw:
                if response:
                    merged.extend(_rows(self._unwrap(response, source)))
            return merged
        return self._unwrap(raw, source)

    def _unwrap(self, raw: dict, source: "BaseSource | None") -> Any:
        rows = raw.get("integration", {}).get("transformed", {}).get(self.key)
        response_shape.expect(
            isinstance(rows, (dict, list)),
            source_name=response_shape.source_name(source),
            detail=f"AchieveForms response missing integration.transformed.{self.key}",
            raw=raw,
        )
        return rows


_XML_ROW_RE = re.compile(r"<Row\b[^>]*>(.*?)</Row>", re.S)
_XML_RESULT_RE = re.compile(
    r'<result\b[^>]*?\bcolumn="([^"]+)"[^>]*?(?:/>|>(.*?)</result>)', re.S
)


class AchieveFormsXmlRowsParser(Parser[Any]):
    """Read the XML a lookup returns in ``data`` into row dicts.

    Some lookups have no ``integration.transformed`` rows; the records are in
    the raw ``data`` field instead, as the integration's XML::

        <Rows><Row><result column="Bartec_Refuse_Date" isNull="False">
        2026-10-01T00:00:00</result>...</Row></Rows>

    Each ``<Row>`` becomes a ``{column: text}`` dict (a null column is an empty
    string), which the shape preprocessors read like ``rows_data``. A reply
    without a ``<Row>`` parses to an empty list; one with no ``data`` at all is
    a changed response and raises.
    """

    def __call__(self, raw: dict, source: "BaseSource | None" = None) -> Any:
        from html import unescape

        data = raw.get("data") if isinstance(raw, dict) else None
        response_shape.expect(
            isinstance(data, str),
            source_name=response_shape.source_name(source),
            detail="AchieveForms response has no XML 'data' field",
            raw=raw,
        )
        assert isinstance(data, str)
        return [
            {
                column: unescape(value or "").strip()
                for column, value in _XML_RESULT_RE.findall(row)
            }
            for row in _XML_ROW_RE.findall(data)
        ]


def _rows(rows: Any) -> "list[dict]":
    """Normalise a parsed AchieveForms container into a list of row dicts.

    ``rows_data`` arrives either keyed by row index or as a bare list, and an
    entry that isn't a dict is dropped rather than passed on.
    """
    if isinstance(rows, dict):
        values: Any = rows.values()
    elif isinstance(rows, list):
        values = rows
    else:
        return []
    return [row for row in values if isinstance(row, dict)]


def _row_key(row_key: Any, source: "BaseSource | None") -> str:
    """Resolve a ``row_key`` that may be a ``(source) -> str`` callable."""
    return row_key(source) if callable(row_key) else row_key


def _single_row(rows: Any, row_key: str) -> dict:
    """Pick the one summary row out of a parsed AchieveForms container.

    ``row_key`` selects it when the container is keyed by row index; a
    container that is already a single flat dict is used as-is, and a list
    falls back to its first entry.
    """
    if isinstance(rows, dict) and row_key in rows:
        row = rows[row_key]
    elif isinstance(rows, dict):
        row = rows
    elif rows:
        row = rows[0]
    else:
        row = {}
    return row if isinstance(row, dict) else {}


class AchieveFormsRowsPreprocessor(preprocessors.Preprocessor[Any, dict]):
    """Yield each AchieveForms row as its own record.

    The most common AchieveForms response shape is one row per collection,
    which the platform returns as ``rows_data`` keyed by row index
    (``{"0": {...}, "1": {...}}``) and, less often, as a bare list.
    :class:`AchieveFormsRowsParser` deliberately passes that container through
    unchanged, so a row-per-collection council needs the container turned into
    a stream of rows before a row transformer sees it::

        parse = AchieveFormsRowsParser()
        preprocess = AchieveFormsRowsPreprocessor()
        transform = JsonTransformer(date_key="Date", type_key="Round_Type", ...)

    Either container shape is accepted, and an entry that isn't a row dict is
    skipped rather than passed on to the transformer.

    Args:
        row_key: when set, yield only this one row instead of every row. Use
            it for a council whose lookup returns a row *per property* keyed
            by UPRN (pass a ``(source) -> str`` callable reading
            ``source.params``) or a single wide summary row under ``"0"``,
            where the rest of the container is not this property's schedule.
            The selected row is then the single record a follow-up stage (e.g.
            ``preprocessors.RecurrenceExpander``) reads its fields off.
    """

    def __init__(
        self,
        *,
        row_key: "str | Callable[[BaseSource | None], str] | None" = None,
    ):
        self.row_key = row_key

    def __call__(self, rows: Any, source: "BaseSource | None" = None) -> "Any":
        if self.row_key is not None:
            key = self.row_key(source) if callable(self.row_key) else self.row_key
            row = rows.get(key) if isinstance(rows, dict) else None
            if isinstance(row, dict):
                yield row
            return
        yield from _rows(rows)


class LabelField(str):
    """Marker: use another row field as the label, not a fixed string.

    In an :class:`AchieveFormsFieldMapPreprocessor` ``fields`` entry, wrap the
    label in ``LabelField(...)`` when the human-readable waste-type name is
    itself a field on the row (e.g. a service's display name alongside its
    next-collection date), rather than a name the source would otherwise
    hard-code::

        fields=[
            ("FoodWasteServiceNextCollection", LabelField("FoodWasteServiceName")),
            ("GardenWasteServiceNextCollection", LabelField("GardenWasteServiceName")),
        ]

    A plain ``str`` label (not wrapped) is used as-is, unchanged from before.
    Subclassing ``str`` keeps :data:`FieldMapEntry`'s element type a plain
    ``str`` while remaining distinguishable via ``isinstance(label, LabelField)``.
    """

    __slots__ = ()


# A field-map entry is either (date_field, label) or, when the waste type is
# only collected for some properties, (date_field, label, condition_field).
# ``label`` is either a literal string or a :class:`LabelField` (read the
# label from another field on the same row).
type FieldMapEntry = "tuple[str, str] | tuple[str, str, str]"


@dataclass(frozen=True)
class DateList:
    """Marker: an :class:`AchieveFormsFieldMapPreprocessor` field holds *many* dates.

    The usual field-map shape is one date per field. Some councils instead put
    the whole run of upcoming dates for a bin type into a single field as a
    small HTML fragment (``"<br />Wednesday 15 July 2026<br />Wednesday 22
    July 2026..."``), sometimes with a footnote paragraph after it. Pass one
    of these as ``date_list`` and each entry in the field becomes its own
    record, all sharing that field's label::

        preprocess = AchieveFormsFieldMapPreprocessor(
            fields=[("listRefDatesHTML", "refuse bin")],
            date_list=DateList(stop_at="<p>", strip="* "),
            parse_date=date_parsers.for_format("%A %d %B %Y"),
        )

    Args:
        separator: what joins the dates within the field.
        stop_at: when set, everything from the first occurrence of this marker
            onwards is discarded before splitting (a trailing note after the
            list of dates).
        strip: when set, these characters are stripped from the *end* of each
            entry (a footnote marker such as ``"*"``).
    """

    separator: str = "<br />"
    stop_at: "str | None" = None
    strip: "str | None" = None

    def entries(self, raw: str) -> "list[str]":
        """Split one field's raw value into its individual date strings."""
        text = raw.split(self.stop_at)[0] if self.stop_at else raw
        found = []
        for entry in text.split(self.separator):
            if not entry:
                continue
            found.append(entry.rstrip(self.strip) if self.strip else entry)
        return found


def _looks_true(value: Any) -> bool:
    """AchieveForms represents booleans as strings; treat the common truthy ones."""
    return str(value).strip().lower() in {"true", "yes", "1"}


class AchieveFormsFieldMapPreprocessor(
    preprocessors.Preprocessor[Any, "tuple[Any, str]"]
):
    """Turn one wide AchieveForms row into ``(date, label)`` records.

    Several AchieveForms lookups return a *single* summary row with a separate
    date field per waste type (and sometimes an eligibility field) rather than
    one row per collection::

        preprocess = AchieveFormsFieldMapPreprocessor(
            fields=[
                ("nextResidualCollection", "Residual waste"),
                ("nextGreenCollection", "Green recycling box"),
                ("nextFoodCollection", "Food waste", "eligibleFoodCollection"),
            ],
        )
        transform = RowTransformer(type_value_map={...})

    Args:
        fields: a sequence of ``(date_field, label)`` or ``(date_field, label,
            condition_field)`` entries (see :data:`FieldMapEntry`). ``label``
            is a literal string by default; wrap it in ``LabelField(...)`` to
            read the label from another field on the same row instead (a
            service's own display name) -- see :class:`LabelField`. When a
            ``condition_field`` is given, that waste type is skipped unless the
            row's value for it looks true (AchieveForms represents booleans as
            the strings ``"True"``/``"False"``).
        row_key: the key of the row to read when the parsed value is a dict
            keyed by row index (default ``"0"``, the common single-row shape),
            or a ``(source) -> str`` callable for a lookup that keys its one
            row by the property (the UPRN). Ignored when the parsed value is
            already a single flat dict.
        min_year: a parsed date whose year is under this is treated as
            AchieveForms' "no next collection scheduled" sentinel (e.g.
            ``0001-01-01``) and skipped. Default 2000.
        parse_date: a ``date_parsers`` callable used to parse each field's raw
            string (and to evaluate ``min_year``). Defaults to
            ``date_parsers.auto``; pass an explicit
            ``date_parsers.for_format(...)`` for a day-first (or otherwise
            ambiguous) format such as UK ``DD/MM/YYYY``, since dateutil's auto
            mode is month-first by default.
        truncate: when set, each field's raw string is sliced to this many
            leading characters before parsing (e.g. ``truncate=10`` to drop a
            trailing ``" HH:MM:SS"`` AchieveForms sometimes appends to a
            otherwise-fixed-width date).
        date_list: set a :class:`DateList` when each field holds a *run* of
            dates for that bin type rather than a single next-collection date;
            every entry becomes its own record under the field's label.
    """

    def __init__(
        self,
        fields: "Sequence[FieldMapEntry]",
        *,
        row_key: "str | Callable[[BaseSource | None], str]" = "0",
        min_year: int = 2000,
        parse_date: "Any | None" = None,
        truncate: "int | None" = None,
        date_list: "DateList | None" = None,
    ):
        from waste_collection_schedule import date_parsers

        self.fields = fields
        self.row_key = row_key
        self.min_year = min_year
        self.parse_date = parse_date or date_parsers.auto
        self.truncate = truncate
        self.date_list = date_list

    def __call__(self, rows: Any, source: "BaseSource | None" = None) -> "Any":
        row = _single_row(rows, _row_key(self.row_key, source))
        if not row:
            return

        for entry in self.fields:
            date_field, label = entry[0], entry[1]
            condition_field = entry[2] if len(entry) > 2 else None
            if condition_field and not _looks_true(row.get(condition_field)):
                continue
            if isinstance(label, LabelField):
                resolved_label = str(row.get(str(label)) or "").strip()
                if not resolved_label:
                    continue
            else:
                resolved_label = label
            raw_value = str(row.get(date_field) or "").strip()
            if not raw_value:
                continue
            raw_dates = (
                self.date_list.entries(raw_value)
                if self.date_list is not None
                else [raw_value]
            )
            for raw_date in raw_dates:
                if self.truncate is not None:
                    raw_date = raw_date[: self.truncate]
                try:
                    parsed = self.parse_date(raw_date)
                except (ValueError, TypeError):
                    continue
                if parsed.year < self.min_year:
                    continue
                yield parsed, resolved_label


class AchieveFormsRowFieldsPreprocessor(
    preprocessors.Preprocessor[Any, "tuple[Any, str]"]
):
    """Read ``(date, label)`` records off each AchieveForms row.

    The counterpart to :class:`AchieveFormsFieldMapPreprocessor`: there, one
    wide row carries a date field per waste type; here the council returns one
    row *per collection date*, carrying the waste type alongside it. Where
    :class:`AchieveFormsRowsPreprocessor` hands the whole row to a
    ``JsonTransformer``, this narrows each row to the two fields that matter,
    which is what the shapes below need::

        preprocess = AchieveFormsRowFieldsPreprocessor(
            date_field="Date",
            label_fields=("Service1", "Service2", "Service3"),
            truncate=10,
        )
        transform = RowTransformer(parse_date=date_parsers.for_format("%d/%m/%Y"), ...)

    Args:
        date_field: the row field holding this collection's date, or several
            fields when a row carries more than one date for its service (a
            last and a next instance); each populated one becomes a record.
        label_fields: the row field(s) naming the waste type(s). By default a
            row emits one record per *populated* field, for a council that
            lists several services collected on the same date in sibling
            fields (``Service1``/``Service2``/``Service3``).
        first_label_only: treat ``label_fields`` as a fallback chain instead:
            only the first populated field is used, for a council that
            publishes a human-readable name and an internal code side by side
            (``label`` then ``ServiceItemName``) and means them as one label.
        split_labels: a separator (string or compiled regex) when one field
            names several items at once ("Blue Food Caddy and Black & Green
            Recycling Boxes"); each becomes its own record. Empty fragments
            are dropped.
        label_lookup: ``(source) -> mapping``, applied to every raw label, for
            a council whose per-property service names are only meaningful via
            a map an earlier :class:`LookupStep` discovered — read it with
            :func:`lookup_context`. A label missing from the mapping drops
            that record, which is how the property's own subscribed services
            get filtered out of a generic task list.
        truncate: slice each raw date to this many leading characters (e.g.
            ``truncate=10`` to drop the trailing ``" HH:MM:SS"`` AchieveForms
            sometimes appends to an otherwise-fixed-width date).
        parse_date: when set, the date is parsed here (a row whose date won't
            parse is skipped) rather than being passed to the transformer as a
            string. Needed when a follow-up stage wants a real ``date`` — a
            ``preprocessors.RecurrenceExpander`` projecting the next
            collection forward, say. Leave unset to let the transformer parse.
        dedupe: drop a record whose ``(date, label)`` pair has already been
            emitted during this fetch, for a provider whose job feed repeats
            an entry.
        min_year: with ``parse_date``, a date whose year is under this is the
            platform's "no date" placeholder (``1900-01-01``) and is skipped,
            as in :class:`AchieveFormsFieldMapPreprocessor`.
    """

    def __init__(
        self,
        *,
        date_field: "str | Sequence[str]",
        label_fields: "Sequence[str]",
        first_label_only: bool = False,
        split_labels: "str | re.Pattern[str] | None" = None,
        label_lookup: "Callable[[BaseSource | None], Mapping[str, str]] | None" = None,
        truncate: "int | None" = None,
        parse_date: "Any | None" = None,
        dedupe: bool = False,
        min_year: "int | None" = None,
    ):
        self.date_fields = (
            (date_field,) if isinstance(date_field, str) else tuple(date_field)
        )
        self.label_fields = tuple(label_fields)
        self.first_label_only = first_label_only
        self.split_labels = (
            re.compile(split_labels) if isinstance(split_labels, str) else split_labels
        )
        self.label_lookup = label_lookup
        self.truncate = truncate
        self.parse_date = parse_date
        self.dedupe = dedupe
        self.min_year = min_year

    def _labels(self, row: dict) -> "list[str]":
        labels: list[str] = []
        for field_name in self.label_fields:
            value = row.get(field_name)
            if not value:
                continue
            if self.split_labels is not None:
                labels += [
                    part.strip()
                    for part in self.split_labels.split(str(value))
                    if part.strip()
                ]
            else:
                labels.append(str(value))
            if self.first_label_only:
                break
        return labels

    def __call__(self, rows: Any, source: "BaseSource | None" = None) -> "Any":
        mapping = self.label_lookup(source) if self.label_lookup is not None else None
        seen: set[tuple] = set()
        for row in _rows(rows):
            for date_field in self.date_fields:
                raw_date = row.get(date_field)
                if not raw_date:
                    continue
                date_value: Any = str(raw_date)
                if self.truncate is not None:
                    date_value = date_value[: self.truncate]
                if self.parse_date is not None:
                    try:
                        date_value = self.parse_date(date_value)
                    except (ValueError, TypeError):
                        continue
                    if self.min_year is not None and date_value.year < self.min_year:
                        continue
                for label in self._labels(row):
                    if mapping is not None:
                        mapped = mapping.get(label)
                        if mapped is None:
                            continue
                        label = mapped
                    if self.dedupe:
                        key = (date_value, label.lower())
                        if key in seen:
                            continue
                        seen.add(key)
                    yield date_value, label


class AchieveFormsLabelSplitPreprocessor(
    preprocessors.Preprocessor[Any, "tuple[str, str]"]
):
    """Split a combined ``"<waste type> - <date>"`` label into a ``(date, label)`` row.

    The shape a council produces when the schedule is published as the option
    list behind a dropdown (``integration.transformed.select_data``, reachable
    via ``AchieveFormsRowsParser(key="select_data")``) rather than as rows: the
    only useful content is each option's display label, which combines the bin
    type and the collection date::

        parse = AchieveFormsRowsParser(key="select_data")
        preprocess = AchieveFormsLabelSplitPreprocessor()
        transform = RowTransformer(parse_date=date_parsers.for_format("%d/%m/%Y"), ...)

    Only the *last* separator splits, so a bin type that contains the
    separator itself ("RECYCLING BIN - 240L - 25/09/2026") stays intact. An
    entry with no separator is skipped.

    The same shape also turns up as a summary row with one such text per
    service field, the type leading ("Refuse: Fri 2 Oct then every Fri"):
    pass those fields and ``split_at="first"``, and let the transformer's date
    parser read the date off the front of the remainder.

    Args:
        field: the entry field holding the combined label, or several fields
            of one row, each read the same way.
        separator: what separates the date from the waste type.
        split_at: ``"last"`` (default) splits at the last separator, where the
            date is the tail; ``"first"`` at the first, where the waste type is
            the head and the rest may itself contain the separator.
    """

    def __init__(
        self,
        *,
        field: "str | Sequence[str]" = "label",
        separator: str = " - ",
        split_at: str = "last",
    ):
        if split_at not in ("first", "last"):
            raise ValueError(f"split_at must be 'first' or 'last', not {split_at!r}")
        self.fields = (field,) if isinstance(field, str) else tuple(field)
        self.separator = separator
        self.split_at = split_at

    def __call__(self, rows: Any, source: "BaseSource | None" = None) -> "Any":
        for row in _rows(rows):
            for field_name in self.fields:
                label = str(row.get(field_name) or "").strip()
                if self.split_at == "first":
                    parts = label.split(self.separator, 1)
                else:
                    parts = label.rsplit(self.separator, 1)
                if len(parts) != 2:
                    continue
                waste_type, date_str = parts
                yield date_str.strip(), waste_type.strip()


class AchieveFormsIndexedFieldsPreprocessor(preprocessors.Preprocessor[Any, dict]):
    """Regroup numbered fields of one summary row into one record per number.

    A Bartec-backed lookup can flatten a whole list into one row, repeating a
    group of fields under a running number::

        bartecAnnualBin1Type: "General Waste"   bartecAnnualBin1Day: "30"
        bartecAnnualBin1Month: "September"      bartecAnnualBin2Type: ...

    With ``prefix="bartecAnnualBin"`` each number becomes one record keyed by
    the rest of the field name (``{"Type": ..., "Day": ..., "Month": ...}``),
    in numeric order, for a ``JsonTransformer`` to read::

        preprocess = AchieveFormsIndexedFieldsPreprocessor("bartecAnnualBin")
        transform = JsonTransformer(
            date_key=lambda r: f"{r['Day']} {r['Month']}", type_key="Type", ...
        )

    Args:
        prefix: the text before the number in every field of the group.
        row_key: which row to read (default ``"0"``), or a ``(source) -> str``
            callable; see :class:`AchieveFormsFieldMapPreprocessor`.
        require: fields a group must have (non-empty) to be emitted, so a
            half-filled trailing group is skipped rather than half-read.
    """

    def __init__(
        self,
        prefix: str,
        *,
        row_key: "str | Callable[[BaseSource | None], str]" = "0",
        require: "Sequence[str]" = (),
    ):
        self.pattern = re.compile(rf"^{re.escape(prefix)}(\d+)(\D\w*)$")
        self.row_key = row_key
        self.require = tuple(require)

    def __call__(self, rows: Any, source: "BaseSource | None" = None) -> "Any":
        row = _single_row(rows, _row_key(self.row_key, source))
        groups: dict[int, dict[str, Any]] = {}
        for key, value in row.items():
            match = self.pattern.match(key)
            if match:
                groups.setdefault(int(match.group(1)), {})[match.group(2)] = value
        for number in sorted(groups):
            group = groups[number]
            if all(group.get(name) for name in self.require):
                yield group


class AchieveFormsJsonRowsPreprocessor(preprocessors.Preprocessor[Any, dict]):
    """Decode a JSON-string field embedded in a summary row into row dicts.

    Some AchieveForms lookups return the real per-collection records as a
    JSON-encoded string nested inside a field of the single summary row
    (e.g. a Bartec-backed council's ``jobsJSON`` field) rather than as
    ``rows_data`` entries directly::

        preprocess = AchieveFormsJsonRowsPreprocessor(json_field="jobsJSON")
        transform = JsonTransformer(
            date_key="jobDate",
            type_key=lambda r: r.get("jobType") or r.get("jobName") or "Unknown",
            type_value_map={...},
        )

    Args:
        json_field: the row field name holding the JSON-encoded list string.
        row_key: the key of the summary row to read (default ``"0"``).
        dedupe_key: optional ``(item) -> Hashable``; when given, a later item
            producing the same key as an earlier one is dropped (the
            provider's job feed can repeat an entry).
    """

    def __init__(
        self,
        json_field: str,
        *,
        row_key: str = "0",
        dedupe_key: "Callable[[dict], Hashable] | None" = None,
    ):
        self.json_field = json_field
        self.row_key = row_key
        self.dedupe_key = dedupe_key

    def __call__(self, rows: Any, source: "BaseSource | None" = None) -> "Any":
        row = rows.get(self.row_key, {}) if isinstance(rows, dict) else {}
        raw = row.get(self.json_field) if isinstance(row, dict) else None
        try:
            items = json.loads(raw) if raw else []
        except (ValueError, TypeError):
            response_shape.expect(
                False,
                source_name=response_shape.source_name(source),
                detail=f"{self.json_field!r} field is not valid JSON",
                raw=raw,
            )
            return

        seen: set[Hashable] = set()
        for item in items:
            if self.dedupe_key is not None:
                key = self.dedupe_key(item)
                if key in seen:
                    continue
                seen.add(key)
            yield item


class AchieveFormsDynamicRowsPreprocessor(
    preprocessors.Preprocessor[Any, "tuple[Any, str]"]
):
    """Turn one wide AchieveForms row into ``(date, label)`` records, where the
    waste-type labels come from the row's OWN key names rather than a fixed
    ``fields=`` list.

    Some AchieveForms lookups return a summary row whose bin-type fields
    aren't a small fixed set: the field name itself carries the label, and a
    property may even carry two competing variants of the same field (e.g.
    Highland's ``refuseNextDateOld`` / ``refuseNextDateNew``, switched per
    property by another flag on the row). ``key_pattern`` is matched against
    every key in the row; its single capture group becomes the label::

        preprocess = AchieveFormsDynamicRowsPreprocessor(
            re.compile(r"^(.+?)NextDate(?:New|Old)?$"),
        )
        transform = RowTransformer(type_value_map={...})

    Args:
        key_pattern: a compiled regex (or pattern string) matched against
            each row key, with exactly one capture group -- the label. Keys
            that don't match, or whose value is falsy, are skipped.
        row_key: the key of the row to read when the parsed value is a dict
            keyed by row index (default ``"0"``), or a ``(source) -> str``
            callable for a lookup that keys its one row by the property (the
            UPRN). Ignored when the parsed value is already a single flat dict.
        split_label: split a PascalCase captured label into words
            (``"GeneralWaste"`` -> ``"General Waste"``). Default False (most
            AchieveForms key prefixes are already a single lower-case word;
            set True for a provider whose keys are genuinely PascalCase).
        key_filter: optional ``(key, row) -> bool`` called for every
            pattern-matching key, to resolve a per-row ambiguity such as
            Highland's New/Old variant switch -- return False to skip that
            key for this row. Default: every matching key is used.
        min_year: a parsed date whose year is under this is treated as
            AchieveForms' "no next collection scheduled" sentinel and
            skipped. Default 2000.
        parse_date: a ``date_parsers`` callable used to parse each matched
            value. Defaults to ``date_parsers.auto``.
        keep_today: opt-in ``(last_date_suffix, next_date_suffix)`` pair.
            When set, a key ending in ``last_date_suffix`` is used only if
            its parsed date is today and the same bin's matching
            ``{prefix}{next_date_suffix}`` field is not already today.
            Earlier last dates are past collections and are ignored; if
            the next date is still today, that already provides the entry
            (no duplicate). Default None: every pattern-matching key is
            used, as before. Enable with one line, e.g.
            ``keep_today=("LastDateRaw", "NextDate")``.
    """

    def __init__(
        self,
        key_pattern: "str | re.Pattern[str]",
        *,
        row_key: "str | Callable[[BaseSource | None], str]" = "0",
        split_label: bool = False,
        key_filter: "Callable[[str, dict], bool] | None" = None,
        min_year: int = 2000,
        parse_date: "Any | None" = None,
        keep_today: "tuple[str, str] | None" = None,
    ):
        from waste_collection_schedule import date_parsers

        if keep_today is not None and (
            not isinstance(keep_today, tuple)
            or len(keep_today) != 2
            or not all(isinstance(part, str) and part for part in keep_today)
        ):
            raise ValueError(
                "keep_today must be a (last_date_suffix, next_date_suffix) "
                "pair of non-empty strings"
            )

        self.key_pattern = (
            re.compile(key_pattern) if isinstance(key_pattern, str) else key_pattern
        )
        self.row_key = row_key
        self.split_label = split_label
        self.key_filter = key_filter
        self.min_year = min_year
        self.parse_date = parse_date or date_parsers.auto
        self.keep_today = keep_today

    def _use_last_date(self, key: str, row: dict) -> bool:
        """Use a last-date field only when it is today's collection.

        Once the portal has recorded today's collection it may advance the
        matching next-date field to the following one, so today's collection
        is only in the last-date field. Earlier last dates are past
        collections and are ignored. If the same bin's next date is still
        today, that already provides the entry.
        """
        if self.keep_today is None:
            return True
        last_suffix, next_suffix = self.keep_today
        if not key.endswith(last_suffix):
            return True
        today = datetime.date.today()
        try:
            if self.parse_date(str(row[key])) != today:
                return False
        except (ValueError, OverflowError, TypeError):
            return False
        next_text = row.get(key.removesuffix(last_suffix) + next_suffix)
        try:
            return not (next_text and self.parse_date(str(next_text)) == today)
        except (ValueError, OverflowError, TypeError):
            return True

    def __call__(self, rows: Any, source: "BaseSource | None" = None) -> "Any":
        row = _single_row(rows, _row_key(self.row_key, source))

        for key, value in row.items():
            if not value:
                continue
            match = self.key_pattern.match(key)
            if not match:
                continue
            if not self._use_last_date(key, row):
                continue
            if self.key_filter is not None and not self.key_filter(key, row):
                continue
            label = match.group(1)
            if self.split_label:
                label = re.sub(r"(?<!^)(?=[A-Z])", " ", label).strip()
            try:
                parsed = self.parse_date(str(value))
            except (ValueError, TypeError):
                continue
            if parsed.year < self.min_year:
                continue
            yield parsed, label


class AchieveFormsMultiLookupRowsParser(Parser[Any]):
    """Unwrap rows from EVERY response of a ``collect_all=True`` retriever.

    Some councils need one independent runLookup call per bin type (no shared
    token/context between them) rather than a single call or a token-passing
    chain -- wire the retriever with ``AchieveFormsRetriever(collect_all=True,
    steps=[LookupStep(..., label=..., date_field=...), ...])`` so ``retrieve``
    returns the list of raw responses, one per step, in step order. This
    parser zips that list back up with ``source.retrieve.steps`` (the
    authoritative record of which step produced which response) and yields
    ``(date, label)`` tuples straight from each step's own row/date field, no
    further preprocessing needed::

        retrieve = AchieveFormsRetriever(
            hostname=HOSTNAME,
            collect_all=True,
            steps=[
                LookupStep(id1, form_values=..., label="Household Waste", date_field="DWDate"),
                LookupStep(id2, form_values=..., label="Recycling", date_field="MDRDate"),
            ],
        )
        parse = AchieveFormsMultiLookupRowsParser()
        transform = RowTransformer(parse_date=date_parsers.for_format("%d/%m/%Y"), type_value_map={...})

    A step whose lookup found nothing (e.g. an unsubscribed service) returns
    an empty ``rows_data`` ( ``{}`` or ``[]``); it simply contributes no rows.
    """

    def __call__(self, raw: "list[dict]", source: "BaseSource | None" = None) -> Any:
        steps = getattr(getattr(source, "retrieve", None), "steps", None) or []
        for response, step in zip(raw, steps, strict=False):
            if not isinstance(response, dict):
                continue
            if response.get("result") == "logout":
                response_shape.expect(
                    False,
                    source_name=response_shape.source_name(source),
                    detail="AchieveForms session was rejected (logout)",
                    raw=response,
                )
            rows = (
                response.get("integration", {}).get("transformed", {}).get("rows_data")
            )
            values = (
                rows.values()
                if isinstance(rows, dict)
                else rows
                if isinstance(rows, list)
                else []
            )
            date_field = getattr(step, "date_field", None)
            label = getattr(step, "label", None)
            for row in values:
                if not isinstance(row, dict) or not date_field:
                    continue
                date_str = row.get(date_field)
                if not date_str:
                    continue
                yield date_str, label
