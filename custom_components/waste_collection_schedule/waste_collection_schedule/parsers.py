"""Standard response parsers for waste collection sources.

Each parser is a typed callable class that integrates with the
retrieve → parse → transform pipeline in BaseSource. A parser turns a raw
HTTP response into an iterable of records (the shape depends on the parser).

Simple parsers (instantiate and assign):

    parse = parsers.JsonParser()    # response.json() — list or dict of records
    parse = parsers.IcsParser()     # list of (date, summary) tuples

Configurable parsers (pass arguments to the constructor):

    parse = parsers.JsonParser("collections")  # response.json()["collections"]
    parse = parsers.HtmlParser("tr", skip=1)    # <tr> elements, header skipped
    parse = parsers.DateListParser("cal", label="Blaue Tonne")  # flat date array
"""

import datetime
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from typing import (
    TYPE_CHECKING,
    Any,
    NamedTuple,
    Protocol,
    TypeVar,
    cast,
)

from bs4 import BeautifulSoup, Tag

from waste_collection_schedule import response_shape
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    import requests
    from curl_cffi import requests as _cffi_requests

    from waste_collection_schedule.base_source import BaseSource

    type Response = "requests.Response | _cffi_requests.Response"
else:
    Response = object

_LOGGER = logging.getLogger(__name__)

T = TypeVar("T", covariant=True)


def _expect_min_events(
    events: list, minimum: int | None, raw: str, source: Any
) -> None:
    """Shared shape check for the ICS parsers: at least ``minimum`` events.

    Fewer events (e.g. the provider returned an HTML error page) logs the
    response and raises ``ResponseShapeError``.
    """
    if minimum is None:
        return
    response_shape.expect(
        len(events) >= minimum,
        source_name=response_shape.source_name(source),
        detail=f"expected at least {minimum} ICS events, got {len(events)}",
        raw=raw,
    )


class Parser(Protocol[T]):
    """A callable that converts raw retrieved data into records of type T.

    Receives the raw output of ``retrieve`` (an HTTP response, or a lazy
    iterable of responses for paginated sources) and the ``source`` instance,
    so a parser can read ``source.params`` or use ``source.session`` to fetch
    supplementary data while parsing.
    """

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> T: ...


class EachResponse(Parser["list[Any]"]):
    """Apply an inner parser to every response of a multi-response retrieve.

    ``retrieve`` may hand back an iterable of responses rather than one: a
    provider that publishes a separate calendar file per year (see
    :class:`~waste_collection_schedule.retrievers.YearlyRetriever`), or a
    paginated API. Each response parses exactly as a single one would, so this
    maps the inner parser over them and concatenates the records, leaving the
    rest of the pipeline seeing one flat list and the source needing no
    ``parse`` of its own::

        retrieve = retrievers.YearlyRetriever(fetch=_calendar_for_year)
        parse = parsers.EachResponse(parsers.IcsParser())

    A single response is passed straight through to the inner parser, so a
    retriever that returns one response in some configurations and several in
    others needs no special casing. Records are concatenated in the order the
    retriever produced the responses.

    Note that a per-response shape check (an ``IcsParser(min_events=...)``, say)
    then applies to *each* response individually, which is usually what you
    want: a year that came back empty is caught rather than masked by a healthy
    neighbouring year.

    Args:
        parser: the inner parser, applied to each response.
        skip_failures: keep going when one response does not parse, instead of
            failing the whole fetch. For a provider publishing one file per
            year, where next year's file is empty or absent for a while after
            the turnover and the current year's is perfectly good. Off by
            default, because a response that will not parse is normally the
            provider changing shape, which should be heard about rather than
            silently half-swallowed.
        skip_failures_from: skip a response that does not parse only from
            this position (zero-based) on, the earlier ones still failing the
            fetch. For a ``YearlyRetriever`` whose provider answers a year it
            has not published with an error page rather than an error status
            (``skip_failures_from=1``): next year's calendar is optional, this
            year's is not.
        then: optional preprocessor applied to each response's parsed records
            on their own, before they are concatenated. For a document whose
            records only make sense within it: one PDF per year whose year is
            printed once in its heading, read by a ``PdfMonthRows`` or a
            ``TextGroupedDates``, cannot be joined with next year's first::

                parse = parsers.EachResponse(
                    parsers.PdfTextParser(min_chars=200),
                    then=preprocessors.TextGroupedDates(...),
                )
    """

    def __init__(
        self,
        parser: Parser,
        *,
        skip_failures: bool = False,
        skip_failures_from: "int | None" = None,
        then: "Callable[..., Iterable[Any]] | None" = None,
    ):
        self.parser = parser
        self.skip_failures = skip_failures
        self.skip_failures_from = skip_failures_from
        self.then = then

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[Any]":
        responses = [response] if hasattr(response, "status_code") else response  # type: ignore[list-item]
        records: list[Any] = []
        for index, item in enumerate(cast("Iterable[Response]", responses)):
            try:
                parsed = self.parser(item, source)
                records.extend(
                    self.then(parsed, source) if self.then is not None else parsed
                )
            except Exception as error:
                if not self.skip_failures and (
                    self.skip_failures_from is None or index < self.skip_failures_from
                ):
                    raise
                _LOGGER.debug(
                    "EachResponse: skipping a response that failed: %s", error
                )
        return records


class FirstNonEmptyBranch(Parser["list[Any]"]):
    """Parse a fallback retriever's branches, keeping the first that has records.

    The consumer half of
    :class:`~waste_collection_schedule.retrievers.FallbackRetriever`. Where
    :class:`EachResponse` maps one parser over every response and concatenates
    the lot, this maps a *different* parser over each branch — the branches are
    alternative feeds for the same schedule, not parts of one — and stops at the
    first that yielded anything::

        retrieve = retrievers.FallbackRetriever(
            retrievers.Branch("ics", retrievers.follow_link(r"\\.ics$")),
            retrievers.Branch("page", retrievers.reuse_prepared),
            prepare=_collection_page,
        )
        parse = parsers.FirstNonEmptyBranch(
            {"ics": parsers.IcsParser(), "page": parsers.HtmlLabelledDates(...)}
        )

    Branches are pulled one at a time, so the second feed is only requested when
    the first produced nothing — which is the point of having a fallback rather
    than fetching both.

    A branch has not worked out when its fetch raised, when its parser raised,
    or when it parsed to no records: the three ways a provider says "not here"
    (an outage, an error page where a calendar was expected, and a 200 carrying
    nothing). Earlier failures are logged and dropped. The last branch attempted
    has the last word, so its error surfaces to the user, and its empty result
    reaches ``RAISE_ON_EMPTY``, rather than the user being told about a feed
    they did not configure.

    Args:
        branches: ``{branch label: parser}``. The order tried is the
            retriever's, not this mapping's. A branch whose label is missing
            here is a configuration error and raises.
    """

    def __init__(self, branches: "Mapping[Any, Parser]"):
        self.branches = dict(branches)

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[Any]":
        records: list[Any] = []
        error: Exception | None = None
        attempted = False
        for attempt in cast("Iterable[Any]", response):
            attempted = True
            records, error = [], attempt.error
            if error is None:
                if attempt.label not in self.branches:
                    raise ValueError(
                        f"FirstNonEmptyBranch has no parser for branch "
                        f"{attempt.label!r} (known: {sorted(map(str, self.branches))})"
                    )
                try:
                    records = list(self.branches[attempt.label](attempt.raw, source))
                except Exception as failure:
                    error = failure
            if records:
                return records
            _LOGGER.debug(
                "FirstNonEmptyBranch: branch %r yielded nothing (%s)",
                attempt.label,
                error or "no records",
            )
        if not attempted:
            raise ValueError("FirstNonEmptyBranch: no branch was applicable")
        if error is not None:
            raise error
        return records


class ByBodyPrefix(Parser["list[Any]"]):
    """Choose the parser by what the response body starts with.

    For the provider that answers *one* configured endpoint with more than one
    document format, so which parser applies is a property of the response
    rather than of the source's configuration. The usual case is a provider that
    replaced a deprecated calendar export with a differently-shaped one and
    still serves both, each behind its own URL, under one source::

        parse = parsers.ByBodyPrefix(
            {"BEGIN:VCALENDAR": IcsFeedsParser(parsers.IcsParser())},
            default=parsers.XmlDateListParser("Entry", "Date", "Type"),
        )

    Where :class:`FirstNonEmptyBranch` picks between branches a *retriever*
    fetched, this picks between formats one response could be in: nothing is
    fetched twice and no branch is attempted speculatively.

    Prefixes are tested in the order given, against the body with leading
    whitespace stripped, and the first that matches wins. Reach for it only for
    a document type whose opening bytes genuinely identify it
    (``BEGIN:VCALENDAR`` for iCalendar, ``%PDF-`` for PDF); for anything subtler
    the provider is telling you the format some other way.

    Args:
        branches: ``{body prefix: parser}``, tested in order.
        default: the parser used when no prefix matched.
    """

    def __init__(self, branches: "Mapping[str, Parser]", default: Parser):
        self.branches = dict(branches)
        self.default = default

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[Any]":
        text = response.text.lstrip()
        for prefix, parser in self.branches.items():
            if text.startswith(prefix):
                return list(parser(response, source))
        return list(self.default(response, source))


class XmlDateListParser(Parser["list[tuple[datetime.date, str]]"]):
    """Walk a flat XML appointment list into (date, waste type) pairs.

    The XML counterpart of :class:`DateListParser`, for the small provider
    exports shaped as a flat list of appointment elements, each carrying its own
    date and waste type in child elements and nothing else::

        <AppointmentEntry>
          <Datum>2026-02-10T00:00:00</Datum>
          <WasteType>Restmüll</WasteType>
        </AppointmentEntry>

    Pairs with
    :class:`~waste_collection_schedule.transformers.ICSTransformer`, which takes
    exactly these ``(date, label)`` tuples and resolves the label through the
    shared multilingual vocabulary::

        parse = parsers.XmlDateListParser("AppointmentEntry", "Datum", "WasteType")
        transform = ICSTransformer()

    Dates are read with ``datetime.fromisoformat``, so an ISO 8601 date or
    date-time both work and any time part is discarded. An element missing
    either child is a changed feed rather than a missing collection, and raises.

    Args:
        item: tag name of each appointment element.
        date_tag: child element holding the date.
        type_tag: child element holding the waste type.
    """

    def __init__(self, item: str, date_tag: str, type_tag: str):
        self.item = item
        self.date_tag = date_tag
        self.type_tag = type_tag

    @staticmethod
    def _element_text(element: Any) -> str:
        return "".join(
            node.nodeValue
            for node in element.childNodes
            if node.nodeType == node.TEXT_NODE
        )

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        from xml.dom.minidom import parseString

        doc = parseString(response.text)  # nosec B318
        entries = []
        for appointment in doc.getElementsByTagName(self.item):
            date_str = self._element_text(
                appointment.getElementsByTagName(self.date_tag)[0]
            )
            waste_type = self._element_text(
                appointment.getElementsByTagName(self.type_tag)[0]
            )
            entries.append(
                (datetime.datetime.fromisoformat(date_str).date(), waste_type)
            )
        return entries


class LabelledSections(Parser["list[tuple[Any, Any]]"]):
    """Split a JSON object into ``(label, section)`` records, one per named field.

    For an API that answers with one object per collection round, keyed by field
    name, rather than with a list of events::

        {"trash": {...}, "recycling": {...}, "bulkyWaste": {...}}

    Each named field becomes one record carrying the round's label and that
    round's whole object. That is the same ``(label, payload)`` shape
    :class:`~waste_collection_schedule.service.ArcGis.ArcGisMultiFeatureParser`
    produces for a layer per round, so one preprocessor and one transformer read
    both. Reach for it when the round's dates sit inside a nested structure a
    flat parser cannot express, and pair it with
    :class:`~waste_collection_schedule.preprocessors.RecurrenceExpander`, whose
    ``describe`` callable is where reading a base date and cadence out of a
    provider's own layout belongs. When each field simply holds an array of
    dates, :class:`KeyedDateListsParser` is the simpler fit.

    Records come out in ``sections`` order. A field the payload omits, or whose
    value is null, contributes nothing, and a payload that is not an object at
    all yields no records rather than raising, so a fallback branch can take
    over.

    Args:
        sections: ``{json field: label}``, or an iterable of field names used as
            their own labels.
        keys: optional path drilled into before the sections are read, exactly
            as :class:`JsonParser` does.
        argument: the ``source.params`` field the payload was fetched by, blamed
            when none of the sections were present. An index keyed by a
            user-supplied id that came back with nothing in it is a wrong id,
            not an empty schedule, and saying so names the field the HA UI
            should highlight. This is the same pair
            :class:`~waste_collection_schedule.service.ArcGis.ArcGisMultiFeatureParser`
            takes, and it composes with
            :class:`FirstNonEmptyBranch` the same way: the raise only reaches
            the user if this was the last branch tried, so an earlier feed
            still falls through to a later one. Leave unset to return no
            records instead.
        hint: guidance shown with that error.
    """

    def __init__(
        self,
        sections: "Mapping[str, Any] | Iterable[str]",
        *keys: str,
        argument: "str | None" = None,
        hint: str = "",
    ):
        self.sections: dict[str, Any] = (
            dict(sections)
            if isinstance(sections, Mapping)
            else {name: name for name in sections}
        )
        self.keys = keys
        self.argument = argument
        self.hint = hint

    def _blame(self, source: "BaseSource | None") -> None:
        argument = str(self.argument)
        value = source.params.get(argument) if source is not None else None
        raise SourceArgumentNotFound(argument, value, self.hint)

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[Any, Any]]":
        response.raise_for_status()
        data = response.json()
        try:
            for key in self.keys:
                data = data[key]
        except (KeyError, IndexError, TypeError):
            data = None
        if not isinstance(data, dict):
            if self.argument is not None:
                self._blame(source)
            return []
        records = [
            (label, data[field])
            for field, label in self.sections.items()
            if data.get(field) is not None
        ]
        if not records and self.argument is not None:
            self._blame(source)
        return records


class ArgumentGuard(Parser[Any]):
    """Reject a response that is not the expected feed, blaming the argument.

    Plenty of providers answer an unknown lookup key with HTTP 200 and an
    ordinary web page rather than an error. The pipeline then parses nothing and
    the user is told they have no collections, when in truth their town or street
    was misspelt. This wraps the real parser in the cheap marker check that tells
    the two apart, and raises the argument error the HA UI knows how to present,
    listing the valid values when the source can find them::

        parse = parsers.ArgumentGuard(
            parsers.IcsEventsParser(min_events=1),
            argument="city",
            contains="BEGIN:VCALENDAR",
            suggestions=retrievers.Suggestions(WEBAPP_URL, pick=_linked_cities),
            hint="spell the city exactly as in the links on the web-app page",
        )

    Args:
        parser: the inner parser, applied once the response passes the check.
        argument: the config param blamed for the mismatch.
        contains: text that every valid response carries.
        matches: alternative to ``contains`` for a check a fixed string cannot
            express, e.g. a postcode compared ignoring case and spacing:
            ``callable(response, source) -> bool``, True for a valid response.
        suggestions: optional ``callable(source) -> Iterable[str]`` returning the
            valid values, usually read off the provider's own index page. It runs
            only on the failure path, so a healthy fetch pays nothing for it. If
            it fails in turn, the plainer ``hint`` error is raised instead, so a
            second outage cannot hide the first error.
        hint: guidance shown when no suggestions are available.
    """

    def __init__(
        self,
        parser: Parser,
        *,
        argument: str,
        contains: "str | None" = None,
        matches: "Callable[[Response, BaseSource | None], bool] | None" = None,
        suggestions: "Callable[[BaseSource | None], Iterable[str]] | None" = None,
        hint: str = "",
    ):
        if (contains is None) == (matches is None):
            raise ValueError("ArgumentGuard needs exactly one of contains/matches")
        self.parser = parser
        self.argument = argument
        self.contains = contains
        self.matches = matches
        self.suggestions = suggestions
        self.hint = hint

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> Any:
        if self.matches is not None:
            valid = self.matches(response, source)
        else:
            valid = self.contains in response.text  # type: ignore[operator]
        if not valid:
            self._reject(source)
        return self.parser(response, source)

    def _reject(self, source: "BaseSource | None") -> None:
        value = source.params.get(self.argument) if source is not None else None
        if self.suggestions is not None:
            try:
                options = list(self.suggestions(source))
            except Exception as e:
                raise SourceArgumentNotFound(self.argument, value, self.hint) from e
            raise SourceArgumentNotFoundWithSuggestions(self.argument, value, options)
        raise SourceArgumentNotFound(self.argument, value, self.hint)


def _json(response: Response) -> Any:
    """The response's JSON, tolerating a leading UTF-8 byte-order mark, which
    some IIS/.NET endpoints prepend and ``response.json()`` rejects."""
    try:
        return response.json()
    except ValueError:
        import json

        content = getattr(response, "content", None)
        if not isinstance(content, bytes) or not content.startswith(b"\xef\xbb\xbf"):
            raise
        return json.loads(content.decode("utf-8-sig"))


class JsonParser(Parser[Any]):
    """Parse response as JSON, optionally drilling into a nested key path.

    With no arguments, returns the top-level parsed value::

        parse = parsers.JsonParser()          # response.json()

    With one or more keys, walks the parsed value before returning::

        parse = parsers.JsonParser("collections")     # response.json()["collections"]
        parse = parsers.JsonParser("data", "items")   # response.json()["data"]["items"]
        parse = parsers.JsonParser(0)                 # response.json()[0]

    If the response is already a list at the top level, omit keys entirely.

    Pass ``shape`` (a ``TypedDict`` / ``list[...]`` / etc.) to validate the
    drilled-into value against the source's declared response shape. A mismatch
    logs the response and raises ``ResponseShapeError`` (the provider changed
    its API), instead of failing obscurely deeper in the pipeline::

        parse = parsers.JsonParser("collections", shape=list[CollectionRecord])
    """

    def __init__(
        self,
        *keys: "str | int",
        shape: Any = None,
        raise_for_status: bool = False,
        expected_values: Mapping[str, Any] | None = None,
    ):
        self.keys = keys
        self.shape = shape
        self.raise_for_status = raise_for_status
        self.expected_values = expected_values

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> Any:
        if self.raise_for_status:
            response.raise_for_status()
        data = _json(response)
        if self.expected_values is not None:
            for field, expected in self.expected_values.items():
                actual = data.get(field) if isinstance(data, Mapping) else None
                if actual != expected:
                    raise ValueError(
                        f"API advised error: expected {field}={expected!r}, got {actual!r}"
                    )
        for key in self.keys:
            # An int indexes a list; an empty (or null) reply at that step is an
            # empty result, not an error, so a lookup that matched nothing
            # reaches RAISE_ON_EMPTY instead of an IndexError.
            if isinstance(key, int) and (
                data is None or (isinstance(data, list) and not data)
            ):
                return []
            # ``response.json()`` can be either a mapping or a sequence, so
            # the JSON library's statically inferred type cannot represent
            # both string and integer keys here.
            data = cast(Any, data)[key]
        if self.shape is not None:
            data = response_shape.validate(
                data, self.shape, source_name=response_shape.source_name(source)
            )
        return data


class JsonLookupJoin(Parser["list[dict[str, Any]]"]):
    """Join JSON records to a reference list the same retrieve fetched first.

    For an API that returns its calendar as bare ids (``{"afvalstroom_id": 4,
    "ophaaldatum": "2026-01-14"}``) and the names of those ids from a second
    endpoint. ``retrieve`` returns the reference response first and the record
    responses after it (see :class:`~waste_collection_schedule.retrievers.FanOutRetriever`)::

        parse = parsers.JsonLookupJoin(
            key="afvalstroom_id", reference_key="id", value_key="title", into="title"
        )

    Each record comes back as a copy with ``into`` set to the referenced
    ``value_key``. A record whose id the reference does not list gets
    ``default`` (or is dropped when that is ``None``).

    Args:
        key: the record field holding the reference id.
        reference_key: the reference field holding the id (default ``"id"``).
        value_key: the reference field to copy onto the record.
        into: the field to set on the record.
        default: ``into`` for an unlisted id; ``None`` drops such records.
    """

    def __init__(
        self,
        *,
        key: str,
        value_key: str,
        into: str,
        reference_key: str = "id",
        default: str | None = None,
    ):
        self.key = key
        self.value_key = value_key
        self.into = into
        self.reference_key = reference_key
        self.default = default

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[dict[str, Any]]":
        responses = list(cast(Any, response))
        reference = {
            item[self.reference_key]: item[self.value_key]
            for item in _json(responses[0])
        }
        records: list[dict[str, Any]] = []
        for item in responses[1:]:
            for record in _json(item):
                value = reference.get(record[self.key], self.default)
                if value is not None:
                    records.append({**record, self.into: value})
        return records


def eval_json(response: Response) -> Any:
    """The JSON a response wraps in a JavaScript ``eval(...)`` call.

    Some older endpoints answer ``eval({"dane": [...],})`` rather than plain
    JSON, with trailing commas a strict parser rejects. This unwraps the call
    and drops those commas outside string values; it is the reading half of
    :class:`EvalJsonParser`, exported so a ``Lookup`` ``pick`` can read the
    same wrapped reply.
    """
    import json

    match = re.search(r"eval\((.*)\)", response.text, re.DOTALL)
    if match is None:
        raise ValueError("response is not a JavaScript eval(...) wrapper")
    body = match.group(1).strip()
    # Drop a comma before ``]`` or ``}`` only when it is outside a string, so
    # a value such as "a, ]b" keeps its comma.
    body = re.sub(
        r'"(?:\\.|[^"\\])*"|,\s*(?=[\]}])',
        lambda m: m.group(0) if m.group(0).startswith('"') else "",
        body,
    )
    return json.loads(body)


class EvalJsonParser(Parser[Any]):
    """Parse a response whose JSON is wrapped in ``eval(...)``, drilling into keys.

    Like :class:`JsonParser`, for endpoints that answer ``eval({...})``::

        parse = parsers.EvalJsonParser("dane")   # eval_json(response)["dane"]
    """

    def __init__(self, *keys: "str | int"):
        self.keys = keys

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> Any:
        data = eval_json(response)
        for key in self.keys:
            data = cast(Any, data)[key]
        return data


class JsVarParser(Parser[Any]):
    """Read the JSON literals a page assigns to JavaScript variables.

    For a server-rendered page that ships its data as inline script rather than
    from an API, e.g. ``var tblStrassen = [{"StrassenId": "3011", ...}];``.
    Each named variable's first ``var``/``let``/``const`` assignment is located
    and the literal after ``=`` is decoded with ``json`` (so it must be strict
    JSON: double quotes, no trailing commas). The literal is decoded rather
    than matched up to the next ``];``, so a string containing ``];`` cannot
    cut it short::

        parse = parsers.JsVarParser("events")              # the decoded value
        parse = parsers.JsVarParser("tblStrassen", "tblTermine")
        # -> {"tblStrassen": [...], "tblTermine": [...]}

    One name returns its value; several return a ``{name: value}`` dict. A
    variable that is missing or not a JSON literal means the page changed: the
    response is logged and ``ResponseShapeError`` is raised.

    ``json_parse=True`` reads the other common shipping form, a JSON *string*
    handed to ``JSON.parse`` (``events: JSON.parse(`[{"start": ...}]`)``, as a
    property of a config object or an assignment), by the same name rules.
    """

    def __init__(self, *names: str, json_parse: bool = False):
        if not names:
            raise ValueError("JsVarParser needs at least one variable name")
        self.names = names
        self.json_parse = json_parse

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> Any:
        import json

        text = response.text
        decoder = json.JSONDecoder()
        source_name = response_shape.source_name(source)
        values: dict[str, Any] = {}
        for name in self.names:
            if self.json_parse:
                literal = re.search(
                    rf"\b{re.escape(name)}\s*[:=]\s*JSON\.parse\(\s*([`'\"])(.*?)(?<!\\)\1",
                    text,
                    re.DOTALL,
                )
                try:
                    if literal is None:
                        raise ValueError
                    values[name] = json.loads(literal.group(2))
                except ValueError:
                    response_shape.expect(
                        False,
                        source_name=source_name,
                        detail=f"JSON.parse literal {name!r} not found or not JSON",
                        raw=text[:500],
                    )
                continue
            match = re.search(rf"\b(?:var|let|const)\s+{re.escape(name)}\s*=\s*", text)
            if match is None:
                response_shape.expect(
                    False,
                    source_name=source_name,
                    detail=f"JavaScript variable {name!r} not found",
                    raw=text[:500],
                )
                continue  # not reached: expect() raised
            try:
                values[name], _ = decoder.raw_decode(text, match.end())
            except ValueError:
                response_shape.expect(
                    False,
                    source_name=source_name,
                    detail=f"JavaScript variable {name!r} is not a JSON literal",
                    raw=text[match.start() : match.start() + 500],
                )
        if len(self.names) == 1:
            return values[self.names[0]]
        return values


class JsObjectParser(Parser["dict[str, Any]"]):
    """Read captured JavaScript object literals without executing code.

    Each named regex captures an object in group 1. The supported JSON subset
    additionally accepts unquoted object keys and ``new Date(year, month, day)``
    constructors (JavaScript's zero-based month), returned as ISO dates.
    Quoted strings are left untouched; other JavaScript expressions fail JSON
    decoding rather than being evaluated.
    """

    _TOKENS = re.compile(
        r'(?P<string>"(?:\\.|[^"\\])*")'
        r"|new Date\(\s*(?P<year>\d{4})\s*,\s*(?P<month>\d{1,2})\s*,\s*(?P<day>\d{1,2})\s*\)"
        r"|(?P<key>[A-Za-z_$][\w$]*)(?=\s*:)"
    )

    def __init__(self, patterns: Mapping[str, str]):
        self.patterns = {
            name: re.compile(pattern, re.DOTALL) for name, pattern in patterns.items()
        }

    @staticmethod
    def _token(match: re.Match[str]) -> str:
        import json

        if match.group("string") is not None:
            return match.group(0)
        if match.group("key") is not None:
            return json.dumps(match.group("key"))
        day = datetime.date(
            int(match.group("year")),
            int(match.group("month")) + 1,
            int(match.group("day")),
        )
        return json.dumps(day.isoformat())

    def __call__(
        self, response: Any, source: "BaseSource | None" = None
    ) -> dict[str, Any]:
        import json

        result: dict[str, Any] = {}
        for name, pattern in self.patterns.items():
            match = pattern.search(response.text)
            if match is None:
                raise ValueError(f"JavaScript object {name!r} not found")
            result[name] = json.loads(self._TOKENS.sub(self._token, match.group(1)))
        return result


class NamedResponses(Parser["list[dict[str, Any]]"]):
    """Parse ordered responses with distinct parsers into one named record.

    Pair with ``FanOutRetriever(include_prepared=True)`` when a calendar needs
    both reference data and an address response in a different format.
    """

    def __init__(self, parsers: Mapping[str, Parser]):
        self.parsers = dict(parsers)

    def __call__(
        self, response: Any, source: "BaseSource | None" = None
    ) -> list[dict[str, Any]]:
        responses = list(response)
        if len(responses) != len(self.parsers):
            raise ValueError("Unexpected number of responses for named parsers")
        return [
            {
                name: parser(raw, source)
                for (name, parser), raw in zip(
                    self.parsers.items(), responses, strict=True
                )
            }
        ]


class RoutedResponses(Parser["list[Any]"]):
    """Parse each response with the parser its format calls for, concatenated.

    For a fan-out whose responses are not all one format and not a fixed set
    either: a municipality's ICS feeds (one per published year) plus, only when
    the user asked for that stream, a contractor's PDF calendar. ``EachResponse``
    maps one parser over every response and :class:`NamedResponses` needs a
    known count in a known order; this asks ``route`` which parser each
    response needs::

        parse = parsers.RoutedResponses(
            route=lambda response: "pdf" if parsers.is_pdf(response) else "ics",
            parsers={
                "ics": parsers.IcsParser(),
                "pdf": parsers.EachResponse(
                    parsers.PdfTableParser(), then=preprocessors.PdfMonthColumns(...)
                ),
            },
        )

    Records are concatenated in the order the retriever produced the responses,
    so a following preprocessor sees one flat list as usual.

    Args:
        route: ``callable(response) -> name``, a key of ``parsers``. Reads the
            response (its content type, URL or first bytes) and issues nothing.
        parsers: ``{name: parser}``. A route naming no parser raises, so a new
            kind of response is heard about rather than silently dropped.
    """

    def __init__(
        self,
        *,
        route: "Callable[[Response], str]",
        parsers: Mapping[str, Parser],
    ):
        self.route = route
        self.parsers = dict(parsers)

    def __call__(
        self, response: Any, source: "BaseSource | None" = None
    ) -> "list[Any]":
        responses = [response] if hasattr(response, "status_code") else response
        records: list[Any] = []
        for item in responses:
            name = self.route(item)
            if name not in self.parsers:
                raise ValueError(f"No parser for response routed to {name!r}")
            records.extend(self.parsers[name](item, source))
        return records


def is_pdf(response: "Response") -> bool:
    """True when the response body is a PDF document (by its ``%PDF-`` header)."""
    return bytes(response.content[:5]) == b"%PDF-"  # type: ignore[attr-defined]


class DateListParser(Parser["list[tuple[str, str]]"]):
    """Parse a JSON payload that is a flat array of date strings.

    For a single-stream provider: the response carries dates only, with no waste
    type field, because the whole feed is one collection round (e.g. a "blue
    bin" only service)::

        {"cal": ["2026-01-13", "2026-02-10", ...]}

    ``keys`` drills into the payload exactly as :class:`JsonParser` does, then
    each remaining date is paired with the fixed ``label`` so the shared
    :class:`~waste_collection_schedule.transformers.RowTransformer` can map that
    label to a canonical WasteType. That keeps the round's name in the source's
    ``type_value_map`` where every other source declares it, instead of hiding a
    hardcoded WasteType inside a ``classify()``::

        parse = parsers.DateListParser("cal", label="Blaue Tonne")
        transform = RowTransformer(type_value_map={"Blaue Tonne": RECYCLABLES})

    Args:
        keys: Optional key path to the array (omit if the payload is the array).
        label: The round's raw label, attached to every date. The transformer
            maps it, so use the provider's own wording.
        drop_values: Placeholder entries to discard before pairing. A fixed-size
            array padded with a filler date is common in PHP-backed feeds, which
            spell "no date" as the SQL zero date ``"0000-00-00"``; without this
            the filler reaches the transformer and fails to parse::

                parse = parsers.DateListParser(
                    "cal", label="Blaue Tonne", drop_values=("0000-00-00",)
                )
    """

    def __init__(
        self,
        *keys: str,
        label: str,
        drop_values: Iterable[str] = (),
    ):
        self.keys = keys
        self.label = label
        self.drop_values = frozenset(drop_values)

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[str, str]]":
        data = response.json()
        for key in self.keys:
            data = data[key]
        return [(value, self.label) for value in data if value not in self.drop_values]


class KeyedDateListsParser(Parser["list[tuple[Any, str]]"]):
    """Parse a payload holding one array of dates per round, keyed by field name.

    The multi-round sibling of :class:`DateListParser`. Instead of one flat
    array for a single-stream provider, the payload carries a field per round,
    each holding that round's dates and nothing else to say which round it is::

        [{"allBinDays": ["01-07-2026", ...], "allRecycleDays": [...], ...}]

    ``keys`` drills to the object holding those fields exactly as
    :class:`JsonParser` does, except that an index into a list is written as an
    int. Each listed field's dates are then paired with the field's own name, so
    the round's name stays in the transformer's ``type_value_map`` where every
    other source declares it, rather than being hardcoded in a ``classify()``::

        parse = parsers.KeyedDateListsParser(0, fields=_TYPE_MAP)
        transform = RowTransformer(
            parse_date=date_parsers.for_format("%d-%m-%Y"),
            type_value_map=_TYPE_MAP,
        )

    Rows come out grouped by field, in ``fields`` order. A field the payload
    omits contributes nothing, and a key path that does not resolve (the
    provider answered a bad lookup with an empty list) yields no rows at all, so
    pair this with ``RAISE_ON_EMPTY`` on an address/lookup source.

    Args:
        keys: optional path to the object carrying the arrays.
        fields: the field names to read, one per round. Pass the transformer's
            ``type_value_map`` directly; its keys are exactly that set.
        from_element: optional CSS selector of an HTML element (typically
            ``script[type="application/json"]``) whose text holds the JSON,
            for a server-rendered page that ships its data inline. The first
            match is read; a page without one yields no rows.
    """

    def __init__(
        self,
        *keys: "str | int",
        fields: Iterable[str],
        from_element: "str | None" = None,
    ):
        self.keys = keys
        self.fields = tuple(fields)
        self.from_element = from_element

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[Any, str]]":
        data: Any
        if self.from_element is None:
            data = response.json()
        else:
            import json

            element = BeautifulSoup(response.text, "html.parser").select_one(
                self.from_element
            )
            try:
                data = json.loads(element.get_text()) if element else None
            except ValueError:
                data = None
        try:
            for key in self.keys:
                data = data[key]
        except (KeyError, IndexError, TypeError):
            return []
        if not isinstance(data, dict):
            return []
        return [
            (value, field) for field in self.fields for value in (data.get(field) or [])
        ]


class ParallelListsParser(Parser["list[tuple[datetime.date, str]]"]):
    """Pair a list of ISO dates with the list of labels beside it.

    For a JSON reply that spells a schedule as two parallel arrays, the nth
    label naming the round collected on the nth date::

        {"Datum": ["2026-12-28", "2027-01-12"], "AvfallsTyp": ["Bin 1", "Bin 2"]}

    Args:
        record: ``callable(response, source) -> Mapping`` returning the object
            that holds the two arrays. It reads the response and issues
            nothing. An object without them yields no rows.
        dates: key of the array of ISO 8601 dates.
        labels: key of the array of labels.
    """

    def __init__(
        self,
        record: "Callable[[Response, BaseSource | None], Mapping[str, Any]]",
        *,
        dates: str,
        labels: str,
    ):
        self.record = record
        self.dates = dates
        self.labels = labels

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        data = self.record(response, source)
        return [
            (datetime.date.fromisoformat(day), label)
            for day, label in zip(
                data.get(self.dates) or [], data.get(self.labels) or [], strict=True
            )
        ]


class TextParser(Parser[str]):
    """Return response as plain text.

    Pass ``min_chars`` (a minimum character count) to flag an empty/error
    response (e.g. the provider returned a blank body or a short error page),
    which is logged and raises ``ResponseShapeError`` rather than parsing nothing.
    """

    def __init__(self, min_chars: "int | None" = None):
        self.min_chars = min_chars

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> str:
        text = response.text
        if self.min_chars is not None:
            response_shape.expect(
                len(text.strip()) >= self.min_chars,
                source_name=response_shape.source_name(source),
                detail=f"response text under {self.min_chars} chars (empty/error page?)",
                raw=text[:500],
            )
        return text


class HtmlParser(Parser[list[Tag]]):
    """Parse response as HTML and select elements by CSS selector.

    Use with HtmlTransformer. Selects all elements matching ``selector``
    (CSS selector syntax) and skips the first ``skip`` results (handy for
    stripping header rows)::

        parse = parsers.HtmlParser("tr", skip=1)   # all rows, skip header
        parse = parsers.HtmlParser("ul.bins > li") # list items

    Each element is passed individually to the transformer.

    Args:
        selector: CSS selector string passed to BeautifulSoup.select().
        skip:     Number of leading elements to drop (default 0).
        require:  Optional list of CSS selectors that must each match at least
                  one element — the structural anchors the source depends on.
                  If one is missing (the provider redesigned the page), the
                  response is logged and ``ResponseShapeError`` is raised::

                      parse = parsers.HtmlParser("tr", skip=1, require=["table.bins"])
        from_json_key: When set, the HTML to parse is read from a field of a
                  JSON response instead of ``response.text`` — pass the key (or a
                  path of keys, an int indexing a list) holding the HTML
                  string. This covers the common pattern of an API returning
                  rendered HTML inside JSON, e.g. the
                  OCAPI ``wasteservices`` endpoint many AU councils use::

                      parse = parsers.HtmlParser("article", from_json_key="responseContent")

                  ``response`` may also already be a plain ``dict``/``list``
                  (no ``.json()`` method) rather than an HTTP response object,
                  as returned by a retriever that pre-decodes JSON itself, e.g.
                  ``AchieveFormsRetriever`` -- the path is read straight off it::

                      parse = parsers.HtmlParser(
                          "tr", skip=1,
                          from_json_key=("integration", "transformed", "rows_data", "0", "UpcomingCollections"),
                      )

                  An ``int`` in the path indexes a JSON list. An empty list at
                  that step is an empty result (no elements), not an error, so a
                  lookup that answers ``[]`` for an unknown address reaches
                  ``RAISE_ON_EMPTY`` instead of an ``IndexError``::

                      parse = parsers.HtmlParser("h3", from_json_key=(0, "Results"))
    """

    def __init__(
        self,
        selector: str,
        skip: int = 0,
        require: "list[str] | None" = None,
        from_json_key: "str | tuple[str | int, ...] | None" = None,
    ):
        self.selector = selector
        self.skip = skip
        self.require = require
        self.from_json_key = from_json_key

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> list[Tag]:
        if self.from_json_key is not None:
            # A retriever may already return decoded JSON (a dict/list) rather
            # than an HTTP response object (e.g. AchieveFormsRetriever, whose
            # runLookup call is itself a JSON POST/GET) -- use it directly in
            # that case instead of calling a nonexistent .json().
            data: Any = (
                response if isinstance(response, (dict, list)) else response.json()
            )
            keys = (
                (self.from_json_key,)
                if isinstance(self.from_json_key, str)
                else self.from_json_key
            )
            for key in keys:
                if isinstance(key, int) and not data:
                    return []
                data = data[key]
            markup = str(data)
        else:
            markup = response.text
        soup = BeautifulSoup(markup, "html.parser")
        if self.require:
            name = response_shape.source_name(source)
            for sel in self.require:
                response_shape.expect(
                    bool(soup.select(sel)),
                    source_name=name,
                    detail=f"required element {sel!r} not found",
                    raw=markup,
                )
        return soup.select(self.selector)[self.skip :]


class HtmlLabelledDates(Parser["list[tuple[str, str]]"]):
    """One ``(date, label)`` row per block of a card-style collection page.

    For the "your next collections" preview a council renders as a row of cards
    rather than as a table: each block carries its own round name and its own
    date, so there is no column structure for :class:`HtmlParser` plus
    ``HtmlTransformer`` to walk, and no single element holding the date for
    :class:`HtmlTextParser`. This selects each block, reads the two halves out
    of it, and yields the ordinary ``(date, label)`` row the shared row
    transformers already consume::

        parse = parsers.HtmlLabelledDates(
            "div.collection-details",
            label="span.legend-wrapper",
            date_after="Next Collection",
            date_pattern=r"(\\d{1,2}-\\w{3}-\\d{4})",
        )
        transform = RowTransformer(
            parse_date=date_parsers.for_format("%d-%b-%Y"), type_value_map={...}
        )

    A block missing either half is skipped rather than failing the fetch: a
    provider that renders a blank placeholder card should not take the whole
    schedule down with it (see #6860).

    Args:
        block: CSS selector for each collection block.
        label: CSS selector, within the block, for the round's name.
        date: CSS selector, within the block, for the element holding the date.
            ``":scope"`` reads the block's own text, for a block whose dates
            are its own lines rather than one child's.
        date_after: alternative to ``date`` for a page that captions the date
            instead of classing it: the caption's exact text, whose next
            sibling element holds the date. Blocks commonly caption several
            fields ("Frequency", "Next Collection") with the same class, which
            is exactly when a selector cannot tell them apart.
        date_pattern: regex searched in the date text; group 1 (or the whole
            match, when the pattern has no group) is the date. Use it to drop
            the weekday a provider prefixes ("Fri, 17-Jul-2026"). Text that does
            not match is skipped.
        parse_date: optional ``callable(str) -> datetime.date`` (see
            :mod:`~waste_collection_schedule.date_parsers`) turning the matched
            text into a real date here, rather than leaving that to a
            ``RowTransformer(parse_date=...)`` downstream. Set it when this
            parser is one branch of a
            :class:`FirstNonEmptyBranch` whose other branch already yields
            dates: the branches must agree on their record shape, because one
            transformer reads them both. Text the callable rejects is skipped,
            on the same reasoning as a block missing a half.
        all_labels: read every element ``label`` matches in the block rather
            than the first, one row each, for a page that lists every round
            collected on a date under that date's heading.
        all_dates: read every ``date_pattern`` match in the date element
            rather than the first, one row each, for a block listing several
            dates for its round ("07/10/2026, and then 21/10/2026", a list of
            upcoming dates). Requires ``date_pattern``.
        label_separator: split the label element's text into several labels
            at this separator, one row each, for a cell naming every round
            collected that day as bare text lines (``Recycling<br/>Refuse``).
            The element's text is read with the separator between its parts,
            so ``"<br/>"``-separated lines are split with ``"\n"``.
        from_json_key: read the HTML from this key (or path of keys) of a JSON
            response instead of ``response.text``, as
            :class:`HtmlParser` does.
    """

    def __init__(
        self,
        block: str,
        *,
        label: str,
        date: "str | None" = None,
        date_after: "str | None" = None,
        date_pattern: "str | None" = None,
        parse_date: "Callable[[str], datetime.date] | None" = None,
        all_labels: bool = False,
        label_separator: "str | None" = None,
        all_dates: bool = False,
        from_json_key: "str | tuple[str, ...] | None" = None,
    ):
        if all_dates and date_pattern is None:
            raise ValueError("HtmlLabelledDates all_dates needs a date_pattern")
        if (date is None) == (date_after is None):
            raise ValueError("HtmlLabelledDates needs exactly one of date/date_after")
        self.block = block
        self.label = label
        self.date = date
        self.date_after = date_after
        self.date_pattern = re.compile(date_pattern) if date_pattern else None
        self.parse_date = parse_date
        self.all_labels = all_labels
        self.label_separator = label_separator
        self.all_dates = all_dates
        self.from_json_key = from_json_key

    def _markup(self, response: Any) -> str:
        if self.from_json_key is None:
            return response.text
        data: Any = response if isinstance(response, (dict, list)) else response.json()
        keys = (
            (self.from_json_key,)
            if isinstance(self.from_json_key, str)
            else self.from_json_key
        )
        for key in keys:
            data = data[key]
        return str(data)

    def _labels(self, element: Tag) -> "list[str]":
        found = (
            element.select(self.label)
            if self.all_labels
            else [element.select_one(self.label)]
        )
        if self.label_separator is not None:
            separator = self.label_separator
            return [
                part.strip()
                for tag in found
                if tag is not None
                for part in tag.get_text(separator).split(separator)
                if part.strip()
            ]
        return [
            text
            for text in (tag.get_text(strip=True) for tag in found if tag is not None)
            if text
        ]

    def _date_text(self, element: Tag) -> "str | None":
        # Several dates in one element are read with a space between its
        # parts, so adjacent list items do not run together.
        separator = " " if self.all_dates else ""
        if self.date is not None:
            found = element if self.date == ":scope" else element.select_one(self.date)
            return found.get_text(separator, strip=True) if found is not None else None
        caption = element.find(string=self.date_after)
        holder = caption.parent if caption is not None else None
        if holder is None or not isinstance(holder, Tag):
            return None
        sibling = holder.find_next_sibling()
        if sibling is None or not isinstance(sibling, Tag):
            return None
        return sibling.get_text(separator, strip=True)

    def _date_values(self, text: str) -> "list[Any]":
        """The block's date(s), parsed when ``parse_date`` is set."""
        if self.date_pattern is None:
            texts = [text]
        else:
            matches = (
                list(self.date_pattern.finditer(text))
                if self.all_dates
                else [m for m in [self.date_pattern.search(text)] if m is not None]
            )
            texts = [m.group(1) if m.groups() else m.group(0) for m in matches]
        if self.parse_date is None:
            return list(texts)
        values = []
        for found in texts:
            try:
                values.append(self.parse_date(found))
            except (ValueError, TypeError):
                continue
        return values

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[Any, str]]":
        soup = BeautifulSoup(self._markup(response), "html.parser")
        rows: list[tuple[Any, str]] = []
        for element in soup.select(self.block):
            names = self._labels(element)
            text = self._date_text(element) if names else None
            if not names or not text:
                continue
            for date_value in self._date_values(text):
                rows.extend((date_value, name) for name in names)
        return rows


class HtmlMonthRows(Parser["list[tuple[datetime.date, str]]"]):
    """A table with a month per row and a collection round per column.

    The HTML sibling of
    :class:`~waste_collection_schedule.preprocessors.PdfMonthColumns`. A council
    that publishes its year as one table puts the month in the first column and
    gives each round a column of its own, whose cell lists the days it is
    collected that month::

        | Miesiąc      | Zmieszane  | Papier | Bio      |
        | lipiec 2026  | 3, 17, 31  | 10     | 7, 14, 21|

    Each day number becomes one ``(date, round name)`` row, the round's name
    taken from its column header::

        parse = parsers.HtmlMonthRows(require=("miesiąc", "papier"))
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    The month cell is read with :func:`recurrence.month`, so a month named in
    any supported language resolves, including the inflected forms a date reads
    in. A month cell that names no month is skipped, which is what drops a
    totals or footnote row without having to describe it.

    Args:
        require: header texts (lowercased, matched exactly) that the wanted
            table must all carry. A page usually holds several tables, and the
            schedule is the one whose headers name the rounds. Unset takes the
            first table on the page.
        month_column: index of the month column (default 0). The columns after
            it are the rounds, in order.
        header_row: which row of the ``<thead>`` carries the round names
            (default -1, the last). A two-row header, grouping columns above
            and naming them below, is common.
        separator: regex the day list in a cell is split on (default a comma).
        year: fallback when the month cell names no year (default the current
            year at fetch time).
    """

    def __init__(
        self,
        *,
        require: "Iterable[str] | None" = None,
        month_column: int = 0,
        header_row: int = -1,
        separator: str = ",",
        year: "int | None" = None,
    ):
        self.require = frozenset(require) if require is not None else None
        self.month_column = month_column
        self.header_row = header_row
        self.separator = re.compile(separator)
        self.year = year

    def _table(self, soup: BeautifulSoup) -> "Tag | None":
        for candidate in soup.find_all("table"):
            if self.require is None:
                return candidate
            headers = {
                th.get_text(strip=True).lower() for th in candidate.find_all("th")
            }
            if self.require <= headers:
                return candidate
        return None

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        from waste_collection_schedule import recurrence

        soup = BeautifulSoup(response.text, "html.parser")
        table = self._table(soup)
        if table is None:
            return []

        head = table.find("thead")
        body = table.find("tbody")
        if not isinstance(head, Tag) or not isinstance(body, Tag):
            return []

        header_rows = head.find_all("tr")
        if not header_rows:
            return []
        cells = header_rows[self.header_row].find_all(["th", "td"])
        rounds = [c.get_text(strip=True) for c in cells[self.month_column + 1 :]]

        default_year = self.year or datetime.date.today().year
        rows: list[tuple[datetime.date, str]] = []
        for row in body.find_all("tr"):
            values = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
            if len(values) < 2:
                continue

            parts = values[self.month_column].split()
            if not parts:
                continue
            month = recurrence.month(parts[0])
            if month is None:
                continue
            year = (
                int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else default_year
            )

            for index, name in enumerate(rounds):
                column = self.month_column + 1 + index
                if column >= len(values):
                    continue
                for day in self.separator.split(values[column].replace(" ", "")):
                    if not day.isdigit():
                        continue
                    try:
                        rows.append((datetime.date(year, month, int(day)), name))
                    except ValueError:
                        continue
        return rows


class HtmlColumnDates(Parser["list[tuple[datetime.date, str]]"]):
    """A table with a collection round per column and one date per cell.

    Each header cell names a round and the cells beneath it are that round's
    dates, one per row, so the columns have different lengths and shorter ones
    are padded with empty cells::

        | zmieszane  | papier     | BIO        |
        | 2026-10-15 | 2026-10-15 | 2026-10-16 |
        | 2026-10-19 | 2026-10-19 | 2026-10-23 |

    Every cell holding a date becomes one ``(date, round name)`` row, the round
    named by the column's header. A cell that is empty or not a date is skipped::

        parse = parsers.HtmlColumnDates(from_json_key="wiadomoscRWD")
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    Args:
        parse_date: callable turning a cell's text into a date, raising
            ``ValueError`` for text that is not one (default ISO ``YYYY-MM-DD``).
        require: header texts (matched exactly) that the wanted table must all
            carry. Unset takes the first table on the page.
        from_json_key: read the HTML from this key (or path of keys) of a JSON
            response instead of ``response.text``, as :class:`HtmlParser` does.
    """

    def __init__(
        self,
        *,
        parse_date: Callable[[str], datetime.date] = datetime.date.fromisoformat,
        require: "Iterable[str] | None" = None,
        from_json_key: "str | tuple[str | int, ...] | None" = None,
    ):
        self.parse_date = parse_date
        self.require = frozenset(require) if require is not None else None
        self.from_json_key = from_json_key

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        if self.from_json_key is not None:
            data: Any = (
                response if isinstance(response, (dict, list)) else response.json()
            )
            keys = (
                (self.from_json_key,)
                if isinstance(self.from_json_key, str)
                else self.from_json_key
            )
            for key in keys:
                if isinstance(key, int) and not data:
                    return []
                data = data[key]
            markup = str(data)
        else:
            markup = response.text
        soup = BeautifulSoup(markup, "html.parser")

        table = None
        for candidate in soup.find_all("table"):
            headers = {th.get_text(strip=True) for th in candidate.find_all("th")}
            if self.require is None or self.require <= headers:
                table = candidate
                break
        if table is None:
            return []

        head = table.find("tr")
        if not isinstance(head, Tag):
            return []
        rounds = [c.get_text(strip=True) for c in head.find_all(["th", "td"])]

        rows: list[tuple[datetime.date, str]] = []
        for row in table.find_all("tr")[1:]:
            for name, cell in zip(rounds, row.find_all(["td", "th"]), strict=False):
                text = cell.get_text(strip=True)
                if not text:
                    continue
                try:
                    rows.append((self.parse_date(text), name))
                except ValueError:
                    continue
        return rows


class HtmlMonthColumns(Parser["list[tuple[datetime.date, str]]"]):
    """A table with a month per column and a collection round per row.

    The transpose of :class:`HtmlMonthRows`. A council that publishes its year
    as one grid puts the months across the header and gives each round a row,
    whose cell for a month lists the days it is collected::

        | ITTRE        | JAN     | FEV     | ...
        | Residual     | 12 - 26 | 09 - 23 | ...
        | Organic      |  Every Monday (spanning Feb-Dec)  |

    Every number in a cell is one collection day. A cell with no number but a
    weekday name is a weekly round: it recurs on that weekday over every month
    the cell spans (``colspan`` is honoured, in the header and the body alike).
    A cell naming neither is skipped. Each date becomes one ``(date, round
    name)`` row, the round named by the row's first cell::

        parse = parsers.HtmlMonthColumns()
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    Months and weekdays are read with :func:`recurrence.month` and
    :func:`recurrence.weekday`, so any supported language resolves.

    Args:
        require: header texts (lowercased, matched exactly) that the wanted
            table must all carry. Unset takes the first table on the page.
        year: fallback year (default the current year at fetch time).
        month_attr: name of an attribute on the header cells that carries the
            month and year as ``"M.YYYY"`` (``"data-value"``), for a table
            whose header text is no month name ("Dzień odbioru" repeated).
            Each column then has its own year, so a schedule that crosses a
            year boundary resolves correctly.
    """

    def __init__(
        self,
        *,
        require: "Iterable[str] | None" = None,
        year: "int | None" = None,
        month_attr: "str | None" = None,
    ):
        self.require = frozenset(require) if require is not None else None
        self.year = year
        self.month_attr = month_attr

    def _table(self, soup: BeautifulSoup) -> "Tag | None":
        for candidate in soup.find_all("table"):
            if self.require is None:
                return candidate
            headers = {
                th.get_text(strip=True).lower() for th in candidate.find_all("th")
            }
            if self.require <= headers:
                return candidate
        return None

    @staticmethod
    def _span(cell: Tag) -> int:
        try:
            return max(int(str(cell.get("colspan", "1"))), 1)
        except ValueError:
            return 1

    @staticmethod
    def _month(text: str) -> "int | None":
        """A month name, or an abbreviation of one ("FEV", "SEPT", "AOUT")."""
        from waste_collection_schedule import recurrence

        exact = recurrence.month(text)
        if exact is not None:
            return exact
        key = recurrence._strip_accents(text.strip().lower())
        if len(key) < 3 or not key.isalpha():
            return None
        found = {
            number for name, number in recurrence.MONTHS.items() if name.startswith(key)
        }
        return found.pop() if len(found) == 1 else None

    @staticmethod
    def _weekday(word: str) -> "int | None":
        """A weekday name, singular or with a plural "s" ("lundis")."""
        from waste_collection_schedule import recurrence

        found = recurrence.weekday(word)
        if found is None and word.lower().endswith("s"):
            found = recurrence.weekday(word[:-1])
        return found

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        soup = BeautifulSoup(response.text, "html.parser")
        table = self._table(soup)
        if table is None:
            return []
        header_row = table.find("tr")
        if not isinstance(header_row, Tag):
            return []

        # Column position -> month number, from the first row (colspan aware).
        months: dict[int, int] = {}
        years: dict[int, int] = {}
        position = 0
        for cell in header_row.find_all(["th", "td"]):
            month = self._month(cell.get_text(strip=True))
            column_year = None
            if self.month_attr is not None:
                found = re.fullmatch(
                    r"\s*(\d{1,2})\.(\d{4})\s*", str(cell.get(self.month_attr, ""))
                )
                if found:
                    month, column_year = int(found.group(1)), int(found.group(2))
            if month is not None:
                for offset in range(self._span(cell)):
                    months[position + offset] = month
                    if column_year is not None:
                        years[position + offset] = column_year
            position += self._span(cell)

        year = self.year or datetime.date.today().year
        rows: list[tuple[datetime.date, str]] = []
        for row in table.find_all("tr")[1:]:
            cells = row.find_all(["th", "td"])
            if len(cells) < 2:
                continue
            name = " ".join(cells[0].get_text(" ").split())
            position = self._span(cells[0])
            for cell in cells[1:]:
                span = self._span(cell)
                covered = [
                    months[p] for p in range(position, position + span) if p in months
                ]
                cell_year = years.get(position, year)
                position += span
                if not covered:
                    continue
                text = cell.get_text(" ")
                days = re.findall(r"\b\d{1,2}\b", text)
                if days:
                    for day in days:
                        try:
                            rows.append(
                                (datetime.date(cell_year, covered[0], int(day)), name)
                            )
                        except ValueError:
                            continue
                    continue
                weekday = next(
                    (
                        w
                        for w in (
                            self._weekday(word)
                            for word in re.findall(r"[^\W\d_]+", text)
                        )
                        if w is not None
                    ),
                    None,
                )
                if weekday is None:
                    continue
                current = datetime.date(year, covered[0], 1)
                while current.month <= covered[-1] and current.year == year:
                    if current.weekday() == weekday:
                        rows.append((current, name))
                    current += datetime.timedelta(days=1)
        return rows


class HtmlMonthHeadedRows(Parser["list[tuple[datetime.date, str]]"]):
    """A table with a heading row per month and a row per collection day.

    The other way round from :class:`HtmlMonthRows`: the month is a row of its
    own that spans the table ("October 2026"), and the rows under it give one
    day each, with the weekday, the container and what is collected::

        | October 2026                                          |
        | 15 | Thursday | recycle 24x24 | Recycling                |
        | 22 | Thursday | brown 24x24   | General waste & Recycling |

    Each row becomes one ``(date, label)`` row, or several when the label lists
    more than one round and a ``label_separator`` splits it::

        parse = parsers.HtmlMonthHeadedRows(label_separator="&")
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    The month heading is read with :func:`recurrence.month`, so a month named in
    any supported language resolves. A row before the first heading, or whose
    first cell is not a day number, is skipped.

    Args:
        day_column: index of the cell holding the day of the month (default 0).
        label_column: index of the cell holding what is collected (default
            -1, the last).
        label_separator: split the label at this text, one row each.
        table: CSS selector for the table (default the first ``table``).
        all_tables: read every table the selector matches rather than the
            first, for a page with one table per month. Each table's heading
            sets the month for its own rows.
        day_pattern: regex whose first match in the day cell (group 1, or the
            whole match) is the day number, for a cell that reads
            "Thursday 15 October" rather than "15".
        current_year: a heading naming only the month ("October") falls in the
            current year (a year-less heading is skipped otherwise).
    """

    def __init__(
        self,
        *,
        day_column: int = 0,
        label_column: int = -1,
        label_separator: "str | None" = None,
        table: str = "table",
        all_tables: bool = False,
        day_pattern: "str | None" = None,
        current_year: bool = False,
    ):
        self.day_column = day_column
        self.label_column = label_column
        self.label_separator = label_separator
        self.table = table
        self.all_tables = all_tables
        self.day_pattern = re.compile(day_pattern) if day_pattern else None
        self.current_year = current_year

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        from waste_collection_schedule import recurrence

        soup = BeautifulSoup(response.text, "html.parser")
        tables = soup.select(self.table)
        if not self.all_tables:
            tables = tables[:1]

        rows: list[tuple[datetime.date, str]] = []
        for table in tables:
            month: tuple[int, int] | None = None
            for row in table.find_all("tr"):
                values = [
                    c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])
                ]
                if len(values) == 1:
                    parts = values[0].split()
                    number = recurrence.month(parts[0]) if parts else None
                    if number is None:
                        continue
                    if len(parts) > 1 and parts[1].isdigit():
                        month = (int(parts[1]), number)
                    elif self.current_year and len(parts) == 1:
                        month = (datetime.date.today().year, number)
                    continue
                if month is None or len(values) < 2:
                    continue
                try:
                    day = values[self.day_column]
                    label = values[self.label_column]
                except IndexError:
                    continue
                if self.day_pattern is not None:
                    found = self.day_pattern.search(day)
                    if found is None:
                        continue
                    day = found.group(1) if found.groups() else found.group(0)
                if not day.isdigit():
                    continue
                labels = (
                    label.split(self.label_separator)
                    if self.label_separator
                    else [label]
                )
                for name in labels:
                    name = name.strip()
                    if not name:
                        continue
                    try:
                        rows.append((datetime.date(month[0], month[1], int(day)), name))
                    except ValueError:
                        continue
        return rows


class HtmlCalendarGrid(Parser["list[tuple[datetime.date, str]]"]):
    """A month-grid calendar whose day cells carry marked-up collection markers.

    The HTML sibling of
    :class:`~waste_collection_schedule.preprocessors.TextCalendarGrid`. A
    council that renders its year as twelve little month tables puts the month
    in a header cell spanning the week, the day number in each day cell, and one
    marker element per collection inside that cell, the round identified by the
    marker's own class::

        <td>17<span class="MAT"></span><span class="TIDN"></span></td>

    Each marker becomes one ``(date, marker)`` row::

        parse = parsers.HtmlCalendarGrid(
            table="#mainKalender table",
            header='td[colspan="7"]',
        )

    The month header is read with :func:`recurrence.month`, so a month named in
    any supported language resolves. A cell whose leading text is not a day
    number is skipped, which is how the weekday strip and the blank cells either
    side of the month fall away without having to be described.

    Markers nested inside the day cell would otherwise be read as part of the
    day number, so they are stripped before the number is taken. Repeated
    ``(date, marker)`` rows are dropped: a grid that renders the same collection
    in two places (a week view beside a month view) would otherwise double it.

    Args:
        table: CSS selector for each month's table.
        header: CSS selector, within the table, for the cell naming the month.
            Its text may carry other words; the first thing that reads as a
            month name and the first four-digit number are used.
        marker: CSS selector, within a day cell, for the collection markers
            (default ``"span"``).
        attribute: the marker attribute identifying the round (default
            ``"class"``). A tuple tries the next attribute only when the previous one is absent.
            Where an attribute holds several values, the first is used.
        day: optional selector of the day number within a cell. A missing or
            invalid explicit day raises rather than silently skipping the cell.
        rolling: a single table spanning several months. Read the starting
            month from a range header and advance when the day number drops.
            A header like ``December - January 2027`` starts in December 2026;
            a single month without a year uses the current year.
    """

    def __init__(
        self,
        *,
        table: str,
        header: str,
        marker: str = "span",
        attribute: str | tuple[str, ...] = "class",
        day: str | None = None,
        rolling: bool = False,
    ):
        self.table = table
        self.header = header
        self.marker = marker
        self.attribute = attribute
        self.day = day
        self.rolling = rolling

    def _month_and_year(self, text: str) -> "tuple[int, int] | None":
        from waste_collection_schedule import recurrence

        if self.rolling:
            parts = text.split("-")
            start = parts[0].split()
            month = recurrence.month(start[0]) if start else None
            if month is None:
                return None
            if len(start) > 1:
                return month, int(start[1])
            if len(parts) > 1:
                end = parts[-1].split()
                end_month = recurrence.month(end[0])
                year = int(end[-1])
                return month, year - int(end_month is not None and month > end_month)
            return month, datetime.date.today().year
        year_match = re.search(r"\d{4}", text)
        if year_match is None:
            return None
        for word in re.findall(r"[^\W\d_]+", text, flags=re.UNICODE):
            month = recurrence.month(word)
            if month is not None:
                return month, int(year_match.group(0))
        return None

    def _marker_name(self, element: Tag) -> "str | None":
        attributes = (
            (self.attribute,) if isinstance(self.attribute, str) else self.attribute
        )
        for attribute in attributes:
            if attribute not in element.attrs:
                continue
            value = element.get(attribute)
            if isinstance(value, list):
                return str(value[0]) if value else None
            return str(value) if value else None
        return None

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        soup = BeautifulSoup(response.text, "html.parser")
        rows: list[tuple[datetime.date, str]] = []
        seen: set[tuple[datetime.date, str]] = set()

        for month_table in soup.select(self.table):
            header = month_table.select_one(self.header)
            if header is None:
                continue
            header_text = (
                header.get_text(" ", strip=True)
                if self.rolling
                else header.get_text(strip=True)
            )
            resolved = self._month_and_year(header_text)
            if resolved is None:
                continue
            month, year = resolved
            previous_day: int | None = None

            for day_cell in month_table.find_all("td"):
                # The markers sit inside the cell, so their own text would run
                # into the day number if it were read with them still in place.
                if self.day is not None:
                    day_number = day_cell.select_one(self.day)
                    if day_number is None:
                        raise ValueError("Collection calendar day number not found")
                    day_text = day_number.get_text(strip=True)
                    if not day_text.isdigit():
                        raise ValueError(
                            f"Invalid collection calendar day: {day_text!r}"
                        )
                else:
                    without_markers = BeautifulSoup(
                        day_cell.decode_contents(), "html.parser"
                    )
                    for element in without_markers.select(self.marker):
                        element.decompose()
                    stripped = without_markers.get_text(strip=True)
                    day_text = stripped.split()[0] if stripped else ""
                if not day_text.isdigit():
                    continue
                day = int(day_text)
                if self.rolling and previous_day is not None and day < previous_day:
                    month, year = (1, year + 1) if month == 12 else (month + 1, year)
                previous_day = day

                try:
                    collection_date = datetime.date(year, month, day)
                except ValueError:
                    if self.day is not None:
                        raise
                    continue

                for element in day_cell.select(self.marker):
                    name = self._marker_name(element)
                    if name is None:
                        continue
                    row = (collection_date, name)
                    if row in seen:
                        continue
                    seen.add(row)
                    rows.append(row)
        return rows


class HtmlTextParser(Parser[str]):
    """Parse response as HTML and return its visible text.

    For the page that states its schedule in prose rather than in a table: "if
    your regular pick-up is Monday & Thursday (District 1) ...", or a run of
    dates listed under a heading. There is no row to select and no attribute to
    read, so :class:`HtmlParser` has nothing to hand a transformer; what the
    source wants is the sentence. This strips the markup and hands over the text,
    which the text-shaped preprocessors then read::

        parse = parsers.HtmlTextParser()
        preprocess = preprocessors.TextGroupedDates(keys=TYPE_MAP, ...)

    It is the HTML sibling of :class:`PdfTextParser`, and produces the same
    thing: one string for the whole document. Pair it with a preprocessor that
    fans that string out into records (:class:`~waste_collection_schedule.preprocessors.TextGroupedDates`,
    :class:`~waste_collection_schedule.preprocessors.TextCalendarGrid`, or an
    :class:`~waste_collection_schedule.preprocessors.ArgumentLookup` reading a
    table out of the prose); the default preprocessor and ``classify()`` both
    expect per-record input and won't fit.

    Args:
        separator: placed between the text of adjacent elements, so words either
            side of a tag boundary do not run together. Default a single space;
            pass ``"\\n"`` to keep the page's block structure.
        collapse_whitespace: fold every run of whitespace (including the newlines
            and indentation of the source markup) to one space, so a pattern can
            be written against the sentence as it reads rather than against the
            HTML's line breaks. On by default.
        min_chars: minimum character count expected. Fewer (the provider returned
            an empty body or a short error page) logs the response and raises
            ``ResponseShapeError`` rather than parsing nothing.
    """

    def __init__(
        self,
        *,
        separator: str = " ",
        collapse_whitespace: bool = True,
        min_chars: "int | None" = None,
    ):
        self.separator = separator
        self.collapse_whitespace = collapse_whitespace
        self.min_chars = min_chars

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> str:
        text = BeautifulSoup(response.text, "html.parser").get_text(self.separator)
        if self.collapse_whitespace:
            text = re.sub(r"\s+", " ", text)
        if self.min_chars is not None:
            response_shape.expect(
                len(text.strip()) >= self.min_chars,
                source_name=response_shape.source_name(source),
                detail=f"page text under {self.min_chars} chars (empty/error page?)",
                raw=response.text[:500],
            )
        return text


class AttributeJsonParser(Parser["list[Any]"]):
    """Parse a JSON payload carried in an HTML element's attribute.

    The mirror image of ``HtmlParser(from_json_key=...)``: rather than HTML
    rendered inside a JSON field, this is a JSON document embedded in a ``data-``
    attribute of a server-rendered page. Swiss municipal sites on the "i-web" CMS
    ship a whole collection table that way, and the same trick is common wherever
    a table widget is hydrated client-side::

        parse = parsers.AttributeJsonParser(
            "[data-entities]", "data-entities", "data",
            require_keys=("_anlassDate",),
            strip_html=True,
        )

    Args:
        selector: CSS selector for the elements carrying the attribute.
        attribute: the attribute holding the JSON. BeautifulSoup has already
            HTML-unescaped the value, so it is decoded as it stands.
        keys: optional key path into the decoded JSON, walked exactly as
            :class:`JsonParser` walks one.
        require_keys: field names a record must carry for its block to be the
            one wanted. A page routinely holds several such payloads (a legend
            as well as the schedule), and the first block with a record carrying
            all of these wins. A block that is not JSON, or whose key path does
            not resolve, is skipped.
        from_json_key: read the HTML from this key (or path of keys) of a JSON
            response instead of ``response.text``, as :class:`HtmlParser` does,
            for a page fragment delivered inside a JSON envelope.
        strip_html: reduce every string field of every record to its visible
            text. These payloads commonly hold an HTML fragment per field (an
            ``<a>`` around the name, a pair of responsive ``<span>``s around the
            date), which no transformer should have to unpick.

    Returns an empty list when no block matches, so pair it with
    ``RAISE_ON_EMPTY`` on an address/lookup source.
    """

    def __init__(
        self,
        selector: str,
        attribute: str,
        *keys: str,
        require_keys: Iterable[str] = (),
        strip_html: bool = False,
        from_json_key: "str | tuple[str | int, ...] | None" = None,
    ):
        self.selector = selector
        self.attribute = attribute
        self.keys = keys
        self.require_keys = tuple(require_keys)
        self.strip_html = strip_html
        self.from_json_key = from_json_key

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[Any]":
        import json

        if self.from_json_key is None:
            markup = response.text
        else:
            data: Any = response.json()
            keys = (
                (self.from_json_key,)
                if isinstance(self.from_json_key, str)
                else self.from_json_key
            )
            for key in keys:
                data = data[key]
            markup = str(data)
        soup = BeautifulSoup(markup, "html.parser")
        for element in soup.select(self.selector):
            blob = element.get(self.attribute)
            if not isinstance(blob, str):
                continue
            try:
                data = json.loads(blob)
                for key in self.keys:
                    data = data[key]
            except (ValueError, TypeError, KeyError, IndexError):
                continue
            records = list(data or [])
            if self.require_keys and not any(
                isinstance(record, dict)
                and all(key in record for key in self.require_keys)
                for record in records
            ):
                continue
            if self.strip_html:
                return [_visible_text_values(record) for record in records]
            return records
        return []


def _visible_text_values(record: Any) -> Any:
    """Reduce a record's HTML-fragment string values to whitespace-collapsed text."""
    if not isinstance(record, dict):
        return record
    return {
        key: (
            BeautifulSoup(value, "html.parser").get_text(" ", strip=True)
            if isinstance(value, str)
            else value
        )
        for key, value in record.items()
    }


class IcsParser(Parser[list[tuple[datetime.date, str]]]):
    """Parse response as an iCalendar feed.

    Returns a list of (date, summary) tuples for all events in the next year.
    Use this with the default retriever and an ICSTransformer::

        parse = parsers.IcsParser()
        transform = ICSTransformer(type_value_map={...})

    Pass ``min_events`` (a minimum event count) to assert the feed parsed as
    expected; fewer events (e.g. the provider returned an HTML error page) logs
    the response and raises ``ResponseShapeError``.

    The remaining arguments are forwarded to ``service.ICS.ICS`` unchanged and
    shape how each VEVENT's summary becomes the ``(date, summary)`` tuple; see
    that class for the exact semantics:

    * ``offset`` — shift every date by this many days (a provider whose feed
      is dated one day off from the actual collection day).
    * ``regex`` — a pattern matched against the rendered title; when it
      matches, the title becomes the pattern's first capture group (trims a
      fixed prefix/suffix the provider adds around the bin name).
    * ``split_at`` — a pattern splitting one VEVENT's title into several
      entries on the same date (a combined round listed as one event, e.g.
      "Restmüll / Gelber Sack").
    * ``title_template`` — a Jinja2 template rendered with ``date`` bound to
      the ``icalevents`` event object (default ``"{{date.summary}}"``); use
      this to build the title from a field other than SUMMARY.

    All four default to ``ICS()``'s own defaults, so existing callers that
    only pass ``min_events`` are unaffected.

    Set ``concatenated`` for a provider that glues several VCALENDAR blocks into
    one response (an observed quirk: the calendar library reads only the first,
    silently losing the rest). Each block is then converted separately and
    duplicate ``(date, summary)`` events are dropped, since a provider stitching
    calendars together tends to repeat events across the seam.
    """

    def __init__(
        self,
        min_events: "int | None" = None,
        offset: "int | None" = None,
        regex: "str | None" = None,
        split_at: "str | None" = None,
        title_template: str = "{{date.summary}}",
        concatenated: bool = False,
    ):
        self.min_events = min_events
        self.offset = offset
        self.regex = regex
        self.split_at = split_at
        self.title_template = title_template
        self.concatenated = concatenated

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> list[tuple[datetime.date, str]]:
        from waste_collection_schedule.service.ICS import ICS

        ics = ICS(
            offset=self.offset,
            regex=self.regex,
            split_at=self.split_at,
            title_template=self.title_template,
        )
        text = response.text
        if self.concatenated and text.count("BEGIN:VCALENDAR") > 1:
            events = []
            seen: set = set()
            for block in text.split("BEGIN:VCALENDAR")[1:]:
                for event in ics.convert("BEGIN:VCALENDAR" + block):
                    if event in seen:
                        continue
                    seen.add(event)
                    events.append(event)
        else:
            events = ics.convert(text)
        _expect_min_events(events, self.min_events, text, source)
        return events


class IcsEventsParser(Parser[list[IcsEvent]]):
    """Parse response as an iCalendar feed, exposing full event fields.

    Like :class:`IcsParser`, but returns ``IcsEvent(date, title, location,
    description)`` records instead of bare ``(date, summary)`` tuples. Reach for
    it when the ICS ``LOCATION``/``DESCRIPTION`` matter.

    To simply *preserve* LOCATION and DESCRIPTION on the calendar event, pair it
    with the standard :class:`~waste_collection_schedule.transformers.ICSTransformer`;
    it carries both through automatically, no extra config::

        parse = parsers.IcsEventsParser()
        transform = ICSTransformer(type_value_map={...})

    Use ``classify()`` instead when the source must *inspect* those fields — for
    example to filter events by collection route::

        parse = parsers.IcsEventsParser()

        def classify(self, record) -> Collection | None:
            # record.title / record.location / record.description available
            return Collection(date=record.date, waste_type=...)

    (Plain :class:`IcsParser` remains the default when metadata is not needed:
    it yields lighter ``(date, summary)`` tuples.)

    Pass ``min_events`` (a minimum event count) to assert the feed parsed as
    expected. ``offset``, ``regex``, ``split_at`` and ``title_template`` are
    forwarded to ``service.ICS.ICS`` exactly as in :class:`IcsParser`.
    """

    def __init__(
        self,
        min_events: "int | None" = None,
        offset: "int | None" = None,
        regex: "str | None" = None,
        split_at: "str | None" = None,
        title_template: str = "{{date.summary}}",
    ):
        self.min_events = min_events
        self.offset = offset
        self.regex = regex
        self.split_at = split_at
        self.title_template = title_template

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> list[IcsEvent]:
        from waste_collection_schedule.service.ICS import ICS

        events = ICS(
            offset=self.offset,
            regex=self.regex,
            split_at=self.split_at,
            title_template=self.title_template,
        ).convert_events(response.text)
        _expect_min_events(events, self.min_events, response.text, source)
        return events


class PdfTextParser(Parser[str]):
    """Extract the text layer of a PDF response (pypdf, no OCR).

    For providers whose calendar is a text-PDF (``pypdf`` text extraction
    returns the schedule). Returns the *whole page text as one string*. Because
    a text PDF is one blob that fans out into many rows, pair it with a
    preprocessor that yields those rows; the default preprocessor and
    ``classify()`` both expect per-record input and won't fit. Where the text
    groups its dates under a round's label,
    :class:`~waste_collection_schedule.preprocessors.TextGroupedDates` does the
    whole job declaratively::

        parse = parsers.PdfTextParser(min_chars=200)
        preprocess = preprocessors.TextGroupedDates(
            keys=TYPE_MAP,
            date_pattern=r"\\b(?P<month>\\d{2})\\.(?P<day>\\d{2})\\.",
            year_pattern=r"(\\d{4})\\.\\s*évi",
        )
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    Pass ``min_chars`` (a minimum character count) to flag an image-only/empty
    PDF, which is logged and raises ``ResponseShapeError`` rather than yielding
    nothing.
    """

    def __init__(self, min_chars: "int | None" = None):
        self.min_chars = min_chars

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> str:
        from waste_collection_schedule.service.PdfPages import text_pages

        text = "\n".join(
            (page.extract_text() or "") for page in text_pages(response.content)
        )
        if self.min_chars is not None:
            response_shape.expect(
                len(text.strip()) >= self.min_chars,
                source_name=response_shape.source_name(source),
                detail=f"PDF text under {self.min_chars} chars (image-only PDF?)",
                raw=text[:500],
            )
        return text


class PdfTextFragment(NamedTuple):
    """One positioned text fragment extracted from a PDF page."""

    page: int
    text: str
    x: float
    y: float


class PdfVector(NamedTuple):
    """One vector path from a PDF page, including its bounding box and colours."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    stroke_color: tuple[float, ...] | None
    fill_color: tuple[float, ...] | None


class PdfPolygon(PdfVector):
    """A vector with vertices, preserving PdfVector's existing tuple interface."""

    points: tuple[tuple[float, float], ...]

    def __new__(cls, *args, points: tuple[tuple[float, float], ...] = ()):
        polygon = super().__new__(cls, *args)
        polygon.points = points
        return polygon


class PdfDocumentLayout(NamedTuple):
    """A PDF's text plus positioned fragments and vector paths."""

    text: str
    fragments: tuple[PdfTextFragment, ...]
    vectors: tuple[PdfVector, ...]


def _pdf_color(
    value: Any, *, grayscale_to_rgb: bool = False
) -> tuple[float, ...] | None:
    """Normalise numeric colours, optionally expanding greyscale to RGB.

    Pattern colour names and other non-numeric components are not colours
    this layout representation can compare, so return None for them.
    """
    components: tuple[float, ...]
    if isinstance(value, (int, float)):
        components = (float(value),)
    elif isinstance(value, (list, tuple)):
        try:
            components = tuple(float(component) for component in value)
        except (TypeError, ValueError):
            return None
    else:
        return None
    if grayscale_to_rgb and len(components) == 1:
        return components * 3
    return components


class PdfLayoutParser(Parser[PdfDocumentLayout]):
    """Extract positioned text and vector paths from a PDF (no OCR).

    Use this for a text-layer calendar whose collection type is encoded by a
    coloured vector marker beside each printed date. ``PdfTextParser`` is
    preferable when plain text is sufficient, and ``PdfTableParser`` when only
    text coordinates are needed. This parser combines pypdf's text-matrix
    positions with pdfminer's vector-path geometry so a short provider-specific
    preprocessor can associate each date with its marker.

    Args:
        min_fragments: minimum positioned text fragments expected.
        min_vectors: minimum vector paths expected.
    """

    def __init__(
        self,
        *,
        min_fragments: "int | None" = None,
        min_vectors: "int | None" = None,
    ):
        self.min_fragments = min_fragments
        self.min_vectors = min_vectors

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> PdfDocumentLayout:
        from io import BytesIO

        from pdfminer.layout import LTContainer, LTCurve, LTItem

        from waste_collection_schedule.service.PdfPages import extract_pages, text_pages

        content = response.content
        fragments: list[PdfTextFragment] = []
        page_text: list[str] = []

        for page_no, page in enumerate(text_pages(content)):

            def collect_text(text, _cm, tm, _font, _font_size, page_number=page_no):
                cleaned = " ".join(text.split())
                if cleaned:
                    fragments.append(
                        PdfTextFragment(
                            page=page_number,
                            text=cleaned,
                            x=float(tm[4]),
                            y=float(tm[5]),
                        )
                    )

            page_text.append(page.extract_text(visitor_text=collect_text) or "")

        def walk(item: LTItem) -> Iterable[LTItem]:
            yield item
            if isinstance(item, LTContainer):
                for child in item:
                    yield from walk(child)

        vectors: list[PdfVector] = []
        for page_no, layout in enumerate(
            extract_pages(BytesIO(content), group_text=False)
        ):
            for item in walk(layout):
                if not isinstance(item, LTCurve):
                    continue
                vectors.append(
                    PdfVector(
                        page=page_no,
                        x0=float(item.x0),
                        y0=float(item.y0),
                        x1=float(item.x1),
                        y1=float(item.y1),
                        stroke_color=_pdf_color(getattr(item, "stroking_color", None)),
                        fill_color=_pdf_color(
                            getattr(item, "non_stroking_color", None)
                        ),
                    )
                )

        text = "\n".join(page_text)
        source_name = response_shape.source_name(source)
        if self.min_fragments is not None:
            response_shape.expect(
                len(fragments) >= self.min_fragments,
                source_name=source_name,
                detail=(
                    f"PDF yielded {len(fragments)} positioned text fragments, "
                    f"under {self.min_fragments}"
                ),
                raw=text[:500],
            )
        if self.min_vectors is not None:
            response_shape.expect(
                len(vectors) >= self.min_vectors,
                source_name=source_name,
                detail=(
                    f"PDF yielded {len(vectors)} vector paths, under {self.min_vectors}"
                ),
                raw=text[:500],
            )
        return PdfDocumentLayout(text, tuple(fragments), tuple(vectors))


class PdfWordLayout(NamedTuple):
    lines: list[PdfTextFragment]
    words: list[PdfTextFragment]
    vectors: list[PdfVector]


# Components per pixel of an 8-bit raster, and its PIL mode.
_RASTER_MODES = {1: "L", 3: "RGB", 4: "CMYK"}
# A marker is a few dozen pixels a side; a larger picture is artwork or a
# photo, and is not decoded.
_MAX_IMAGE_PIXELS = 4_000_000


def _image_colors(image: Any) -> list[tuple[float, float, float]]:
    """The colours covering at least a fifth of an embedded image, as RGB 0..1.

    Reads a JPEG (``DCTDecode``) or an 8-bit grey, RGB or CMYK raster; any
    other encoding, or an image declaring more than ``_MAX_IMAGE_PIXELS``,
    yields no colours. The image is reduced to a few colours first, so
    anti-aliased edges join the area they border.
    """
    from io import BytesIO

    from PIL import Image

    stream = image.stream
    width, height = image.srcsize
    if width * height > _MAX_IMAGE_PIXELS:  # declared size, before decompressing
        return []
    try:
        picture: Image.Image
        if any(
            getattr(name, "name", name) == "DCTDecode"
            for name, _ in stream.get_filters()
        ):
            picture = Image.open(BytesIO(stream.get_rawdata()))
            picture.draft("RGB", (32, 32))
        else:
            data = stream.get_data()
            modes = {width * height * n: mode for n, mode in _RASTER_MODES.items()}
            if image.bits != 8 or len(data) not in modes:
                return []
            picture = Image.frombytes(modes[len(data)], (width, height), data)
        picture = picture.convert("RGB")
        picture.thumbnail((32, 32))
        reduced = picture.quantize(colors=4)
    except Exception:  # an encoding PIL cannot read is no colour, not a failure
        return []
    palette = reduced.getpalette() or []
    counts = cast("list[tuple[int, int]]", reduced.getcolors() or [])
    total = sum(count for count, _ in counts)
    return [
        (
            palette[3 * index] / 255,
            palette[3 * index + 1] / 255,
            palette[3 * index + 2] / 255,
        )
        for count, index in counts
        if count * 5 >= total
    ]


def _pdf_word_layout(
    response: Response,
    *,
    include_form_text: bool = False,
    include_strokes: bool = False,
    include_points: bool = False,
    include_images: bool = False,
    reading_order: bool = True,
    visible_only: bool = False,
) -> PdfWordLayout:
    """Retain individual word centres even when lines span several grid cells.

    ``reading_order=False`` skips pdfminer's text-box reading-order grouping
    (``boxes_flow=None``). Words, lines and vectors keep their coordinates; only
    the order of ``lines`` and ``words`` can change, and on a page dense with
    text boxes the grouping is most of the parse time.
    """
    from io import BytesIO

    from pdfminer.layout import (
        LAParams,
        LTChar,
        LTContainer,
        LTCurve,
        LTImage,
        LTTextLineHorizontal,
    )

    from waste_collection_schedule.service.PdfPages import extract_pages

    lines, words, vectors = [], [], []
    image_colors: dict[Any, list[tuple[float, float, float]]] = {}

    def visit(item, page):
        if isinstance(item, LTTextLineHorizontal):
            lines.append(
                PdfTextFragment(
                    page,
                    " ".join(item.get_text().split()),
                    (item.x0 + item.x1) / 2,
                    (item.y0 + item.y1) / 2,
                )
            )
            chars = []

            def flush():
                if chars:
                    words.append(
                        PdfTextFragment(
                            page,
                            "".join(c.get_text() for c in chars),
                            (chars[0].x0 + chars[-1].x1) / 2,
                            (chars[0].y0 + chars[0].y1) / 2,
                        )
                    )
                    chars.clear()

            for char in item:
                if isinstance(char, LTChar) and not char.get_text().isspace():
                    chars.append(char)
                else:
                    flush()
            flush()
        elif isinstance(item, LTContainer):
            for child in item:
                visit(child, page)
        elif isinstance(item, LTCurve) and item.fill:
            vector = PdfVector(
                page,
                item.x0,
                item.y0,
                item.x1,
                item.y1,
                _pdf_color(item.stroking_color, grayscale_to_rgb=True),
                _pdf_color(item.non_stroking_color, grayscale_to_rgb=True),
            )
            vectors.append(
                PdfPolygon(*vector, points=tuple(item.pts))
                if include_points
                else vector
            )
        elif isinstance(item, LTImage) and include_images:
            # One area per colour the image paints: a day cell drawn as a
            # picture split between two colours marks two collections.
            key = item.stream.objid or id(item.stream)
            if key not in image_colors:
                image_colors[key] = _image_colors(item)
            vectors.extend(
                PdfVector(page, item.x0, item.y0, item.x1, item.y1, None, color)
                for color in image_colors[key]
            )
        elif isinstance(item, LTCurve) and item.stroke and include_strokes:
            # A stroke-only path paints a band around its geometry: report the
            # painted area and only its stroke colour (the fill colour is just
            # whatever was last set). A straight horizontal or vertical line is
            # widened across its direction only, as its butt ends add nothing.
            half = max(float(getattr(item, "linewidth", 0) or 0), 0.0) / 2
            dx = 0.0 if item.y1 - item.y0 < 0.01 < item.x1 - item.x0 else half
            dy = 0.0 if item.x1 - item.x0 < 0.01 < item.y1 - item.y0 else half
            vectors.append(
                PdfVector(
                    page,
                    item.x0 - dx,
                    item.y0 - dy,
                    item.x1 + dx,
                    item.y1 + dy,
                    _pdf_color(item.stroking_color, grayscale_to_rgb=True),
                    None,
                )
            )

    laparams: dict[str, Any] = {"all_texts": include_form_text}
    if not reading_order:
        laparams["boxes_flow"] = None
    if visible_only:
        from waste_collection_schedule.service.PdfClipping import visible_pages

        pages = visible_pages(response.content, LAParams(**laparams))
    else:
        pages = extract_pages(BytesIO(response.content), laparams=LAParams(**laparams))
    for page, layout in enumerate(pages):
        visit(layout, page)
    return PdfWordLayout(lines, words, vectors)


class PdfWordLayoutParser(Parser[list[PdfWordLayout]]):
    """Return one document with word/line centres and filled vector geometry.

    Coordinates use the PDF origin at bottom left and zero-based page numbers.
    Greyscale fills are normalised to RGB triples for comparison with RGB
    legends. An optional minimum word/vector count detects empty or changed
    documents. Set ``include_form_text`` for text inside Form XObjects, which
    needs pdfminer's ``all_texts`` grouping to become positioned words.
    Set ``include_strokes`` for a calendar that paints its cells as thick
    stroked lines rather than filled rectangles: stroke-only paths are then
    kept too, as the area they paint (widened by half the line width), with
    ``fill_color`` None and the paint in ``stroke_color``.
    The one-item list composes with ``parsers.EachResponse``.
    ``include_points`` retains filled polygon vertices for matching labels on
    a coloured service-area map; bounding boxes alone overlap across areas.
    ``include_images`` also reports embedded raster images, for a calendar that
    pastes some of its coloured cells as pictures: each image becomes one
    vector per colour covering at least a fifth of it (two for a cell split
    between two colours), over the image's area, its colour in ``fill_color``.
    Set ``reading_order=False`` when the source reads words by their
    coordinates only: it skips pdfminer's reading-order grouping of text boxes,
    which dominates the parse time of a text-dense page.
    Set ``visible_only`` to leave out what a clipping path or a later fill
    hides, e.g. the grid of an earlier year left in the artwork.
    """

    def __init__(
        self,
        *,
        min_words: int = 1,
        min_vectors: int = 0,
        include_form_text: bool = False,
        include_strokes: bool = False,
        include_points: bool = False,
        include_images: bool = False,
        reading_order: bool = True,
        visible_only: bool = False,
    ):
        self.min_words = min_words
        self.min_vectors = min_vectors
        self.include_form_text = include_form_text
        self.include_strokes = include_strokes
        self.include_points = include_points
        self.include_images = include_images
        self.reading_order = reading_order
        self.visible_only = visible_only

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> list[PdfWordLayout]:
        layout = _pdf_word_layout(
            response,
            include_form_text=self.include_form_text,
            include_strokes=self.include_strokes,
            include_points=self.include_points,
            include_images=self.include_images,
            reading_order=self.reading_order,
            visible_only=self.visible_only,
        )
        response_shape.expect(
            len(layout.words) >= self.min_words
            and len(layout.vectors) >= self.min_vectors,
            source_name=response_shape.source_name(source),
            detail="PDF has too few positioned words or filled vectors (image-only or changed layout?)",
            raw=str(layout.lines[:10]),
        )
        return [layout]


class PdfWord(NamedTuple):
    """A run of text on a PDF page with its horizontal span (PDF points)."""

    text: str
    x0: float
    x1: float


class PdfRow(NamedTuple):
    """One horizontal line of a PDF table: its page, vertical position and words.

    ``y`` is the pdfminer baseline (larger = higher up the page). ``words`` are
    the runs of text sharing this line, sorted left-to-right by ``x0``.
    """

    page: int
    y: float
    words: tuple[PdfWord, ...]


class PdfTableParser(Parser["list[PdfRow]"]):
    """Extract positioned text from a text PDF, grouped into rows (pdfminer.six).

    For a text PDF laid out as a table or grid whose columns plain
    ``extract_text`` collapses (e.g. a calendar showing several months
    side-by-side). Rather than guess column boundaries from character offsets,
    this reads each text run's real coordinates and clusters runs sharing a
    horizontal line into a :class:`PdfRow`. The preprocessor then bins each
    row's words into columns by ``x0``; for the usual printed month-grid
    calendar,
    :class:`~waste_collection_schedule.preprocessors.PdfCalendarColumns` does
    that from three geometry numbers, leaving the source to say only what the
    printing means::

        parse = parsers.PdfTableParser(min_words=50)
        preprocess = preprocessors.PdfCalendarColumns(
            column_bounds=(300.0,),
            day_bands={0: (30.0, 66.0), 1: (340.0, 375.0)},
            header_y=845.0,
        )

    No OCR. Pass ``min_words`` (a minimum total run count) to flag an
    image-only/empty PDF, which is logged and raises ``ResponseShapeError``
    rather than yielding nothing.

    Args:
        y_tolerance: runs whose baselines differ by at most this many points
            are treated as the same row (default 3.0).
        min_words: minimum total text runs expected across the document.
        char_margin: pdfminer's ``LAParams.char_margin`` (default 2.0). Lower
            it when neighbouring grid cells sit so close that pdfminer joins
            them into one run ("Sonntag 1 So" across two month columns).
        decode: optional ``callable(text) -> text`` applied to every run
            before it is clustered, for a PDF whose embedded font has no
            ``ToUnicode`` map, so pdfminer prints ``(cid:N)`` placeholders the
            source can map back to letters.
        figure_text: also read text placed inside form XObjects (pdfminer
            figures), which some PDF converters wrap the whole page in and
            which is skipped otherwise. Runs that fall outside the page box
            (a converter's form drawn larger than the page) are not visible
            and are dropped in this mode.
        x_range: optional ``(x_min, x_max)``; runs whose horizontal centre
            lies outside it are dropped, e.g. a legend printed beside the
            calendar grid that would otherwise read as part of the last
            month column.
    """

    def __init__(
        self,
        *,
        y_tolerance: float = 3.0,
        min_words: "int | None" = None,
        char_margin: "float | None" = None,
        decode: "Callable[[str], str] | None" = None,
        figure_text: bool = False,
        x_range: "tuple[float, float] | None" = None,
    ):
        self.y_tolerance = y_tolerance
        self.min_words = min_words
        self.char_margin = char_margin
        self.decode = decode
        self.figure_text = figure_text
        self.x_range = x_range

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[PdfRow]":
        from io import BytesIO

        from pdfminer.layout import (
            LAParams,
            LTFigure,
            LTTextContainer,
            LTTextLineHorizontal,
        )

        from waste_collection_schedule.service.PdfPages import extract_pages

        laparams: dict[str, Any] = {"boxes_flow": None}
        if self.char_margin is not None:
            laparams["char_margin"] = self.char_margin
        if self.figure_text:
            laparams["all_texts"] = True

        # (page, y1, x0, x1, text) for every text run on every page.
        runs: list[tuple[int, float, float, float, str]] = []

        def collect(
            page_no: int,
            elements: Iterable[Any],
            page_box: "tuple[float, float, float, float] | None",
        ) -> None:
            for element in elements:
                if self.figure_text and isinstance(element, LTFigure):
                    collect(page_no, element, page_box)
                    continue
                if not isinstance(element, LTTextContainer):
                    continue
                for line in element:
                    if not isinstance(line, LTTextLineHorizontal):
                        continue
                    if (
                        self.figure_text
                        and page_box is not None
                        and not (
                            page_box[0] <= (line.x0 + line.x1) / 2 <= page_box[2]
                            and page_box[1] <= (line.y0 + line.y1) / 2 <= page_box[3]
                        )
                    ):
                        continue
                    if self.x_range is not None and not (
                        self.x_range[0] <= (line.x0 + line.x1) / 2 <= self.x_range[1]
                    ):
                        continue
                    text = line.get_text()
                    if self.decode is not None:
                        text = self.decode(text)
                    text = text.strip()
                    if text:
                        runs.append((page_no, line.y1, line.x0, line.x1, text))

        # We sort text runs by coordinates below. Skip pdfminer's expensive
        # reading-order grouping, which does not affect line text or geometry.
        for page_no, layout in enumerate(
            extract_pages(BytesIO(response.content), laparams=LAParams(**laparams))
        ):
            collect(page_no, layout, getattr(layout, "bbox", None))

        if self.min_words is not None:
            response_shape.expect(
                len(runs) >= self.min_words,
                source_name=response_shape.source_name(source),
                detail=(
                    f"PDF yielded {len(runs)} text runs, under {self.min_words} "
                    "(image-only PDF?)"
                ),
                raw=" ".join(r[4] for r in runs)[:500],
            )

        # Cluster runs into rows: same page, baselines within y_tolerance.
        rows: list[PdfRow] = []
        current: list[tuple[int, float, float, float, str]] = []

        def flush() -> None:
            if not current:
                return
            page = current[0][0]
            y = current[0][1]
            words = tuple(
                PdfWord(text, x0, x1)
                for _, _, x0, x1, text in sorted(current, key=lambda r: r[2])
            )
            rows.append(PdfRow(page=page, y=y, words=words))

        # Top-to-bottom, then left-to-right within a page.
        for run in sorted(runs, key=lambda r: (r[0], -r[1], r[2])):
            if (
                current
                and run[0] == current[0][0]
                and abs(run[1] - current[0][1]) <= self.y_tolerance
            ):
                current.append(run)
            else:
                flush()
                current = [run]
        flush()
        return rows


class XmlParser(Parser["list[Any]"]):
    """Parse XML and select elements by tag/XPath (lxml).

    Selects all elements matching ``path`` (an XPath or tag name), each passed
    to the transformer/classify. Omit ``path`` to get the root element back as a
    single-item list. Pass ``min_nodes`` (a minimum match count) to flag a
    changed feed::

        parse = parsers.XmlParser("collection")             # all <collection> nodes
        parse = parsers.XmlParser(".//event", min_nodes=1)   # XPath

    For a namespaced feed, pass ``namespaces`` (a prefix->URI map) and use the
    prefix in ``path`` instead of inlining ``{uri}tag``::

        parse = parsers.XmlParser(".//w:Collection", namespaces={"w": NS_URI})

    Note: ``min_nodes`` suits fixed feeds. For an address-lookup source where an
    unknown input legitimately returns zero nodes, leave ``min_nodes`` unset and
    rely on ``RAISE_ON_EMPTY`` instead, so a bad lookup is reported as a bad
    argument rather than a changed feed.

    For XML delivered inside a JSON response (a JSON-RPC ``result`` holding a
    SOAP envelope, say), pass ``from_json_key``, the key or path of keys
    holding the XML string, as :class:`HtmlParser` does for HTML::

        parse = parsers.XmlParser(".//j:Job", namespaces=NS, from_json_key="result")
    """

    def __init__(
        self,
        path: "str | None" = None,
        min_nodes: "int | None" = None,
        namespaces: "dict[str, str] | None" = None,
        from_json_key: "str | tuple[str | int, ...] | None" = None,
    ):
        self.path = path
        self.min_nodes = min_nodes
        self.namespaces = namespaces
        self.from_json_key = from_json_key

    def _markup(self, response: Response) -> bytes:
        if self.from_json_key is None:
            return response.content
        data: Any = response.json()
        keys = (
            (self.from_json_key,)
            if isinstance(self.from_json_key, str)
            else self.from_json_key
        )
        for key in keys:
            data = data[key]
        return str(data).encode("utf-8")

    def __call__(self, response: Response, source: "BaseSource | None" = None) -> list:
        from lxml import etree  # type: ignore[attr-defined]

        root = etree.fromstring(self._markup(response))
        elements = (
            root.findall(self.path, namespaces=self.namespaces) if self.path else [root]
        )
        if self.min_nodes is not None:
            response_shape.expect(
                len(elements) >= self.min_nodes,
                source_name=response_shape.source_name(source),
                detail=f"expected at least {self.min_nodes} XML nodes, got {len(elements)}",
                raw=response.text,
            )
        return elements


class CsvParser(Parser["list[dict[str, str]]"]):
    """Parse CSV into a list of dict rows (csv.DictReader).

    Each row is a ``{column: value}`` dict, so it pairs with ``JsonTransformer``
    (``date_key`` / ``type_key`` are column names). Pass ``require`` (a list of
    required column names) to flag a changed export whose header no longer has
    the columns the source reads::

        parse = parsers.CsvParser(require=["date", "type"])

    Pass ``columns`` (the column names, in order) for an export without a header
    row; every line is then a data row::

        parse = parsers.CsvParser(delimiter=";", columns=["id", "date", "type"])
    """

    def __init__(
        self,
        delimiter: str = ",",
        require: "list[str] | None" = None,
        columns: "list[str] | None" = None,
    ):
        self.delimiter = delimiter
        self.require = require
        self.columns = columns

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[dict[str, str]]":
        import csv
        import io

        # Decode utf-8-sig so a UTF-8 BOM doesn't contaminate the first column
        # name (a common export quirk).
        text = response.content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(
            io.StringIO(text), fieldnames=self.columns, delimiter=self.delimiter
        )
        rows = list(reader)
        if self.require:
            columns = set(reader.fieldnames or [])
            missing = [c for c in self.require if c not in columns]
            response_shape.expect(
                not missing,
                source_name=response_shape.source_name(source),
                detail=f"CSV missing expected columns: {missing}",
                raw=response.text[:500],
            )
        return rows


# Built-in SpreadsheetML number formats that display a date (ECMA-376 18.8.30,
# plus the East Asian date ids Excel also ships).
_XLSX_BUILTIN_DATE_FORMATS = frozenset(
    {*range(14, 18), 22, *range(27, 37), *range(50, 59)}
)
_XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_XLSX_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _xlsx_is_date_format(code: str) -> bool:
    """Whether a custom number format code renders a date.

    Quoted literals, ``\\``-escaped characters and ``[...]`` sections (locale,
    colour, elapsed-time) are removed first, so ``[$-C07]ddd\\, dd/mm`` counts
    and ``"days" 0`` does not.
    """
    stripped = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", code.split(";")[0])
    return bool(re.search(r"[dy]|m(?!m?:)", stripped, re.IGNORECASE)) and not (
        re.fullmatch(r"[hms:.\s0#,]*", stripped, re.IGNORECASE)
    )


def _xlsx_column_index(ref: str) -> int:
    """Zero-based column of an ``A1``-style cell reference (``"C7"`` -> 2)."""
    index = 0
    for char in re.match(r"[A-Z]+", ref.upper()).group(0):  # type: ignore[union-attr]
        index = index * 26 + ord(char) - 64
    return index - 1


class XlsxSheet(NamedTuple):
    """One worksheet read by :meth:`XlsxParser.read`: its tab name and grid."""

    name: str
    rows: "list[list[Any]]"


class XlsxParser(Parser["list[list[Any]]"]):
    """Read one worksheet of an XLSX workbook into a grid of cell values.

    For a provider that publishes its calendar as an Excel file. Needs no
    third-party library: an ``.xlsx`` is a zip of XML parts, read here with the
    standard library and ``lxml``. Returns the sheet as a list of rows, row 1 of
    the sheet at index 0, each row a list of cell values padded with ``None`` to
    the widest row, so ``grid[1][0]`` is cell ``A2``::

        parse = parsers.XlsxParser()

    A cell value is a ``str`` for text (shared or inline strings, formula
    results typed as strings), a ``bool`` for a boolean, and a number otherwise
    (``int`` when integral). With ``dates=True`` (default) a number whose cell
    style is a date format becomes a ``datetime.date`` (``datetime.datetime``
    when it carries a time of day), honouring the workbook's 1904 date system;
    pass ``dates=False`` to get the raw serial numbers. Merged cells keep their
    value in the top-left cell only, as in the file.

    A source that also needs the worksheet's tab name (some providers print the
    year only there) calls ``XlsxParser().read(response, source)`` from its
    parser instead, which returns an :class:`XlsxSheet` ``(name, rows)``. The
    response may also be the raw workbook ``bytes`` (a file the user supplies).

    Args:
        sheet: the worksheet to read, by zero-based position in the workbook
            or by name. Default: the first sheet.
        max_bytes: refuse a download larger than this (default 5 MB), so a
            changed link that now serves something else fails loudly.
    """

    def __init__(
        self,
        sheet: "int | str" = 0,
        *,
        dates: bool = True,
        max_bytes: int = 5 * 1024 * 1024,
    ):
        self.sheet = sheet
        self.dates = dates
        self.max_bytes = max_bytes

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[list[Any]]":
        return self.read(response, source).rows

    def read(
        self, response: "Response | bytes", source: "BaseSource | None" = None
    ) -> XlsxSheet:
        """Read the configured worksheet as an :class:`XlsxSheet` (name and grid)."""
        import io
        import posixpath
        import zipfile

        import lxml.etree as ET

        content = response if isinstance(response, bytes) else response.content
        name = response_shape.source_name(source)
        response_shape.expect(
            len(content) <= self.max_bytes,
            source_name=name,
            detail=f"XLSX larger than {self.max_bytes} bytes",
        )
        try:
            archive = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile:
            response_shape.expect(
                False,
                source_name=name,
                detail="response is not an XLSX (zip) file",
                raw=content[:200].decode("utf-8", errors="replace"),
            )
            raise  # unreachable: expect(False) raises

        xml_parser = ET.XMLParser(resolve_entities=False, no_network=True)

        def read(part: str) -> "Any | None":
            try:
                return ET.fromstring(archive.read(part), parser=xml_parser)
            except KeyError:
                return None

        with archive:
            workbook = read("xl/workbook.xml")
            rels = read("xl/_rels/workbook.xml.rels")
            response_shape.expect(
                workbook is not None and rels is not None,
                source_name=name,
                detail="XLSX has no workbook part",
            )
            targets = {
                rel.get("Id"): rel.get("Target", "")
                for rel in rels.iter("{*}Relationship")  # type: ignore[union-attr]
            }
            sheets = [
                (s.get("name"), targets.get(s.get(f"{_XLSX_REL_NS}id")))
                for s in workbook.iter(f"{_XLSX_NS}sheet")  # type: ignore[union-attr]
            ]
            if isinstance(self.sheet, int):
                chosen = sheets[self.sheet] if self.sheet < len(sheets) else None
            else:
                chosen = next((s for s in sheets if s[0] == self.sheet), None)
            response_shape.expect(
                chosen is not None and bool(chosen[1]),
                source_name=name,
                detail=f"XLSX has no sheet {self.sheet!r} "
                f"(sheets: {[s[0] for s in sheets]})",
            )
            target = str(chosen[1])  # type: ignore[index]
            part = (
                target.lstrip("/")
                if target.startswith("/")
                else posixpath.normpath(posixpath.join("xl", target))
            )
            worksheet = read(part)
            strings_xml = read("xl/sharedStrings.xml")
            styles = read("xl/styles.xml") if self.dates else None

        strings = (
            [
                "".join(t.text or "" for t in si.iter(f"{_XLSX_NS}t"))
                for si in strings_xml.iter(f"{_XLSX_NS}si")
            ]
            if strings_xml is not None
            else []
        )
        date_styles: set[int] = set()
        if styles is not None:
            custom = {
                int(fmt.get("numFmtId", "0")): fmt.get("formatCode", "")
                for fmt in styles.iter(f"{_XLSX_NS}numFmt")
            }
            cell_xfs = styles.find(f"{_XLSX_NS}cellXfs")
            for index, xf in enumerate(
                cell_xfs.iter(f"{_XLSX_NS}xf") if cell_xfs is not None else []
            ):
                fmt_id = int(xf.get("numFmtId", "0"))
                if fmt_id in _XLSX_BUILTIN_DATE_FORMATS or (
                    fmt_id in custom and _xlsx_is_date_format(custom[fmt_id])
                ):
                    date_styles.add(index)
        pr = workbook.find(f"{_XLSX_NS}workbookPr")  # type: ignore[union-attr]
        epoch = (
            datetime.datetime(1904, 1, 1)
            if pr is not None and pr.get("date1904") in ("1", "true")
            else datetime.datetime(1899, 12, 30)
        )

        cells: dict[int, dict[int, Any]] = {}
        for row_index, row in enumerate(worksheet.iter(f"{_XLSX_NS}row")):  # type: ignore[union-attr]
            r = int(row.get("r", row_index + 1)) - 1
            for col_index, cell in enumerate(row.iter(f"{_XLSX_NS}c")):
                ref = cell.get("r")
                c = _xlsx_column_index(ref) if ref else col_index
                kind = cell.get("t", "n")
                value_el = cell.find(f"{_XLSX_NS}v")
                raw = value_el.text if value_el is not None else None
                value: Any
                if kind == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iter(f"{_XLSX_NS}t"))
                elif raw is None:
                    continue
                elif kind == "s":
                    value = strings[int(raw)]
                elif kind in ("str", "e"):
                    value = raw
                elif kind == "b":
                    value = raw == "1"
                else:
                    number = float(raw)
                    if int(cell.get("s", "0")) in date_styles:
                        moment = epoch + datetime.timedelta(days=number)
                        value = (
                            moment.date()
                            if moment.time() == datetime.time()
                            else moment
                        )
                    else:
                        value = int(number) if number.is_integer() else number
                cells.setdefault(r, {})[c] = value
        sheet_name = str(chosen[0] or "")  # type: ignore[index]
        if not cells:
            return XlsxSheet(sheet_name, [])
        width = max(max(row) for row in cells.values()) + 1
        return XlsxSheet(
            sheet_name,
            [
                [cells.get(r, {}).get(c) for c in range(width)]
                for r in range(max(cells) + 1)
            ],
        )
