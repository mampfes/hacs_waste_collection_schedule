"""Preprocessors: normalise parsed output into an iterable of records.

A preprocessor sits between ``parse`` and the transformer/classify step. It
takes whatever the parser produced and yields the individual records that the
transformer expects. This replaces the inline dict/list normalisation that
used to live in BaseSource.fetch().

Most sources need no preprocessor: the default (DefaultPreprocessor, wired into
BaseSource) normalises parser output the way the historical fetch() did — a
single dict becomes ``[dict]``, a falsy/None value becomes ``[]``, and an
existing iterable passes through unchanged.

Recurring-schedule sources set one explicitly to expand a base date + cadence
into individual collection dates::

    preprocess = preprocessors.RecurrenceExpander(_describe)
"""

import bisect
import calendar
import datetime
import itertools
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Protocol, TypeVar

from bs4 import Tag

from waste_collection_schedule import lookups, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.parsers import PdfRow, PdfWord, PdfWordLayout

InT = TypeVar("InT", contravariant=True)
OutT = TypeVar("OutT", covariant=True)


class Preprocessor(Protocol[InT, OutT]):
    """Normalise parsed output (InT) into an iterable of records (OutT).

    Receives the ``source`` instance so a preprocessor can read
    ``source.params`` while shaping records.
    """

    def __call__(
        self, records: InT, source: "BaseSource | None" = None
    ) -> Iterable[OutT]: ...


class DefaultPreprocessor(Preprocessor[Any, Any]):
    """Reproduce the historical BaseSource.fetch() normalisation.

    - A falsy value (None, empty list, etc.) yields nothing.
    - A single mapping yields one record.
    - Any other iterable passes through unchanged.
    """

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        if not records:
            return
        if isinstance(records, Mapping):
            yield records
            return
        yield from records


class FlattenGroups(Preprocessor[Any, Any]):
    """Flatten a ``{group: [record, ...]}`` mapping into a flat record stream.

    For a provider that groups its collections server-side -- most often by
    date, occasionally by round -- so the payload is a mapping of lists rather
    than the flat record list a transformer consumes. The default preprocessor
    would treat the whole mapping as a single record; this fans it out, yielding
    each list's entries individually in the mapping's own order::

        parse = parsers.JsonParser("dates")     # {"2026-07-03": [{...}, {...}], ...}
        preprocess = preprocessors.FlattenGroups()

    By default the group key is dropped, so use this only where each record
    carries everything the transformer needs. A date-keyed feed that does not
    repeat the date inside its records (``{"03.01.2026": ["RM1", "PPK"]}``)
    passes ``with_key=True`` instead, which yields ``(key, record)`` pairs, the
    ``(date, label)`` row a ``RowTransformer`` reads::

        preprocess = preprocessors.FlattenGroups(with_key=True)
        transform = RowTransformer(parse_date=date_parsers.for_format("%d.%m.%Y"))

    The groups may also arrive as a list of lists, which is what a payload with
    one slot per weekday (``[null, null, [{...}], ...]``) or several responses
    parsed by :class:`~waste_collection_schedule.parsers.EachResponse` come to.
    An empty slot (``None`` or ``[]``) contributes nothing, and a group that is
    itself a mapping is one record, for a payload keyed by id whose values are
    the records.

    Args:
        with_key: yield ``(group key, record)`` pairs rather than the bare
            records. Only meaningful for a mapping; a list's groups have no key.
    """

    def __init__(self, *, with_key: bool = False):
        self.with_key = with_key

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        if not records:
            return
        if self.with_key and isinstance(records, Mapping):
            for key, group in records.items():
                for record in group or []:
                    yield key, record
            return
        groups = records.values() if isinstance(records, Mapping) else records
        for group in groups:
            if isinstance(group, Mapping):
                # A mapping of records rather than of lists
                # ({"1111": {"fraction_name": ..., "dates": [...]}, ...}): each
                # value is one record.
                yield group
            elif group:
                yield from group


class NestedDateGroups(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Flatten a calendar nested by date part into ``(date, label)`` rows.

    For a provider whose payload spells the date as a path of keys rather than
    a string: ``{"2026": {"1": {"3": ["HML", "LVP"], "5": ["BIO"]}}}`` is
    3 January with two rounds and 5 January with one. Each leaf entry becomes
    one row, so the plain ``RowTransformer`` maps the labels::

        parse = parsers.JsonParser("waste_discharge")
        preprocess = preprocessors.NestedDateGroups()
        transform = RowTransformer(type_value_map=_TYPE_VALUE_MAP)

    Args:
        order: which date part each nesting level holds, outermost first.
            Defaults to ``("year", "month", "day")``; pass e.g.
            ``("day", "month", "year")`` for the reverse.
    """

    def __init__(self, order: Sequence[str] = ("year", "month", "day")):
        if sorted(order) != ["day", "month", "year"]:
            raise ValueError("order must name year, month and day exactly once")
        self.order = tuple(order)

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        if not records:
            return

        def walk(node: Any, parts: dict[str, int], depth: int) -> Iterable[Any]:
            if depth == len(self.order):
                for label in node or []:
                    yield datetime.date(**parts), str(label)
                return
            for key, child in node.items():
                yield from walk(
                    child, {**parts, self.order[depth]: int(key)}, depth + 1
                )

        yield from walk(records, {}, 0)


class RowFilter(Preprocessor[Any, Any]):
    """Drop records a source must not publish, via a per-record predicate.

    The reusable home for "this feed carries more than this address wants".
    ``keep`` is ``callable(record, source) -> bool``; records it rejects never
    reach the transformer. Records pass through otherwise unchanged, so this
    composes with any record shape::

        preprocess = Compose(
            RowFilter(_keep_chosen_round),
            RowRelabel(rename={"Recycling (odd ISO weeks)": "Recycling"}),
        )

    Args:
        keep: ``callable(record, source) -> bool``.
    """

    def __init__(self, keep: "Callable[[Any, BaseSource | None], bool]"):
        self._keep = keep

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        for record in records:
            if self._keep(record, source):
                yield record


class RowRelabel(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Rewrite the key of ``(date, key)`` rows before the transformer maps it.

    Keeps label tidying out of the transformer's ``type_value_map``, which
    should stay a plain vocabulary of the provider's own wording rather than
    accumulating one entry per spelling variant.

    Args:
        rename: a ``{old: new}`` mapping or a callable receiving the label.
            A key not listed in a mapping is left alone. A callable can classify
            a UID/title pair rendered by ``IcsParser.title_template`` before the
            transformer retains the label, without leaking the UID into it.
        vocabulary: when set, a key that is *not* in ``vocabulary`` is retried as
            its first whitespace-separated word, and rewritten to that word if
            the word is in the vocabulary. This is the common case of a provider
            appending extra words to the bin name in an ICS SUMMARY
            ("Restmüll Abfuhr" -> "Restmüll") while leaving a genuinely
            multi-word label ("Gelbe(r) Sack/Tonne") untouched. Pass the
            transformer's ``type_value_map`` directly; its keys are exactly the
            vocabulary::

                preprocess = RowRelabel(vocabulary=_TYPE_VALUE_MAP)
                transform = ICSTransformer(type_value_map=_TYPE_VALUE_MAP)
        strip: regex removed from the key wherever it matches, applied before
            ``rename`` and ``vocabulary``. For the boilerplate a provider glues
            onto every ICS SUMMARY ("Restmüll wird abgeholt." -> "Restmüll", a
            container size in brackets), where ``vocabulary`` cannot help
            because the noise is not a trailing word and the round's own name
            may be several words::

                preprocess = RowRelabel(strip=r"\\s*wird abgeholt\\.\\s*$")

            The key is stripped of surrounding whitespace afterwards, so a
            pattern that does not have to account for the space before it.
    """

    def __init__(
        self,
        rename: "Mapping[str, str] | Callable[[str], str] | None" = None,
        vocabulary: "Iterable[str] | None" = None,
        strip: "str | None" = None,
    ):
        self._rename = rename if callable(rename) else dict(rename or {})
        self._vocabulary = None if vocabulary is None else frozenset(vocabulary)
        self._strip = re.compile(strip) if strip else None

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        for collection_date, key in records:
            if self._strip is not None:
                key = self._strip.sub("", key).strip()
            if callable(self._rename):
                key = self._rename(key)
            else:
                renamed = self._rename.get(key)
                if renamed is not None:
                    key = renamed
            if self._vocabulary is not None and key not in self._vocabulary:
                first_word = key.split(" ")[0]
                if first_word in self._vocabulary:
                    key = first_word
            yield collection_date, key


class SplitLabels(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Fan a row whose label names several rounds out into one row per round.

    For the provider that publishes a combined collection as one entry with the
    rounds joined in the text: "Rubbish Collection & Glass crate", "Papier /
    Bio". The transformer maps one label to one waste type, so the join has to
    be undone before it, and mapping every observed combination in the
    ``type_value_map`` does not scale (the combinations are the powerset of the
    rounds)::

        preprocess = preprocessors.SplitLabels(r"&")

    The ICS platform has its own version of this in
    :class:`~waste_collection_schedule.parsers.IcsParser`'s ``split_at``, which
    also title-cases each part. Reach for this one when the case must survive
    (the label is looked up somewhere case-sensitive), or when the rows come
    from anything other than an ICS feed.

    Empty parts are dropped, so a trailing or doubled separator costs nothing.

    Args:
        separator: regex the label is split on.
    """

    def __init__(self, separator: str):
        self._separator = re.compile(separator)

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        for collection_date, label in records:
            for part in self._separator.split(str(label)):
                stripped = part.strip()
                if stripped:
                    yield collection_date, stripped


class SortRows(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Put ``(date, key)`` rows in date order, then by key.

    For a provider whose endpoint returns the same events in a different order
    on every request (an Athos servlet does), which makes two fetches of the same
    address compare unequal and the ``test_sources.py -d`` double-fetch check
    fail on a difference that is not a change in the schedule.
    """

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        return sorted(records, key=lambda row: (row[0], row[1]))


_DAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


class CollapseWeeks(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Collapse a stream marked day by day into one row per week.

    For a provider that marks a whole collection *week* with an all-day event on
    each day of it (an alternating-week recycling calendar), where the schedule
    wants one collection per week, on the day the household is serviced. Each
    ``(date, key)`` row of a collapsed stream is grouped by the week it falls in,
    and one row per week is emitted, dated the day the week starts and shifted to
    the household's own weekday when ``day`` names a parameter that carries one.

    Rows of any other stream (a holiday-notice calendar sharing the feed list)
    pass through unchanged.

    Args:
        keys: the stream keys to collapse; ``None`` collapses every row.
        day: name of the config parameter holding the household's collection
            weekday, in any language ``recurrence.weekday`` knows. Unset (or the
            parameter empty) leaves each week on the day it starts. A value that
            is not a weekday raises ``SourceArgumentNotFoundWithSuggestions``.
        week_start: the day a week starts, ``0`` = Monday ... ``6`` = Sunday
            (default), which is how a US calendar week runs.
    """

    def __init__(
        self,
        keys: "Iterable[str] | None" = None,
        day: str | None = None,
        week_start: int = 6,
    ):
        self._keys = None if keys is None else frozenset(keys)
        self._day = day
        self._week_start = week_start

    def _offset(self, source: "BaseSource | None") -> int:
        if self._day is None or source is None:
            return 0
        value = source.params.get(self._day)
        if not value:
            return 0
        weekday = recurrence.weekday(str(value))
        if weekday is None:
            raise SourceArgumentNotFoundWithSuggestions(
                self._day, value, list(_DAY_NAMES)
            )
        return (weekday - self._week_start) % 7

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        offset = datetime.timedelta(days=self._offset(source))
        passed: list[tuple[datetime.date, str]] = []
        weeks: dict[str, set[datetime.date]] = {}
        for collection_date, key in records:
            if self._keys is not None and key not in self._keys:
                passed.append((collection_date, key))
                continue
            start = collection_date - datetime.timedelta(
                days=(collection_date.weekday() - self._week_start) % 7
            )
            weeks.setdefault(key, set()).add(start)
        collapsed = [
            (start + offset, key)
            for key, starts in weeks.items()
            for start in sorted(starts)
        ]
        return [*collapsed, *passed]


class RoundAreaSelector(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Keep the rows for this household's collection area, one area per round.

    For the municipal calendar that covers every collection area at once and
    tells them apart in the entry itself ("Restabfall 1", "Altpapier 5"), with
    the user supplying the area they are in for each round. Common in German
    districts, where the printed calendar assigns an Abfuhrbezirk per waste
    stream and one ICS feed serves the whole municipality. A surviving row is
    relabelled to its round alone, so the transformer's vocabulary stays the
    round names rather than every round/area combination::

        preprocess = preprocessors.RoundAreaSelector(
            rounds={"restabfall": "Restabfall", "altpapier": "Altpapier"},
            hint="check the PDF calendar for valid collection areas",
        )

    A round that never appears means the area number given for it is not one
    this calendar publishes, which is a wrong argument rather than an empty
    schedule, so it raises ``SourceArgumentNotFoundWithSuggestions`` naming that
    argument. The check runs over the whole feed, so this returns a list rather
    than streaming.

    Args:
        rounds: ``{config param name: round label}``. A row is kept when its
            round is one of these labels and its area equals
            ``str(params[name])``.
        pattern: regex matched against the entry, with named groups ``round``
            and ``area``. Defaults to a round name followed by a number.
        require: the param names whose round must appear, in the order they
            should be reported. Defaults to every key of ``rounds``. A required
            round whose param is unset (an optional field the user left empty)
            is not checked: that household simply does not take that stream.
        hint: the provider's own "where to find your area number" instruction,
            offered as the suggestion when a round is missing.
    """

    def __init__(
        self,
        *,
        rounds: Mapping[str, str],
        pattern: str = r"^(?P<round>.+?)\s+(?P<area>\d+)$",
        require: "Sequence[str] | None" = None,
        hint: str = "",
    ):
        self._rounds = dict(rounds)
        self._pattern = re.compile(pattern)
        self._require = tuple(rounds if require is None else require)
        self._hint = hint

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        params = source.params if source is not None else {}
        wanted = {label: str(params.get(name)) for name, label in self._rounds.items()}

        seen: set[str] = set()
        kept: list[tuple[datetime.date, str]] = []
        for collection_date, entry in records:
            match = self._pattern.match(str(entry).strip())
            if match is None:
                continue
            round_name = match.group("round")
            if wanted.get(round_name) != match.group("area"):
                continue
            seen.add(round_name)
            kept.append((collection_date, round_name))

        for name in self._require:
            if params.get(name) in (None, ""):
                continue
            if self._rounds[name] not in seen:
                raise SourceArgumentNotFoundWithSuggestions(
                    name, params.get(name), [self._hint] if self._hint else []
                )
        return kept


class HtmlGroupedDates(Preprocessor[list[Tag], "tuple[datetime.date, str]"]):
    """Expand per-round HTML containers into ``(date, key)`` rows.

    For a page that groups its dates *under* the round rather than beside it:
    one container element per waste type, identified by a CSS class, with the
    dates listed in repeated child elements beneath it. There is nothing on the
    dated child saying which round it belongs to, so the usual
    row-per-collection HTML transform does not fit.
    :class:`~waste_collection_schedule.parsers.HtmlParser` selects the
    containers and this reads the round off the container's class, pairing it
    with every date found beneath::

        parse = parsers.HtmlParser(".rest, .bio, .papier")
        preprocess = preprocessors.HtmlGroupedDates(
            keys=TYPE_MAP,
            date_pattern=r"\\d{2}\\.\\d{2}\\.\\d{4}",
            parse_date=date_parsers.for_format("%d.%m.%Y"),
        )
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    A container whose classes name no known round is skipped, as is a child
    element with no date in its text (a heading or a "no collections" note).

    Args:
        keys: the CSS class tokens that name a round. Pass the transformer's
            ``type_value_map`` directly; its keys are exactly that set.
        date_pattern: regex searched against each child's text. Its first
            capturing group is the date string, or the whole match when the
            pattern has no group.
        parse_date: callable turning that string into a ``datetime.date``.
        item_selector: CSS selector for the dated children within a container
            (default ``"li"``).
    """

    def __init__(
        self,
        *,
        keys: Iterable[str],
        date_pattern: str,
        parse_date: Callable[[str], datetime.date],
        item_selector: str = "li",
    ):
        self._keys = frozenset(keys)
        self._date_pattern = re.compile(date_pattern)
        self._parse_date = parse_date
        self._item_selector = item_selector

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        for container in records:
            classes = container.get("class") or []
            key = next((token for token in classes if token in self._keys), None)
            if key is None:
                continue
            for item in container.select(self._item_selector):
                match = self._date_pattern.search(item.get_text())
                if match:
                    yield self._parse_date(match.group(1 if match.groups() else 0)), key


class DateFields(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Expand a record whose fields each hold one round's date into rows.

    The record-level sibling of
    :class:`~waste_collection_schedule.parsers.KeyedDateListsParser`, for the
    provider that answers with one record per property and a field per round
    carrying that round's date: an ArcGIS feature with
    ``garbage_next_pickup_date`` and ``recycling_next_pickup_date``, a JSON
    object with a key per bin. Nothing inside the record says which round a
    field belongs to, so the field name is what names it::

        parse = ArcGisFeatureParser()
        preprocess = preprocessors.DateFields(
            fields={"garbage_next_pickup_date": "Garbage"},
            parse_date=_parse_date_from_text,
        )
        transform = ICSTransformer(type_value_map={"Garbage": GENERAL_WASTE})

    Rows come out grouped by record, in ``fields`` order. A field the record
    omits, and one whose value ``parse_date`` cannot read, contribute nothing,
    which is how such a provider spells "no collection scheduled for this
    round". A single record (a mapping rather than a list of them) is read as
    a list of one, for the API that answers one property with one object.

    Args:
        fields: ``{field name: round label}``. The label is what the
            transformer's ``type_value_map`` maps, so use the provider's own
            wording for the round rather than the field's spelling.
        parse_date: ``callable(value) -> date | None`` reading one field's
            date. Returning ``None`` drops that field's row, which is what lets
            a provider that states the date in a sentence ("The next garbage
            pickup date for this address is Monday, January 06") report the
            sentences it did not write.
        split: separator for a field that lists every date of its round
            (``"6/2, 20/2, 6/3"``) rather than the next one. Each non-empty part
            is parsed on its own and becomes its own row. A field holding a
            JSON list of dates is read the same way without it.
    """

    def __init__(
        self,
        *,
        fields: Mapping[str, str],
        parse_date: "Callable[[Any], datetime.date | None]",
        split: "str | None" = None,
    ):
        self._fields = dict(fields)
        self._parse_date = parse_date
        self._split = split

    def _values(self, value: Any) -> "list[Any]":
        if isinstance(value, (list, tuple)):
            return list(value)
        if self._split is None:
            return [value]
        parts = (part.strip() for part in str(value or "").split(self._split))
        return [part for part in parts if part]

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        if isinstance(records, Mapping):
            records = [records]
        for record in records:
            for field_name, key in self._fields.items():
                for value in self._values(record.get(field_name, "")):
                    collection_date = self._parse_date(value)
                    if collection_date is not None:
                        yield collection_date, key


class ExplodeList(Preprocessor[Any, Any]):
    """One record per element of a list-valued field.

    For a JSON API that nests a list inside each record rather than repeating
    the record: a service carrying all its dates (``{"Service": "Refuse",
    "collectionDate": ["01/10/2026", "15/10/2026"]}``), or a group carrying its
    collection records (``{"records": [{...}, {...}]}``)::

        parse = parsers.JsonParser("param2")
        preprocess = preprocessors.ExplodeList("collectionDate", into="date")
        transform = JsonTransformer(date_key="date", type_key="Service")

    With ``into``, each element is written into a copy of the record under that
    key, so the rest of the record (the service name) stays alongside it. Without
    ``into``, each element *is* the output record, for a group whose elements
    are complete records of their own::

        preprocess = preprocessors.ExplodeList("records")

    Several keys are read in order, so a next date and a list of later dates
    held in separate fields come out as one run. A key holding a single value
    rather than a list contributes that value; a missing, ``None`` or empty
    value contributes nothing.

    A key may also be a ``callable(record, source) -> list``, for a list that is
    not one field of the record but derived from it and the source's params (the
    codes of one sector out of a record holding every sector's)::

        preprocess = preprocessors.ExplodeList(_codes_for_sector, into="code")

    Args:
        keys: the field(s) holding the list, or callables deriving it.
        into: the field each element is written into, or ``None`` to yield the
            elements themselves.
    """

    def __init__(
        self,
        *keys: "str | Callable[[Any, BaseSource | None], Any]",
        into: "str | None" = None,
    ):
        if not keys:
            raise ValueError("ExplodeList needs at least one key")
        self._keys = keys
        self._into = into

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        if isinstance(records, Mapping):
            records = [records]
        for record in records or []:
            for key in self._keys:
                values = key(record, source) if callable(key) else record.get(key)
                if values in (None, "", []):
                    continue
                if not isinstance(values, (list, tuple)):
                    values = [values]
                for value in values:
                    yield value if self._into is None else {**record, self._into: value}


class SplitByFields(Preprocessor[Any, Mapping[str, Any]]):
    """Split one record into several same-shape records, one per source field.

    For a response that carries multiple collection values on one record,
    e.g. ``previousCollectionDate`` and ``nextCollectionDate``, this duplicates the
    record once per field and renames the chosen field to a single destination
    key so the normal transformer pipeline sees one value per record::

        parse = parsers.JsonParser(shape=list[dict])
        preprocess = preprocessors.SplitByFields(
            src_keys=("previousCollectionDate", "nextCollectionDate"),
            dst_key="date",
        )
        transform = JsonTransformer(date_key="date", type_key="featureType")

    The result keeps every other field in the record unchanged, removes the
    original source fields, and yields a copy with ``dst_key`` set to that field's
    value. Missing source values are skipped.

    Args:
        src_keys: field names whose values should be promoted into their own record.
        dst_key: the field name written into each output record.
    """

    def __init__(self, *, src_keys: Sequence[str], dst_key: str):
        self._src_keys = tuple(src_keys)
        self._dst_key = dst_key

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Mapping[str, Any]]:
        for record in records:
            base = {
                key: value for key, value in record.items() if key not in self._src_keys
            }
            for field_name in self._src_keys:
                value = record.get(field_name)
                if value is not None:
                    yield {**base, self._dst_key: value}


class ArgumentLookup(Preprocessor[Any, Any]):
    """Resolve a config argument against a table read out of the response.

    The shape behind every "which day is my street collected?" provider that
    publishes a list instead of an address API: the page names the rounds and
    their members, the user names their member, and the source has to match the
    two and say what the valid values were when it cannot. The matching and the
    "did you mean" error are :mod:`lookups`' job, so all the source supplies is
    the table::

        parse = parsers.HtmlParser("div.cpTabPanel")
        preprocess = Compose(
            preprocessors.ArgumentLookup(_street_weekdays, argument="street"),
            RecurrenceExpander(_describe),
        )

    Yields exactly one record, the resolved value (a weekday, a zone id, a list
    of weekdays: whatever the table maps to), so the stage after it describes one
    household's schedule rather than the whole town's. An argument that does not
    match raises ``SourceArgumentNotFoundWithSuggestions`` listing the table's
    keys, which is what the config flow shows the user.

    Args:
        table: ``callable(records, source) -> Mapping[str, V]`` building the
            lookup table from the parsed output. Key it the way the provider
            spells it: matching is case- and whitespace-insensitive, and the keys
            are what an unmatched argument is offered as suggestions.
        argument: the config param looked up, and the one blamed on a miss.
    """

    def __init__(
        self,
        table: "Callable[[Any, BaseSource | None], Mapping[str, Any]]",
        *,
        argument: str,
    ):
        self._table = table
        self._argument = argument

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        value = source.params.get(self._argument) if source is not None else None
        yield lookups.resolve(
            self._table(records, source), value, argument=self._argument
        )


class RequireRecords(Preprocessor[Any, Any]):
    """Reject an empty record stream, blaming a config argument.

    The record-level twin of
    :class:`~waste_collection_schedule.parsers.ArgumentGuard`, for the provider
    that answers an unknown town or street with HTTP 200 and an empty result
    set. ``RAISE_ON_EMPTY`` already turns that into an argument error, but only
    at the end of the pipeline and without saying what the valid values were.
    This raises as soon as the lookup comes back empty, offering the provider's
    own list of them::

        preprocess = Compose(
            RequireRecords(
                argument="commune",
                suggestions=retrievers.Suggestions(INDEX_URL, pick=_communes),
            ),
            Disambiguate(argument="quartier", key=_quartier),
        )

    Args:
        argument: the config param blamed for the empty result.
        suggestions: optional ``callable(source) -> Iterable[str]`` returning the
            valid values, usually one cheap extra request to the provider's own
            index. It runs only on the failure path, so a healthy fetch pays
            nothing for it. If it fails in turn, the plainer ``hint`` error is
            raised instead, so a second outage cannot hide the first error.
        hint: guidance shown when no suggestions are available.
    """

    def __init__(
        self,
        *,
        argument: str,
        suggestions: "Callable[[BaseSource | None], Iterable[str]] | None" = None,
        hint: str = "",
    ):
        self._argument = argument
        self._suggestions = suggestions
        self._hint = hint

    def __call__(self, records: Any, source: "BaseSource | None" = None) -> list[Any]:
        candidates = list(records or [])
        if not candidates:
            self._reject(source)
        return candidates

    def _reject(self, source: "BaseSource | None") -> None:
        value = source.params.get(self._argument) if source is not None else None
        if self._suggestions is not None:
            try:
                options = list(self._suggestions(source))
            except Exception as e:
                raise SourceArgumentNotFound(self._argument, value, self._hint) from e
            raise SourceArgumentNotFoundWithSuggestions(self._argument, value, options)
        raise SourceArgumentNotFound(self._argument, value, self._hint)


class Disambiguate(Preprocessor[Any, Any]):
    """Narrow several candidate records to the one the user named.

    For the lookup that answers with every variant of the place asked for: one
    row per district of a town, one per round of a street. A single candidate
    needs no further input and passes straight through, which is what keeps the
    extra argument optional for the many places that have only one. Several mean
    the user has to say which, so an unset argument raises
    ``SourceArgumentRequiredWithSuggestions`` and an unrecognised one
    ``SourceArgumentNotFoundWithSuggestions``, both listing the candidates::

        preprocess = Compose(
            Disambiguate(
                argument="quartier",
                key=lambda row: row.get("quartier"),
                reason="{commune} has multiple districts; please specify one.",
            ),
            RecurrenceExpander(_describe),
        )

    Yields exactly one record, so the stage after it describes one household's
    schedule rather than the whole town's. Matching is case- and
    whitespace-insensitive (:mod:`lookups`).

    Args:
        argument: the config param naming the candidate, and the one blamed.
        key: ``callable(record) -> str`` reading a candidate's name off a
            record. Its value is what the argument is matched against and what
            the suggestions list.
        reason: why the argument is needed, shown when it was not given. May
            reference the source's other params by name, as above.
    """

    def __init__(
        self,
        *,
        argument: str,
        key: Callable[[Any], Any],
        reason: str = "the lookup matched several candidates; please name one.",
    ):
        self._argument = argument
        self._key = key
        self._reason = reason

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        candidates = list(records or [])
        if len(candidates) == 1:
            yield candidates[0]
            return
        if not candidates:
            return

        params = source.params if source is not None else {}
        value = params.get(self._argument)
        table = {self._name(record): record for record in candidates}
        if value is None:
            raise SourceArgumentRequiredWithSuggestions(
                self._argument, self._reason.format(**params), sorted(table)
            )
        yield lookups.resolve(table, value, argument=self._argument)

    def _name(self, record: Any) -> str:
        value = self._key(record)
        return "" if value is None else str(value).strip()


class SelectExactMatch(Preprocessor[Any, Any]):
    """Keep the rows of the one entity an over-broad lookup was asked for.

    The companion to :class:`Disambiguate` for the query that cannot be narrowed
    server-side: an address ``LIKE 'x%'`` clause, a street-name search, any
    lookup whose own argument is a fragment. It usually matches one property and
    returns that property's several rows (one per bin, one per charge), but a
    short fragment can match several distinct properties at once, and the
    provider does not order them meaningfully, so picking one silently would give
    the user a neighbour's schedule::

        preprocess = Compose(
            SelectExactMatch(argument="address", key=lambda row: row["Address_full"]),
            RecurrenceExpander(_describe),
            Deduplicate(),
        )

    One entity matched means the fragment was unambiguous and every row passes
    through, which is what keeps a partial address usable. Several mean the
    argument has to name one of them outright: an argument equal to a matched
    entity (case- and whitespace-insensitively, :mod:`lookups`) selects that
    entity's rows, and anything else raises ``SourceArgAmbiguousWithSuggestions``
    listing what matched, so the user can copy the full name back into the
    config.

    Unlike :class:`Disambiguate` this yields *every* row of the chosen entity,
    not one record, because the rows are the entity's collection rounds rather
    than competing candidates. It also blames the argument that ran the query
    rather than a second one, so there is no "please also specify" state.

    Args:
        argument: the config param that ran the lookup, and the one blamed.
        key: ``callable(record) -> str`` reading the entity's full name off a
            row. Rows with no name are dropped; an empty result yields nothing,
            so pair this with ``RAISE_ON_EMPTY`` on an address source.
        max_suggestions: how many matched names to offer. A one-word fragment can
            match hundreds, and a list that long helps nobody.
    """

    def __init__(
        self,
        *,
        argument: str,
        key: Callable[[Any], Any],
        max_suggestions: int = 10,
    ):
        self._argument = argument
        self._key = key
        self._max_suggestions = max_suggestions

    def __call__(self, records: Any, source: "BaseSource | None" = None) -> list[Any]:
        named = [(self._name(record), record) for record in records or []]
        named = [(name, record) for name, record in named if name]
        matched = sorted({name for name, _ in named})
        if not matched:
            return []

        value = source.params.get(self._argument) if source is not None else None
        if len(matched) > 1:
            wanted = lookups.normalize_text(value)
            exact = [name for name in matched if lookups.normalize_text(name) == wanted]
            if not exact:
                raise SourceArgAmbiguousWithSuggestions(
                    self._argument, value, matched[: self._max_suggestions]
                )
            target = exact[0]
        else:
            target = matched[0]
        return [record for name, record in named if name == target]

    def _name(self, record: Any) -> str:
        value = self._key(record)
        return "" if value is None else str(value).strip()


class Deduplicate(Preprocessor[Any, Any]):
    """Drop repeated records, keeping the first occurrence and the input order.

    For a provider that publishes the same collection more than once: a printed
    calendar whose pages overlap at the month boundary, a postponement landing on
    a day that already has a collection, or two feeds merged server-side. Put it
    last in a :class:`Compose` so it sees the finished rows::

        preprocess = Compose(RecurrenceExpander(_describe), Deduplicate())

    Records must be hashable, which the usual ``(date, key)`` row is. For a
    record that is not (a JSON object), or whose repeats differ in fields the
    collection does not use (a job id), pass ``key``: ``callable(record)``
    returning what makes two records the same collection::

        preprocess = Deduplicate(key=lambda job: (job["start"][:10], job["bin"]))

    Args:
        key: optional ``callable(record) -> hashable``; the record itself by
            default.
    """

    def __init__(self, key: "Callable[[Any], Any] | None" = None):
        self._key = key

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        key = self._key
        seen: set[Any] = set()
        for record in records:
            marker = key(record) if key is not None else record
            if marker in seen:
                continue
            seen.add(marker)
            yield record


class PdfDayCell(NamedTuple):
    """One day cell of a printed calendar grid: its day number and its text.

    ``text`` is every text run the grid bound to this day, top of the cell
    first, joined by single spaces.
    """

    day: int
    text: str


class PdfColumn(NamedTuple):
    """One calendar column of a positioned-PDF page: its heading and its days.

    ``column`` is the column's position on the page, counting from zero at the
    left. ``header`` is its heading runs in page order (the month name, the year,
    whatever else is printed above the grid); ``cells`` are its day cells top to
    bottom.
    """

    page: int
    column: int
    header: tuple[str, ...]
    cells: tuple[PdfDayCell, ...]


class PdfCalendarColumns(Preprocessor["list[PdfRow]", PdfColumn]):
    """Group a positioned-PDF calendar into per-column day cells.

    For the printed month-grid calendar many municipalities publish: one or more
    month blocks per page, each with a heading and a grid of numbered day cells
    holding waste-type badges and the odd "collection suspended" note.
    :class:`~waste_collection_schedule.parsers.PdfTableParser` reads the page
    into positioned rows; this bins those runs into the calendar's own shape, so
    a source is left describing only what the badges and notes *mean*::

        parse = parsers.PdfTableParser(min_words=200)
        preprocess = Compose(
            preprocessors.PdfCalendarColumns(
                column_bounds=(300.0,),
                day_bands={0: (30.0, 66.0), 1: (340.0, 375.0)},
                header_y=845.0,
            ),
            RecurrenceExpander(_describe),   # column -> Schedule per collection
            Deduplicate(),
        )

    The binding rule is the one printed calendars obey: a day number anchors a
    cell, and every other run in the column belongs to the day whose number sits
    nearest it vertically. A column with no day numbers yields nothing, so a
    decorative or empty block costs the source no special casing.

    Args:
        column_bounds: the x positions splitting a page into columns, ascending.
            A page of two months side by side has one bound; a single-column
            calendar passes ``()``.
        day_bands: per column index, the ``(min, max)`` x range the day number
            occupies. The weekday abbreviation and the badges sit further right,
            so this is what separates the cell's anchor from its contents.
        header_y: runs above this y belong to the column heading, runs below to
            the grid. pdfminer's y grows upwards, so this is the baseline of the
            lowest heading line.
        day_range: the numbers accepted as a day anchor (default 1 to 31).
        day_pattern: for a grid that prints the day number and the rest of the
            cell in one run (``"02 Fr R"``), a regex matched (case-insensitively)
            at the start of a run inside the day band, its first group the day
            number. The text after the match stays in the cell. Unset, a day
            anchor is a run that is only digits.
    """

    def __init__(
        self,
        *,
        column_bounds: Sequence[float],
        day_bands: Mapping[int, tuple[float, float]],
        header_y: float,
        day_range: tuple[int, int] = (1, 31),
        day_pattern: "str | None" = None,
    ):
        self._column_bounds = list(column_bounds)
        self._day_bands = dict(day_bands)
        self._header_y = header_y
        self._day_range = day_range
        self._day_re = re.compile(day_pattern, re.IGNORECASE) if day_pattern else None

    def _column_of(self, x0: float) -> int:
        return bisect.bisect_right(self._column_bounds, x0)

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[PdfColumn]:
        rows = list(records)
        for page in sorted({row.page for row in rows}):
            page_rows = [row for row in rows if row.page == page]
            for index in sorted(self._day_bands):
                cells = self._cells(page_rows, index)
                if cells:
                    yield PdfColumn(
                        page=page,
                        column=index,
                        header=self._header(page_rows, index),
                        cells=cells,
                    )

    def _header(self, page_rows: "list[PdfRow]", index: int) -> tuple[str, ...]:
        return tuple(
            word.text
            for row in page_rows
            if row.y > self._header_y
            for word in row.words
            if self._column_of(word.x0) == index
        )

    def _cells(self, page_rows: "list[PdfRow]", index: int) -> tuple[PdfDayCell, ...]:
        low, high = self._day_bands[index]
        first_day, last_day = self._day_range
        anchors: list[tuple[float, int]] = []  # (y, day number)
        notes: list[tuple[float, str]] = []  # (y, text) of every other run
        for row in page_rows:
            if row.y >= self._header_y:
                continue
            for word in row.words:
                if self._column_of(word.x0) != index:
                    continue
                if low <= word.x0 <= high and self._day_re is not None:
                    match = self._day_re.match(word.text)
                    if match and first_day <= int(match.group(1)) <= last_day:
                        anchors.append((row.y, int(match.group(1))))
                        rest = word.text[match.end() :].strip()
                        if rest:
                            notes.append((row.y, rest))
                        continue
                if (
                    low <= word.x0 <= high
                    and word.text.isdigit()
                    and first_day <= int(word.text) <= last_day
                ):
                    anchors.append((row.y, int(word.text)))
                else:
                    notes.append((row.y, word.text))

        if not anchors:
            return ()
        anchors.sort(key=lambda anchor: -anchor[0])

        bound: dict[int, list[tuple[float, str]]] = {i: [] for i in range(len(anchors))}
        for note_y, text in notes:
            nearest = min(
                range(len(anchors)), key=lambda i: abs(anchors[i][0] - note_y)
            )
            bound[nearest].append((note_y, text))

        return tuple(
            PdfDayCell(
                day=day,
                text=" ".join(
                    text for _, text in sorted(bound[i], key=lambda pair: -pair[0])
                ),
            )
            for i, (_, day) in enumerate(anchors)
        )


_HEADING_WITH_YEAR = re.compile(r"(\S+)\s+\d{4}")


def _heading_month(text: str) -> "int | None":
    """The month a column heading names: "Januar", or "Januar 2027" with its year."""
    number = recurrence.month(text)
    if number is None and (match := _HEADING_WITH_YEAR.fullmatch(text.strip())):
        number = recurrence.month(match.group(1))
    return number


class PdfMonthColumns(Preprocessor["list[PdfRow]", "tuple[datetime.date, str]"]):
    """Read a months-side-by-side PDF calendar whose columns name their month.

    The sibling of :class:`PdfCalendarColumns` for the other way a printed
    calendar is laid out, and the other way a source can know its geometry.
    Where that one takes the column positions as measurements the source supplies
    and hands back day cells to interpret, this one *finds* the columns from the
    header row that prints the month names, and reads each day cell itself: a
    day number, and whichever round labels are printed beside it::

        parse = parsers.PdfTableParser(min_words=50)
        preprocess = preprocessors.PdfMonthColumns(
            labels=TYPE_MAP, year_pattern=r"Raccolta rifiuti (\\d{4})"
        )
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    Reach for it when the calendar shows a run of months across the page (a
    half-year per sheet is the usual print), which plain text extraction
    collapses into unreadable interleaved lines. Nothing about the page needs
    measuring: the month names are the column anchors, and a run of text belongs
    to the column whose month heading it sits nearest, splitting at the
    midpoints between adjacent headings.

    A heading may print its year beside the month name ("Januar 2027"); the
    year is not read from it (that is ``year_pattern``'s job).

    A page with fewer than two month names in any one row is skipped, since its
    columns cannot be located that way; use :class:`PdfCalendarColumns` for a
    calendar whose blocks are not headed by their month. Everything printed level
    with or above the first header row is the sheet's own furniture -- its title,
    and often a tail of the previous December carried over -- so it is ignored
    rather than binned into a column it does not belong to. A sheet printing a
    whole year as two bands (January to June above, July to December below, each
    headed by its month names) reads each row against the nearest header row
    above it.

    Args:
        labels: the round labels printed in the day cells, matched
            case-insensitively as substrings of the cell, in the order given.
            Pass the transformer's ``type_value_map`` directly.
        read_cell: for a calendar that prints codes rather than names, a
            ``callable(cell_text, source) -> Iterable[str]`` returning the labels
            a dated cell means, used instead of ``labels``. It receives the cell
            exactly as printed (case intact, runs joined by single spaces), and
            it may read ``source.params``, which is what a sheet serving several
            collection tours in one grid needs: the cell says ``B 1``/``B 2`` and
            only the resident's tour applies. Where the columns are, and which
            day a cell is, stay this preprocessor's job either way.
        day_pattern: regex locating the day number in a cell, matched against
            the cell text lowercased, its first group the number. Defaults to a
            day number followed by a three-letter weekday abbreviation, which is
            what a dated cell prints.
        year_pattern: a regex searched against the whole document, its first
            group the four-digit year the calendar is published for. Falls back
            to the current year when unset or unmatched.
    """

    def __init__(
        self,
        *,
        labels: Iterable[str] = (),
        read_cell: "Callable[[str, BaseSource | None], Iterable[str]] | None" = None,
        day_pattern: str = r"(\d{1,2})\s+[a-z]{3}",
        year_pattern: "str | None" = None,
    ):
        self._labels = {str(label).upper(): label for label in labels}
        self._read_cell = read_cell
        if not self._labels and read_cell is None:
            raise ValueError("PdfMonthColumns needs either labels or read_cell")
        self._day_re = re.compile(day_pattern)
        self._year_re = re.compile(year_pattern) if year_pattern else None

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        rows = list(records)
        year = self._document_year(rows)

        for page in sorted({row.page for row in rows}):
            page_rows = [row for row in rows if row.page == page]
            headers = self._month_columns(page_rows)
            if not headers:
                continue

            for row in page_rows:
                # Each row belongs to the nearest header row above it; the first
                # header row and anything above it is the sheet's heading.
                above = [header for header in headers if header[0] > row.y]
                if not above:
                    continue
                _, columns = min(above, key=lambda header: header[0])
                xs = [x for x, _ in columns]
                months = [month for _, month in columns]
                # A column owns everything up to the midpoint of the gap to the
                # next.
                mids = [(xs[i] + xs[i + 1]) / 2 for i in range(len(xs) - 1)]
                cells: dict[int, list[str]] = {}
                for word in row.words:
                    column = sum(1 for mid in mids if word.x0 >= mid)
                    cells.setdefault(column, []).append(word.text)
                for column, texts in cells.items():
                    chunk = " ".join(texts)
                    match = self._day_re.search(chunk.lower())
                    if match is None:
                        continue
                    try:
                        collection_date = datetime.date(
                            year, months[column], int(match.group(1))
                        )
                    except ValueError:
                        continue
                    for label in self._cell_labels(chunk, source):
                        yield collection_date, label

    def _cell_labels(self, chunk: str, source: "BaseSource | None") -> Iterable[str]:
        if self._read_cell is not None:
            return self._read_cell(chunk, source)
        upper_chunk = chunk.upper()
        return [label for upper, label in self._labels.items() if upper in upper_chunk]

    @staticmethod
    def _month_columns(
        page_rows: "list[PdfRow]",
    ) -> "list[tuple[float, list[tuple[float, int]]]]":
        """Every header row's y, and the (x, month) of each column it names."""
        headers = []
        for row in page_rows:
            found = [
                (word.x0, number)
                for word in row.words
                if (number := _heading_month(word.text)) is not None
            ]
            if len(found) >= 2:
                headers.append((row.y, sorted(found)))
        return headers

    def _document_year(self, rows: "list[PdfRow]") -> int:
        if self._year_re is not None:
            text = " ".join(word.text for row in rows for word in row.words)
            match = self._year_re.search(text)
            if match:
                return int(match.group(1))
        return datetime.date.today().year


# Italian weekday abbreviations, Monday first, as regexes ("Giov", "Sa" seen).
ITALIAN_WEEKDAYS = (
    r"lun(?:ed[iì])?",
    r"mar(?:ted[iì])?",
    r"mer(?:coled[iì])?",
    r"gio(?:v|ved[iì])?",
    r"ven(?:erd[iì])?",
    r"sa(?:b|bato)?",
    r"dom(?:enica)?",
)


class _DayCell(NamedTuple):
    x0: float
    y: float
    end: float
    day: int
    weekday: int
    text: str


class PdfMonthBlocks(Preprocessor["list[PdfRow]", "tuple[datetime.date, str]"]):
    """Read a PDF calendar of month blocks listing "day weekday rounds" cells.

    For the yearly leaflet that prints a few months side by side per page, each
    under its month name, and in each month every day as a line ("1 Lun SECCO",
    "16 Giov PLASTICA - VETRO"), often in two columns (1-15, 16-31)::

        parse = parsers.EachResponse(
            parsers.PdfTableParser(min_words=100),
            then=preprocessors.PdfMonthBlocks(labels=TYPE_MAP),
        )

    The printed weekday is what makes such a sheet reliable to read, so it is
    checked for every day rather than trusted to the layout:

    - A day cell is a day number with a weekday abbreviation right of it; the
      rounds are the words level with it up to the next cell to the right, plus
      any wrapped line printed below it within the cell.
    - The day columns under each row of month headings are found by clustering
      the cells' x positions, and split evenly among the headings left to right.
      A column count that does not divide evenly raises.
    - Each month block is dated by the one year (last, this or next) whose
      calendar matches every printed weekday, so a leaflet running March to
      February dates its January in the next year without being told. A block
      matching no year or several raises, as do blocks that are not in
      ascending month order across the document (unless ``any_order``) and a
      month read twice.

    Headings may carry the year ("Gennaio 2027") or be split by a drop cap
    ("F ebbraio"). Pages without day cells (a cover, a legend) are skipped; a
    page with day cells but no month heading, or a month block missing some of
    its days (a weekday spelling the regexes do not cover), raises
    ``ResponseShapeError``.

    Args:
        labels: the round labels printed in the cells, matched
            case-insensitively as whole words ("VERDE*" counts as VERDE). Pass
            the transformer's ``type_value_map`` directly.
        weekdays: seven regexes for the weekday abbreviations, Monday first,
            matched case-insensitively against the word after the day number.
            Defaults to Italian.
        column_gap: the horizontal gap (PDF points) between day cells that
            starts a new column.
        any_order: accept month blocks in any order across the document (a
            fold-out sheet printing October to December before January), still
            raising on a month read twice.
    """

    def __init__(
        self,
        *,
        labels: Iterable[str],
        weekdays: Sequence[str] = ITALIAN_WEEKDAYS,
        column_gap: float = 40.0,
        any_order: bool = False,
    ):
        self._labels = [
            (label, re.compile(rf"(?<!\w){re.escape(str(label))}(?!\w)", re.IGNORECASE))
            for label in labels
        ]
        if not self._labels:
            raise ValueError("PdfMonthBlocks needs at least one label")
        if len(weekdays) != 7:
            raise ValueError("weekdays needs seven abbreviations, Monday first")
        self._weekdays = [
            re.compile(rf"(?:{weekday})\.?", re.IGNORECASE) for weekday in weekdays
        ]
        self._gap = column_gap
        self._any_order = any_order

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        from waste_collection_schedule import response_shape

        name = response_shape.source_name(source)
        rows = list(records)
        today = datetime.date.today().year
        years = (today - 1, today, today + 1)
        found: list[tuple[datetime.date, str]] = []
        blocks_seen: list[tuple[int, int]] = []
        for page in sorted({row.page for row in rows}):
            words = [
                (word, row.y) for row in rows if row.page == page for word in row.words
            ]
            cells, used = self._cells(words)
            if not cells:
                continue
            rest = [
                (word, y) for index, (word, y) in enumerate(words) if index not in used
            ]
            bands = self._heading_bands(rest)
            response_shape.expect(
                bool(bands),
                source_name=name,
                detail=f"page {page + 1} has day cells but no month heading",
            )
            by_band: dict[float, list[_DayCell]] = {}
            for cell in cells:
                above = [band for band in bands if band > cell.y]
                response_shape.expect(
                    bool(above),
                    source_name=name,
                    detail=f"page {page + 1}: day {cell.day} is above every month heading",
                )
                by_band.setdefault(min(above), []).append(cell)
            for band in sorted(by_band, reverse=True):
                for (year, month), dated in self._months(
                    by_band[band], bands[band], rest, years, page, name
                ):
                    blocks_seen.append((year, month))
                    found.extend(dated)
        expected = sorted(set(blocks_seen))
        response_shape.expect(
            (sorted(blocks_seen) if self._any_order else blocks_seen) == expected,
            source_name=name,
            detail=f"month blocks out of order or repeated: {blocks_seen}",
        )
        return found

    def _weekday(self, token: str) -> "int | None":
        for index, pattern in enumerate(self._weekdays):
            if pattern.fullmatch(token):
                return index
        return None

    def _cells(
        self, words: "list[tuple[PdfWord, float]]"
    ) -> "tuple[list[_DayCell], set[int]]":
        """The day cells (number + weekday) of a page, and the words they used."""
        cells: list[_DayCell] = []
        used: set[int] = set()
        for index, (word, y) in enumerate(words):
            parts = word.text.split(None, 2)
            if not parts or not re.fullmatch(r"\d{1,2}", parts[0]):
                continue
            if len(parts) > 1:
                weekday = self._weekday(parts[1])
                if weekday is not None:
                    rest = parts[2] if len(parts) > 2 else ""
                    cells.append(
                        _DayCell(word.x0, y, word.x1, int(parts[0]), weekday, rest)
                    )
                    used.add(index)
                continue
            for other, (next_word, next_y) in enumerate(words):
                if (
                    other in used
                    or abs(next_y - y) > 4
                    # Kerning can overlap the boxes by a fraction of a point.
                    or not -1 <= next_word.x0 - word.x1 <= 12
                ):
                    continue
                next_parts = next_word.text.split(None, 1)
                weekday = self._weekday(next_parts[0]) if next_parts else None
                if weekday is not None:
                    rest = next_parts[1] if len(next_parts) > 1 else ""
                    cells.append(
                        _DayCell(word.x0, y, next_word.x1, int(parts[0]), weekday, rest)
                    )
                    used.update((index, other))
                    break
        return cells, used

    @staticmethod
    def _heading_bands(
        words: "list[tuple[PdfWord, float]]",
    ) -> "dict[float, list[tuple[float, int]]]":
        """Month headings grouped by line: {y: [(x0, month), ...]}."""
        headings: list[tuple[float, float, int]] = []
        for word, y in words:
            text = word.text.strip()
            named = re.fullmatch(r"(\S+)(?:\s+20\d\d)?", text)
            month = recurrence.month(named.group(1)) if named else None
            if month is None and 1 <= len(text) <= 2 and text[:1].isupper():
                # A drop cap printed apart from the rest of the name ("F ebbraio").
                for other, other_y in words:
                    if (
                        other is not word
                        and abs(other_y - y) < 12
                        and -2 <= other.x0 - word.x1 <= 8
                    ):
                        month = recurrence.month(text + other.text.split()[0])
                        if month is not None:
                            break
            if month is not None:
                headings.append((word.x0, y, month))
        bands: dict[float, list[tuple[float, int]]] = {}
        for x0, y, month in headings:
            key = next((band for band in bands if abs(band - y) < 15), y)
            bands.setdefault(key, []).append((x0, month))
        return bands

    def _months(
        self,
        cells: "list[_DayCell]",
        headings: "list[tuple[float, int]]",
        words: "list[tuple[PdfWord, float]]",
        years: tuple[int, ...],
        page: int,
        name: str,
    ) -> "Iterable[tuple[tuple[int, int], list[tuple[datetime.date, str]]]]":
        from waste_collection_schedule import response_shape

        months = [month for _, month in sorted(headings)]
        columns: list[list[float]] = []
        for x0 in sorted(cell.x0 for cell in cells):
            if columns and x0 - columns[-1][-1] <= self._gap:
                columns[-1].append(x0)
            else:
                columns.append([x0])
        response_shape.expect(
            len(columns) % len(months) == 0,
            source_name=name,
            detail=f"page {page + 1}: {len(columns)} day columns under "
            f"{len(months)} month headings",
        )
        per_month = len(columns) // len(months)
        starts = [column[0] for column in columns]

        def column_of(cell: _DayCell) -> int:
            return max(i for i, start in enumerate(starts) if cell.x0 >= start)

        # The line pitch between consecutive days of a column: a wrapped line
        # sits within it, a footnote or legend below the last day does not.
        ordered = sorted(cells, key=lambda cell: (column_of(cell), -cell.y))
        pitches = sorted(
            upper.y - lower.y
            for upper, lower in itertools.pairwise(ordered)
            if column_of(upper) == column_of(lower)
        )
        pitch = pitches[len(pitches) // 2] if pitches else 20.0
        blocks: dict[int, list[tuple[_DayCell, str]]] = {}
        for cell in cells:
            column = column_of(cell)
            stop = starts[column + 1] if column + 1 < len(starts) else float("inf")
            # Level with the day after its weekday, or wrapped onto the line below.
            text = " ".join(
                [cell.text]
                + [
                    word.text
                    for word, y in words
                    if cell.y - 0.75 * pitch < y <= cell.y + 4
                    and (
                        word.x0 >= cell.end - 1
                        if abs(y - cell.y) <= 4
                        else word.x0 >= cell.x0
                    )
                    and word.x0 < stop
                ]
            )
            blocks.setdefault(column // per_month, []).append((cell, text))
        for index in sorted(blocks):
            month, block = months[index], blocks[index]
            days = [cell.day for cell, _ in block]
            response_shape.expect(
                len(days) == len(set(days)),
                source_name=name,
                detail=f"page {page + 1}: a day is printed twice under month {month}",
                raw=sorted(days),
            )
            fits = [
                year
                for year in years
                if all(
                    cell.day <= calendar.monthrange(year, month)[1]
                    and datetime.date(year, month, cell.day).weekday() == cell.weekday
                    for cell, _ in block
                )
            ]
            response_shape.expect(
                len(fits) == 1,
                source_name=name,
                detail=f"page {page + 1}: the {len(block)} days under month {month} "
                f"match the weekdays of {fits or 'no year'} among {years}",
                raw=sorted((cell.day, cell.weekday) for cell, _ in block),
            )
            year = fits[0]
            # A weekday spelling the reader missed leaves days out of the block,
            # and their rounds would land on the day before: every day must be read.
            response_shape.expect(
                sorted(days) == list(range(1, calendar.monthrange(year, month)[1] + 1)),
                source_name=name,
                detail=f"page {page + 1}: month {month} is missing days",
                raw=sorted(days),
            )
            yield (
                (year, month),
                [
                    (datetime.date(year, month, cell.day), label)
                    for cell, text in block
                    for label, pattern in self._labels
                    if pattern.search(text)
                ],
            )


class PdfMonthRows(Preprocessor["list[PdfRow]", "tuple[datetime.date, str]"]):
    """Read a PDF table with one row per month and one column per round.

    The transposed sibling of :class:`PdfMonthColumns`, for the compact sheet
    many Polish and Slovenian providers print: a month name down the left, a
    column per waste round, and in each cell the collection days of that month
    as a list ("1,8,15,22,29", "6., 20.")::

        parse = parsers.PdfTableParser(min_words=30)
        preprocess = preprocessors.PdfMonthRows(
            labels=TYPE_MAP, year_pattern=r"w roku (20\\d\\d)"
        )
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    Plain text extraction runs such a row's cells together, so the cells are
    told apart by position. The column headings are found by the round labels
    they print: each label is searched (case-insensitively, as a whole word)
    in the heading runs above the table, and where a run holds several
    headings, a heading's span is estimated from its share of the run's text.
    A cell belongs to every heading whose span it overlaps, so a cell printed
    across two columns (one date list for two rounds collected together) dates
    both; a cell overlapping none goes to the nearest heading. Two cells
    printed so close that extraction merged them into one run
    ("3,17,31 3,10,17,24,31") are split again at the whitespace.

    A row is a table row when one of its runs is a month name (any supported
    language, see :func:`recurrence.month`); runs left of it (a sidebar address
    printed level with the table) are ignored. Heading lines met after a table
    start a new heading set, so a sheet printing the same table twice, or two
    tables one above the other, is read table by table.

    A table row met before any heading, and a ``year_pattern`` that does not
    match, raise ``ResponseShapeError``: the layout has changed.

    Args:
        labels: the round labels printed as column headings. Pass the
            transformer's ``type_value_map`` directly.
        year_pattern: regex searched against the document text (its runs joined
            by newlines), its first group the four-digit year.
        day_pattern: regex finding the day numbers in a cell.
        moved_pattern: optional regex for the footnotes moving a collection off
            a public holiday, which the table itself prints on the original day
            ("2. januar se nadomešča 3. januarja"). Every match moves that day's
            collections; named groups ``from_day``, ``from_month``, ``to_day``,
            ``to_month`` and optionally ``to_year`` (for a move into the
            previous year). Months may be names in any supported language.
    """

    def __init__(
        self,
        *,
        labels: Iterable[str],
        year_pattern: str,
        day_pattern: str = r"\d{1,2}",
        moved_pattern: "str | None" = None,
    ):
        self._labels = [
            (
                str(label),
                re.compile(rf"(?<!\w){re.escape(str(label))}(?!\w)", re.IGNORECASE),
            )
            for label in labels
        ]
        if not self._labels:
            raise ValueError("PdfMonthRows needs at least one label")
        self._year_re = re.compile(year_pattern)
        self._day_re = re.compile(day_pattern)
        self._moved_re = re.compile(moved_pattern) if moved_pattern else None

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        from waste_collection_schedule import response_shape

        rows = list(records)
        text = "\n".join(word.text for row in rows for word in row.words)
        match = self._year_re.search(text)
        response_shape.expect(
            match is not None,
            source_name=response_shape.source_name(source),
            detail=f"no year matching {self._year_re.pattern!r} in the PDF",
            raw=text[:500],
        )
        year = int(match.group(1)) if match else datetime.date.today().year
        moved = self._moved(text, year, source)
        for collection_date, label in self._table(rows, year, source):
            yield moved.get(collection_date, collection_date), label

    def _moved(
        self, text: str, year: int, source: "BaseSource | None"
    ) -> dict[datetime.date, datetime.date]:
        from waste_collection_schedule import response_shape

        moved: dict[datetime.date, datetime.date] = {}
        if self._moved_re is None:
            return moved
        for note in self._moved_re.finditer(text):
            groups = note.groupdict()
            months = (
                _month_number(groups["from_month"]),
                _month_number(groups["to_month"]),
            )
            response_shape.expect(
                None not in months,
                source_name=response_shape.source_name(source),
                detail=f"unreadable month in the note {note.group(0)!r}",
            )
            try:
                moved[datetime.date(year, months[0] or 0, int(groups["from_day"]))] = (
                    datetime.date(
                        int(groups.get("to_year") or year),
                        months[1] or 0,
                        int(groups["to_day"]),
                    )
                )
            except ValueError:
                continue
        return moved

    def _table(
        self, rows: "list[PdfRow]", year: int, source: "BaseSource | None"
    ) -> Iterable[tuple[datetime.date, str]]:
        from waste_collection_schedule import response_shape

        for page in sorted({row.page for row in rows}):
            headings: dict[str, tuple[float, float]] = {}
            in_table = False
            for row in sorted(
                (row for row in rows if row.page == page), key=lambda r: -r.y
            ):
                month_at = self._month_index(row)
                if month_at is None:
                    hits = self._headings_in(row)
                    if hits:
                        if in_table:
                            headings, in_table = {}, False
                        headings.update(hits)
                    continue
                month, index = month_at
                cells = [
                    w for w in row.words[index + 1 :] if self._day_re.search(w.text)
                ]
                if not cells:
                    continue
                response_shape.expect(
                    bool(headings),
                    source_name=response_shape.source_name(source),
                    detail="a month row precedes any column heading",
                    raw=" | ".join(w.text for w in row.words),
                )
                in_table = True
                for x0, x1, text in self._pieces(cells):
                    for label in self._columns_of(x0, x1, headings):
                        for day in self._day_re.findall(text):
                            try:
                                yield datetime.date(year, month, int(day)), label
                            except ValueError:
                                continue

    @staticmethod
    def _pieces(cells: "Iterable[PdfWord]") -> Iterable[tuple[float, float, str]]:
        # The PDF parser merges neighbouring cells printed close together
        # ("3,17,31 3,10,17,24,31"); split them again at the whitespace,
        # estimating each piece's position from its character offsets.
        for cell in cells:
            length = len(cell.text) or 1
            width = cell.x1 - cell.x0
            for piece in re.finditer(r"\S+", cell.text):
                yield (
                    cell.x0 + width * piece.start() / length,
                    cell.x0 + width * piece.end() / length,
                    piece.group(),
                )

    @staticmethod
    def _month_index(row: "PdfRow") -> "tuple[int, int] | None":
        for index, word in enumerate(row.words):
            month = recurrence.month(word.text.strip())
            if month is not None:
                return month, index
        return None

    def _headings_in(self, row: "PdfRow") -> dict[str, tuple[float, float]]:
        hits: dict[str, tuple[float, float]] = {}
        for word in row.words:
            length = len(word.text) or 1
            width = word.x1 - word.x0
            for label, pattern in self._labels:
                found = pattern.search(word.text)
                if found:
                    hits[label] = (
                        word.x0 + width * found.start() / length,
                        word.x0 + width * found.end() / length,
                    )
        return hits

    @staticmethod
    def _columns_of(
        x0: float, x1: float, headings: Mapping[str, tuple[float, float]]
    ) -> list[str]:
        overlapping = [
            label
            for label, (h0, h1) in headings.items()
            if min(x1, h1) - max(x0, h0) > 0
        ]
        if overlapping:
            return overlapping
        centre = (x0 + x1) / 2
        return [
            min(
                headings,
                key=lambda label: abs(
                    (headings[label][0] + headings[label][1]) / 2 - centre
                ),
            )
        ]


class TextGroupedDates(Preprocessor[str, "tuple[datetime.date, str]"]):
    """Expand a labelled plain-text schedule into ``(date, key)`` rows.

    The plain-text sibling of :class:`HtmlGroupedDates`, for a document with no
    markup to select on: a PDF text layer, or a text calendar, where a round's
    label introduces a run of dates and the next label ends it. A row whose
    dates wrap across several extracted lines is still captured as one segment,
    which is what makes this work on PDF text where the line breaks are an
    artefact of extraction rather than of the table::

        parse = parsers.PdfTextParser(min_chars=200)
        preprocess = preprocessors.TextGroupedDates(
            keys=TYPE_MAP,
            date_pattern=r"\\b(?P<month>\\d{2})\\.(?P<day>\\d{2})\\.",
            year_pattern=r"(\\d{4})\\.\\s*évi",
        )
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    Text before the first label is ignored, as is a date that does not name a
    real day (a "31.11." typo, or a stray number pair that matched the pattern).

    Args:
        keys: the labels that introduce a round's dates, matched verbatim and
            case-sensitively, longest first so one label may contain another.
            Pass the transformer's ``type_value_map`` directly; its keys are
            exactly that set.
        date_pattern: regex scanned across each segment. It must carry named
            groups ``day`` and ``month``, and may carry ``year`` when the
            document dates each cell in full. ``month`` may match a number or a
            month name ("October", "Oktober"), resolved in any supported
            language.
        year_pattern: for the usual per-year calendar whose cells omit the year
            and whose heading states it once: a regex searched against the whole
            document, its first group the four-digit year. Falls back to the
            current year when unset or unmatched, which is what a calendar
            published for the year in progress means.
        end_pattern: optional regex ending the schedule: the text from its
            first match after the first label on is ignored, for a footer that
            happens to contain date-like numbers, or a document that prints its
            schedule twice (a fold-out leaflet's two copies, which need not be
            extracted in the same order). A document it does not match raises
            ``ResponseShapeError``: the layout has changed.
    """

    def __init__(
        self,
        *,
        keys: Iterable[str],
        date_pattern: str,
        year_pattern: "str | None" = None,
        end_pattern: "str | None" = None,
    ):
        labels = sorted(keys, key=len, reverse=True)
        if not labels:
            raise ValueError("TextGroupedDates needs at least one key")
        self._label_re = re.compile(
            "(" + "|".join(re.escape(label) for label in labels) + ")"
        )
        self._date_re = re.compile(date_pattern)
        missing = {"day", "month"} - set(self._date_re.groupindex)
        if missing:
            raise ValueError(
                f"date_pattern is missing the named group(s) {sorted(missing)}"
            )
        self._year_re = re.compile(year_pattern) if year_pattern else None
        self._end_re = re.compile(end_pattern) if end_pattern else None

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        text: str = records
        year = self._document_year(text)
        labels = list(self._label_re.finditer(text))
        if self._end_re is not None and labels:
            from waste_collection_schedule import response_shape

            stop = self._end_re.search(text, labels[0].end())
            response_shape.expect(
                stop is not None,
                source_name=response_shape.source_name(source),
                detail=f"no end of the schedule ({self._end_re.pattern!r}) found",
                raw=text[:500],
            )
            if stop is not None:
                text = text[: stop.start()]
                labels = [label for label in labels if label.end() <= len(text)]
        for index, label in enumerate(labels):
            start = label.end()
            end = labels[index + 1].start() if index + 1 < len(labels) else len(text)
            for match in self._date_re.finditer(text[start:end]):
                collection_date = _date_from_groups(match.groupdict(), year)
                if collection_date is not None:
                    yield collection_date, label.group(1)

    def _document_year(self, text: str) -> int:
        if self._year_re is not None:
            match = self._year_re.search(text)
            if match:
                return int(match.group(1))
        return datetime.date.today().year


# English month abbreviations. recurrence.month() deliberately indexes only
# full names (abbreviations collide across languages when a word could be a
# weekday or a month), but a value already captured as a month is unambiguous,
# and English pages mix the forms ("Tuesday 29 Sep 2026, Tuesday 06 October").
_EN_MONTH_ABBREVIATIONS = {
    name: number
    for number, names in enumerate(
        (
            ("jan",),
            ("feb",),
            ("mar",),
            ("apr",),
            ("may",),
            ("jun",),
            ("jul",),
            ("aug",),
            ("sep", "sept"),
            ("oct",),
            ("nov",),
            ("dec",),
        ),
        start=1,
    )
    for name in names
}


# A grid cell's word: one day ("5", "5,", "5.") or several run together
# ("2,16,30", "2.,"), but never a year or a street number such as "1/A".
_GRID_DAYS = re.compile(r"\d{1,2}\.?(?:,\d{1,2}\.?)*,?")
# The same, typed carelessly: ",29", "4.18", "5,12,,19", "2,3O" (a letter O).
_LOOSE_GRID_DAYS = re.compile(r"[.,]?\d[\dO]?(?:[.,]+\d[\dO]?)*[.,]*")


class GridBlock(NamedTuple):
    """One block of a :class:`PdfRoundMonthGrid` table.

    ``year`` is the document's year, ``page`` and ``top`` (the PDF y of the
    block's first row label, larger = higher) place it, ``side_text`` is what
    the table prints left of the row labels for this block (an area's street
    list), one text line per line top to bottom, and ``rows`` are its
    ``(date, label)`` records in page order.
    """

    year: int
    page: int
    top: float
    side_text: str
    rows: list[tuple[datetime.date, str]]


class PdfMonthGridRow(NamedTuple):
    """One PDF month-grid row with its left-hand label and dated cells."""

    year: int
    page: int
    y: float
    column_count: int
    label: str
    cells: list[tuple[int, datetime.date]]


class PdfMonthDayGrid(Preprocessor["list[PdfWordLayout]", PdfMonthGridRow]):
    """Read a PDF grid whose rows list collection days under month headings.

    Month columns are identified by their headings and day values by position;
    text to the left of the first month column is collected as that row's
    label. The source remains responsible for interpreting the label and
    column indexes.
    """

    def __init__(
        self,
        *,
        year_pattern: str,
        month_locale: str | None = None,
        column_counts: Sequence[int] = (12,),
        label_x: tuple[float, float] | None = None,
        label_margin: float = 20.0,
        column_tolerance: float = 35.0,
        row_tolerance: float = 3.0,
        header_tolerance: float = 2.0,
        header_gap: float = 5.0,
    ):
        if not column_counts or any(count < 1 for count in column_counts):
            raise ValueError("column_counts must contain positive integers")
        self._year_re = re.compile(year_pattern)
        self._month_locale = month_locale
        self._column_counts = frozenset(column_counts)
        self._label_x = label_x
        self._label_margin = label_margin
        self._column_tolerance = column_tolerance
        self._row_tolerance = row_tolerance
        self._header_tolerance = header_tolerance
        self._header_gap = header_gap

    def __call__(
        self, records: "list[PdfWordLayout]", source: "BaseSource | None" = None
    ) -> list[PdfMonthGridRow]:
        from waste_collection_schedule import response_shape

        rows: list[PdfMonthGridRow] = []
        for layout in records:
            text = "\n".join(line.text for line in layout.lines)
            match = self._year_re.search(text)
            response_shape.expect(
                match is not None,
                source_name=response_shape.source_name(source),
                detail=f"no year matching {self._year_re.pattern!r} in the PDF",
                raw=text[:500],
            )
            year = int(match.group(1)) if match else datetime.date.today().year
            found_header = False
            for page in sorted({word.page for word in layout.words}):
                page_rows = self._page(layout, page, year, source)
                if page_rows is not None:
                    found_header = True
                    rows.extend(page_rows)
            response_shape.expect(
                found_header,
                source_name=response_shape.source_name(source),
                detail="no supported month-heading row in the PDF",
                raw=text[:500],
            )
        return rows

    def _page(
        self,
        layout: "PdfWordLayout",
        page: int,
        year: int,
        source: "BaseSource | None",
    ) -> list[PdfMonthGridRow] | None:
        from waste_collection_schedule import response_shape

        words = [word for word in layout.words if word.page == page]
        month_words = [
            (word, month)
            for word in words
            if (month := recurrence.month(word.text, locale=self._month_locale))
        ]
        header_rows: list[tuple[float, list[tuple[float, int]]]] = []
        for word, _month in sorted(month_words, key=lambda item: -item[0].y):
            columns = [
                (other.x, month)
                for other, month in month_words
                if abs(other.y - word.y) <= self._header_tolerance
            ]
            if len(columns) in self._column_counts:
                header_rows.append((word.y, sorted(columns)))
        if not header_rows:
            return None

        header_y, months = max(header_rows, key=lambda item: item[0])
        first_x = months[0][0]
        candidates: list[tuple[Any, int]] = []
        for word in words:
            if (
                not _GRID_DAYS.fullmatch(word.text)
                or word.y >= header_y - self._header_gap
            ):
                continue
            column_index = min(
                range(len(months)), key=lambda index: abs(months[index][0] - word.x)
            )
            if abs(months[column_index][0] - word.x) <= self._column_tolerance:
                candidates.append((word, column_index))

        grouped_rows: list[list[tuple[Any, int]]] = []
        for item in sorted(candidates, key=lambda candidate: -candidate[0].y):
            if (
                not grouped_rows
                or abs(item[0].y - grouped_rows[-1][0][0].y) > self._row_tolerance
            ):
                grouped_rows.append([item])
            else:
                grouped_rows[-1].append(item)
        if not grouped_rows:
            response_shape.expect(
                False,
                source_name=response_shape.source_name(source),
                detail="no day cells below the month headings in the PDF",
                raw="\n".join(line.text for line in layout.lines if line.page == page),
            )
            return []

        row_centres = [
            sum(word.y for word, _ in row) / len(row) for row in grouped_rows
        ]
        page_rows: list[PdfMonthGridRow] = []
        for row_index, (row, row_y) in enumerate(
            zip(grouped_rows, row_centres, strict=True)
        ):
            top = (
                (header_y + row_y) / 2
                if row_index == 0
                else (row_centres[row_index - 1] + row_y) / 2
            )
            bottom = (
                (row_y + row_centres[row_index + 1]) / 2
                if row_index + 1 < len(row_centres)
                else float("-inf")
            )
            label_left, label_right = self._label_x or (
                float("-inf"),
                first_x - self._label_margin,
            )
            label = "\n".join(
                line.text
                for line in sorted(
                    (
                        line
                        for line in layout.lines
                        if line.page == page
                        and label_left <= line.x <= label_right
                        and bottom < line.y <= top
                    ),
                    key=lambda line: (-line.y, line.x),
                )
            )
            cells: list[tuple[int, datetime.date]] = []
            for word, column_index in row:
                month = months[column_index][1]
                for day_text in re.findall(r"\d+", word.text):
                    try:
                        collection_date = datetime.date(year, month, int(day_text))
                    except ValueError:
                        response_shape.expect(
                            False,
                            source_name=response_shape.source_name(source),
                            detail=(
                                f"day {day_text} binned into month {month} in the PDF"
                            ),
                        )
                        continue
                    cells.append((column_index, collection_date))
            page_rows.append(
                PdfMonthGridRow(year, page, row_y, len(months), label, cells)
            )
        return page_rows


class PdfRoundMonthGrid(Preprocessor["list[PdfWordLayout]", GridBlock]):
    """Read a PDF table with one row per round and one column per month.

    The layout many Polish municipalities export from a spreadsheet: a header
    row of the twelve months (names in any supported language, or Roman
    numerals), a waste-round label at the left of each row, and in each cell
    that month's collection days ("5, 19"). The table usually repeats in
    blocks, one per area, each starting with the same round (the mixed waste
    row) and often carrying the area's street list in a cell to the left::

        parse = parsers.EachResponse(
            parsers.PdfWordLayoutParser(min_words=200),
            then=preprocessors.PdfRoundMonthGrid(
                labels=_label, block_start=MIXED, year_pattern=r"OD 01\\.01\\.(20\\d\\d)",
                side_margin=150,
            ),
        )
        preprocess = staticmethod(_select)   # pick the block for the address

    A cell's word may carry one day ("5", "5,", "12.") or several run together
    ("3,17,31"). Empty cells (a seasonal round) are simply missing, so a day is not placed
    by its order in the row but by position: it belongs to the nearest row
    label (vertically, within ``row_tolerance``) and the nearest month column
    (horizontally). The header is the topmost row holding all twelve months
    exactly once, so a street such as "3 Maja" lower down cannot be mistaken
    for it. Each page of each document is read on its own; a page without a
    month header is skipped.

    Returns one :class:`GridBlock` per block, in page order; choosing the
    block (by its index, its ``side_text``, or merging several documents) is
    the source's selection step. A document without a month header on any
    page, or whose year does not match ``year_pattern``, raises
    ``ResponseShapeError``: the layout has changed.

    Args:
        labels: names the round of a text line: ``callable(text) -> label
            | None``, or a mapping from the line's text (compared with
            :func:`lookups.normalize_loose`) to the label.
        block_start: the label whose row starts a new block. Rows above the
            first one form the first block.
        year_pattern: regex searched against the document's text lines (joined
            by newlines), its first group the four-digit year.
        roman_months: the month header prints Roman numerals ("I" ... "XII")
            instead of month names (read with ``recurrence.month(...,
            roman=True)``).
        label_x: optional ``(left, right)`` x range a label line's centre must lie in.
        stop_pattern: optional regex (matched against a word's
            :func:`lookups.normalize_loose` text) marking the end of the table,
            e.g. the heading of a second table printed below it; only words
            above the topmost match below the header are read.
        day_margin: how far (in points) left of the first month column's centre
            a day may sit.
        header_gap: how far below the header row a day or side text must start.
        row_tolerance: the largest vertical distance between a day and its row
            label; ``None`` for no limit.
        side_margin: collect ``side_text`` from the text lines at least this far
            left of the first month column's centre; ``None`` to skip it.
        side_band: ``(above, below)``: a block's side text runs from this far
            above its first row label down to this far above the next block's.
        loose_days: also read days typed carelessly in a cell: ",29" (after "15 "),
            "4.18", "5,12,,19" and "2,3O" with a letter O. Without it such a word
            is skipped.
    """

    def __init__(
        self,
        *,
        labels: "Callable[[str], str | None] | Mapping[str, str]",
        block_start: str,
        year_pattern: str,
        roman_months: bool = False,
        label_x: "tuple[float, float] | None" = None,
        stop_pattern: "str | None" = None,
        day_margin: float = 25.0,
        header_gap: float = 5.0,
        row_tolerance: "float | None" = 12.0,
        side_margin: "float | None" = None,
        side_band: tuple[float, float] = (15.0, 8.0),
        loose_days: bool = False,
    ):
        self._days_re = _LOOSE_GRID_DAYS if loose_days else _GRID_DAYS
        if callable(labels):
            self._classify = labels
        else:
            by_name = {
                lookups.normalize_loose(key): value for key, value in labels.items()
            }

            def classify(text: str) -> "str | None":
                return by_name.get(lookups.normalize_loose(text))

            self._classify = classify
        self._block_start = block_start
        self._year_re = re.compile(year_pattern)
        self._roman = roman_months
        self._label_x = label_x
        self._stop_re = re.compile(stop_pattern) if stop_pattern else None
        self._day_margin = day_margin
        self._header_gap = header_gap
        self._row_tolerance = row_tolerance
        self._side_margin = side_margin
        self._side_band = side_band

    def _month(self, text: str) -> "int | None":
        return recurrence.month(text, roman=self._roman)

    def __call__(
        self, records: "list[PdfWordLayout]", source: "BaseSource | None" = None
    ) -> list[GridBlock]:
        from waste_collection_schedule import response_shape

        blocks: list[GridBlock] = []
        for layout in records:
            text = "\n".join(line.text for line in layout.lines)
            match = self._year_re.search(text)
            response_shape.expect(
                match is not None,
                source_name=response_shape.source_name(source),
                detail=f"no year matching {self._year_re.pattern!r} in the PDF",
                raw=text[:500],
            )
            year = int(match.group(1)) if match else datetime.date.today().year
            found = False
            for page in sorted({word.page for word in layout.words}):
                page_blocks = self._page(layout, page, year, source)
                if page_blocks is not None:
                    found = True
                    blocks.extend(page_blocks)
            response_shape.expect(
                found,
                source_name=response_shape.source_name(source),
                detail="no row of twelve month headings in the PDF",
                raw=text[:500],
            )
        return blocks

    def _header(
        self, words: list[Any]
    ) -> "tuple[float, list[tuple[float, int]]] | None":
        named = [(word, month) for word in words if (month := self._month(word.text))]
        for word, _ in sorted(named, key=lambda item: -item[0].y):
            row = [
                (other.x, month) for other, month in named if abs(other.y - word.y) < 2
            ]
            if len(row) == 12 and len({month for _, month in row}) == 12:
                return word.y, sorted(row)
        return None

    def _page(
        self, layout: "PdfWordLayout", page: int, year: int, source: "BaseSource | None"
    ) -> "list[GridBlock] | None":
        from waste_collection_schedule import response_shape

        words = [word for word in layout.words if word.page == page]
        header = self._header(words)
        if header is None:
            return None
        header_y, months = header
        first_x = months[0][0]
        floor = max(
            (
                word.y
                for word in words
                if self._stop_re is not None
                and word.y < header_y
                and self._stop_re.search(lookups.normalize_loose(word.text))
            ),
            default=float("-inf"),
        )

        labels = sorted(
            (
                (line.y, label)
                for line in layout.lines
                if line.page == page
                and floor < line.y < header_y
                and (
                    self._label_x is None
                    or self._label_x[0] <= line.x <= self._label_x[1]
                )
                and (label := self._classify(line.text))
            ),
            key=lambda item: -item[0],
        )
        if not labels:
            return []

        # Split the rows into blocks at each block-start row.
        block_of: list[int] = []
        tops: list[float] = []
        for y, label in labels:
            if label == self._block_start or not tops:
                tops.append(y)
            block_of.append(len(tops) - 1)
        rows: list[list[tuple[datetime.date, str]]] = [[] for _ in tops]

        for word in words:
            days = self._days_re.fullmatch(word.text)
            if not (
                days
                and word.x > first_x - self._day_margin
                and floor < word.y < header_y - self._header_gap
            ):
                continue
            index = min(range(len(labels)), key=lambda i: abs(labels[i][0] - word.y))
            label_y, label = labels[index]
            if (
                self._row_tolerance is not None
                and abs(label_y - word.y) > self._row_tolerance
            ):
                continue
            _, month = min(months, key=lambda column: abs(column[0] - word.x))
            for day in re.findall(r"\d+", days.group(0).replace("O", "0")):
                try:
                    collection_date = datetime.date(year, month, int(day))
                except ValueError:
                    response_shape.expect(
                        False,
                        source_name=response_shape.source_name(source),
                        detail=f"day {day} binned into month {month}",
                    )
                    continue
                rows[block_of[index]].append((collection_date, label))

        return [
            GridBlock(
                year,
                page,
                top,
                self._side_text(layout, page, tops, i, header_y, first_x),
                rows[i],
            )
            for i, top in enumerate(tops)
        ]

    def _side_text(
        self,
        layout: "PdfWordLayout",
        page: int,
        tops: list[float],
        index: int,
        header_y: float,
        first_x: float,
    ) -> str:
        if self._side_margin is None:
            return ""
        above, below = self._side_band
        top = min(tops[index] + above, header_y - self._header_gap)
        bottom = tops[index + 1] + below if index + 1 < len(tops) else float("-inf")
        return "\n".join(
            line.text
            for line in sorted(layout.lines, key=lambda line: -line.y)
            if line.page == page
            and bottom < line.y <= top
            and line.x < first_x - self._side_margin
            and not re.fullmatch(r"\d+", line.text)
        )


def _month_number(value: "str | None") -> "int | None":
    """A month written as a number, a name in any supported language, or an
    English abbreviation ("Sep")."""
    text = str(value or "").strip()
    if text.isdigit():
        number = int(text)
        return number if 1 <= number <= 12 else None
    return recurrence.month(text) or _EN_MONTH_ABBREVIATIONS.get(
        text.rstrip(".").lower()
    )


class TextDatedBlocks(Preprocessor[str, "tuple[datetime.date, str]"]):
    """Expand a plain-text "a date, then its rounds" schedule into rows.

    The mirror image of :class:`TextGroupedDates`. There, a round's label
    introduces the run of dates it is collected on; here a date heads a block
    and the rounds collected that day are listed beneath it, one per line. That
    is what a per-address schedule printed as a diary looks like, and what a PDF
    generator emits when it renders one day at a time::

        parse = parsers.PdfTextParser(min_chars=100)
        preprocess = preprocessors.TextDatedBlocks(
            block_pattern=(
                r"\\w+\\n(?P<day>\\d+)\\s(?P<month>\\w+)\\n"
                r"(?P<labels>[\\w\\s\\-]+?)(?=\\n\\w+\\n\\d+\\s\\w+|$)"
            ),
            year_pattern=r"Data generowania:\\s(\\d{4})-\\d{2}-\\d{2}",
            normalise=str.capitalize,
        )
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    Such a schedule is nearly always printed without the year, and runs over a
    year boundary if it is long enough. Blocks come out in the document's own
    (chronological) order, so a month earlier than the one before it is the
    calendar turning over: ``roll_year`` reads it that way, which is what keeps
    a December-to-January listing on the right side of New Year.

    A block whose month does not resolve, and a block naming a day that month
    does not have, are skipped rather than failing the fetch.

    Args:
        block_pattern: regex found repeatedly across the document, one match per
            dated block. It must carry the named groups ``day``, ``month`` and
            ``labels``, and may carry ``year`` for a document that dates each
            block in full. ``month`` may be a number or a month name in any
            supported language (:func:`recurrence.month` resolves it, including
            the inflected forms a date reads in, e.g. Polish "lipca").
        label_separator: regex splitting the ``labels`` group into the
            individual round names (default: a newline or a comma).
        normalise: optional ``callable(str) -> str`` applied to each label after
            it is stripped. The transformer matches its ``type_value_map``
            case-insensitively, so this is only needed where the label's case
            survives into the output, i.e. for a round the shared vocabulary
            does not resolve and whose text is therefore preserved verbatim.
        year_pattern: a regex searched against the whole document, its first
            group the four-digit year the schedule starts in. Falls back to the
            current year when unset or unmatched.
        roll_year: whether a month earlier than the previous block's advances
            the year (default True). Turn it off for a document that cannot span
            a year boundary, or one whose blocks are not in date order.
    """

    def __init__(
        self,
        *,
        block_pattern: str,
        label_separator: str = r"[\n,]",
        normalise: "Callable[[str], str] | None" = None,
        year_pattern: "str | None" = None,
        roll_year: bool = True,
    ):
        self._block_re = re.compile(block_pattern)
        missing = {"day", "month", "labels"} - set(self._block_re.groupindex)
        if missing:
            raise ValueError(
                f"block_pattern is missing the named group(s) {sorted(missing)}"
            )
        self._label_re = re.compile(label_separator)
        self._normalise = normalise
        self._year_re = re.compile(year_pattern) if year_pattern else None
        self._roll_year = roll_year

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        text = str(records)
        year = self._document_year(text)
        previous: int | None = None

        for block in self._block_re.finditer(text):
            groups = block.groupdict()
            month = _month_number(groups.get("month"))
            if month is None:
                continue
            if self._roll_year and previous is not None and previous > month:
                year += 1
            previous = month
            try:
                collection_date = datetime.date(
                    int(groups.get("year") or year), month, int(groups["day"])
                )
            except ValueError:
                continue
            for raw in self._label_re.split(groups.get("labels") or ""):
                label = raw.strip()
                if self._normalise is not None:
                    label = self._normalise(label)
                if label:
                    yield collection_date, label

    def _document_year(self, text: str) -> int:
        if self._year_re is not None:
            match = self._year_re.search(text)
            if match:
                return int(match.group(1))
        return datetime.date.today().year


_TNB_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?:\.(20\d{2}))?(?![\d])")
_TNB_NUMBERS = re.compile(r"[ \t:]*(\d+[a-z]?(?:\s*,\s*\d+[a-z]?)*)")


def _fold_text(text: str) -> str:
    """Casefold and drop accents, keeping punctuation and line breaks."""
    text = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L"))
    text = "".join(char for char in text if not unicodedata.combining(char)).casefold()
    # A Polish ordinal: "1-go Maja" is "1 Maja".
    return re.sub(r"(?<=\d)-?go\b", "", text)


def _name_word(word: str) -> str:
    """A first name, also matching its initial ("J." for "Józefa")."""
    if len(word) == 1:
        return re.escape(word) + r"\w*"
    return f"(?:{re.escape(word)}|{re.escape(word[0])}(?=\\.))"


@dataclass
class _NamedBlock:
    keys: tuple[str, ...]
    names: list[str] = field(default_factory=list)
    dates: list[tuple[int, int, int | None]] = field(default_factory=list)
    weekdays: set[int] = field(default_factory=set)


class TextNamedBlocks(Preprocessor[str, "tuple[datetime.date, str]"]):
    """Read a plain-text schedule of "these streets (or villages): these dates".

    For the municipal PDF that lists, per waste fraction, blocks of place
    names (comma separated, or one per line) each followed by its collection
    dates ("STYCZEŃ 02.01., 16.01.", "16.03.2026") or by a weekday
    ("PONIEDZIAŁEK", collected every week)::

        parse = parsers.PdfTextParser(min_chars=500)
        preprocess = preprocessors.TextNamedBlocks(
            sections={r"ODPADY ZMIESZANE": "Mixed", r"WIELKOGABARYTOWYCH": "Bulky"},
            name="street",
            holidays=lambda year: holidays.country_holidays("PL", years=year),
        )

    ``sections`` maps a heading regex to the key (or keys) of the rows the text
    after it yields, up to the next heading; text before the first heading is
    ignored, and a heading found inside a longer one already matched there is
    not a heading of its own. A block is the run of name lines up to its
    schedule lines; a line ending in a weekday carries both. A block whose
    dates pick up the months where the block before it stopped is that block's
    table row continued on the next page, and is read as one.

    The user's name matches a whole entry of a block, case and accents
    ignored. An entry followed by house numbers ("LIPOWA: 1, 5, 7", "SŁUBICKA
    60") matches only an address whose ``number`` param is one of them.

    Dates without a year take the first ``20xx`` in the document (or
    ``year_pattern``'s first group). A weekday yields that weekday of every
    week of that year; ``holidays`` (``callable(year) -> dates``) moves one
    falling on a holiday to the next working day.

    Args:
        sections: heading regex (case-insensitive) -> key or keys.
        name: the source param holding the street or place name, or a
            ``callable(**params) -> str``.
        number: the source param holding the house number, or a callable.
        year_pattern: regex whose first group is the schedule's year.
        holidays: ``callable(year) -> container of dates`` for weekday blocks.
    """

    def __init__(
        self,
        *,
        sections: Mapping[str, "str | Sequence[str]"],
        name: "str | Callable[..., str]",
        number: "str | Callable[..., str | None] | None" = None,
        year_pattern: "str | None" = None,
        holidays: "Callable[[int], Any] | None" = None,
    ):
        self._sections = [
            (
                re.compile(pattern, re.IGNORECASE),
                (keys,) if isinstance(keys, str) else tuple(keys),
            )
            for pattern, keys in sections.items()
        ]
        self._name = name
        self._number = number
        self._year_re = (
            re.compile(year_pattern)
            if year_pattern
            else re.compile(r"(?<!\d)(20\d{2})(?!\d)")
        )
        self._holidays = holidays

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        text = str(records)
        params = source.params if source else {}
        name = self._param(self._name, params)
        number = self._param(self._number, params) if self._number else None
        match = self._year_re.search(text)
        year = int(match.group(1)) if match else datetime.date.today().year

        rows: set[tuple[datetime.date, str]] = set()
        for block in self._blocks(text):
            if not name or not self._lists(block, name, number):
                continue
            for day, month, block_year in block.dates:
                try:
                    collection = datetime.date(block_year or year, month, day)
                except ValueError:
                    continue
                rows.update((collection, key) for key in block.keys)
            for weekday in block.weekdays:
                for collection in self._weekly(year, weekday):
                    rows.update((collection, key) for key in block.keys)
        return sorted(rows)

    @staticmethod
    def _param(value: Any, params: Mapping[str, Any]) -> "str | None":
        result = value(**params) if callable(value) else params.get(value)
        return str(result).strip() if result not in (None, "") else None

    def _headings(self, text: str) -> list[tuple[int, int, tuple[str, ...]]]:
        found = sorted(
            (m.start(), -m.end(), keys)
            for pattern, keys in self._sections
            for m in pattern.finditer(text)
        )
        headings: list[tuple[int, int, tuple[str, ...]]] = []
        for start, neg_end, keys in found:
            if headings and start < headings[-1][1]:
                continue
            headings.append((start, -neg_end, keys))
        return headings

    def _blocks(self, text: str) -> list[_NamedBlock]:
        headings = self._headings(text)
        blocks: list[_NamedBlock] = []
        for index, (_, end, keys) in enumerate(headings):
            stop = headings[index + 1][0] if index + 1 < len(headings) else len(text)
            section: list[_NamedBlock] = []
            block = _NamedBlock(keys)
            for line in text[end:stop].split("\n"):
                dates = [
                    (int(d), int(m), int(y) if y else None)
                    for d, m, y in _TNB_DATE.findall(line)
                ]
                words = line.split()
                weekday = recurrence.weekday(words[-1].strip(".,")) if words else None
                schedule_only = bool(words) and all(
                    recurrence.month(w.strip(".,")) or _TNB_DATE.fullmatch(w.strip(","))
                    for w in words
                )
                if dates or weekday is not None or schedule_only:
                    if weekday is not None and len(words) > 1:
                        # "BABROSTY, ŁUPKI. CZWARTEK": a block on one line.
                        if block.dates or block.weekdays:
                            section.append(block)
                            block = _NamedBlock(keys)
                        block.names.append(" ".join(words[:-1]))
                    block.dates.extend(dates)
                    if weekday is not None:
                        block.weekdays.add(weekday)
                elif line.strip():
                    if block.dates or block.weekdays:
                        section.append(block)
                        block = _NamedBlock(keys)
                    block.names.append(line)
            section.append(block)
            blocks.extend(self._joined(section))
        return blocks

    @staticmethod
    def _joined(section: list[_NamedBlock]) -> list[_NamedBlock]:
        """Join a table row split over two pages back into one block."""
        joined: list[_NamedBlock] = []
        for block in section:
            if not (block.dates or block.weekdays):
                continue
            previous = joined[-1] if joined else None
            if (
                previous is not None
                and previous.dates
                and block.dates
                and not previous.weekdays
                and block.dates[0][1] > max(m for _, m, _ in previous.dates)
            ):
                previous.names.extend([";", *block.names])
                previous.dates.extend(block.dates)
                continue
            joined.append(block)
        return joined

    @staticmethod
    def _lists(block: _NamedBlock, name: str, number: "str | None") -> bool:
        """Whether the block lists the name (at that house number)."""
        words = re.findall(r"\w+", _fold_text(name))
        if not words:
            return False
        names = _fold_text("\n".join(block.names))
        # Entries one per line ("LIPOWA", "SŁUBICKA 60") rather than in a
        # comma-separated list wrapped across lines.
        per_line = not re.search(r",\s*[^\W\d_]", names)
        after = r"[ \t]*(?:$|[,;:.(\n]|\d)" if per_line else r"\s*(?:$|[,;:.(]|\d)"
        pattern = re.compile(
            r"(?:^|[,;:\n]|\.\s)\s*"
            + r"[\s.\-]+".join([*map(_name_word, words[:-1]), re.escape(words[-1])])
            + f"(?={after})"
        )
        for match in pattern.finditer(names):
            listed = _TNB_NUMBERS.match(names, match.end())
            if listed is None:
                return True
            numbers = {n.strip() for n in listed.group(1).split(",")}
            if number is not None and _fold_text(number).replace(" ", "") in numbers:
                return True
        return False

    def _weekly(self, year: int, weekday: int) -> Iterable[datetime.date]:
        holidays = self._holidays(year) if self._holidays else ()
        day = datetime.date(year, 1, 1)
        day += datetime.timedelta(days=(weekday - day.weekday()) % 7)
        while day.year == year:
            collection = day
            while collection in holidays or collection.weekday() > 4:
                collection += datetime.timedelta(days=1)
            yield collection
            day += datetime.timedelta(days=7)


# A calendar grid's own furniture, in any language: a row of nothing but day
# numbers, and a row of nothing but short weekday abbreviations.
_DAY_ROW_PATTERN = r"^(?:\d{1,2})(?:\s+\d{1,2})*$"
_WEEKDAY_ROW_PATTERN = r"^[^\W\d_]{2,3}(?:\s+[^\W\d_]{2,3}){2,}$"


def _trailing_month(word: str) -> "int | None":
    """The month a word names, also when glued to the text before it."""
    for start in range(len(word) - 2):
        number = recurrence.month(word[start:])
        if number is not None:
            return number
    return None


class TextMonthColumns(Preprocessor[str, "tuple[datetime.date, str]"]):
    """Read months printed side by side, one text line per day number.

    For a text PDF whose page shows several months as columns of day rows
    ("4 Mer RSU"), which a plain text extractor emits as one line per day
    number running across the months under a heading line of month names::

        GENNAIO FEBBRAIO MARZO APRILE MAGGIO GIUGNO
        4 Dom 4 Mer RSU 4 Mer RSU 4 Sab ORG PLA 4 Lun 4 Gio CAR

    Each cell is a day number, its printed weekday and the round codes after
    it. A short month leaves its cell out of the lines for 29 to 31, so a cell
    is dated by its weekday: it belongs to the next month of the heading line,
    left to right, on which that day falls on that weekday. A cell fitting none
    of them fails loudly (a wrong year or a changed layout), and so does a
    second heading line naming months already read (a PDF holding one calendar
    per zone)::

        parse = parsers.PdfTextParser(min_chars=500)
        preprocess = preprocessors.TextMonthColumns(
            keys=TYPE_MAP,
            weekdays=("Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"),
            year_pattern=r"raccolta rifiuti (\\d{4})",
        )

    Args:
        keys: the round codes printed in the cells, matched case-insensitively
            as whole words. Pass the transformer's ``type_value_map``.
        weekdays: the printed weekday abbreviations, Monday first.
        year_pattern: regex searched in the text, its first group the year.
            Falls back to the current year.
    """

    def __init__(
        self,
        *,
        keys: Iterable[str],
        weekdays: Sequence[str],
        year_pattern: "str | None" = None,
    ):
        if len(weekdays) != 7:
            raise ValueError("TextMonthColumns needs seven weekdays, Monday first")
        self._keys = {str(key).upper(): key for key in keys}
        self._weekdays = [w.lower() for w in weekdays]
        names = "|".join(re.escape(w) for w in weekdays)
        self._cell_re = re.compile(
            rf"(?<!\S)(\d{{1,2}})\s+({names})\b((?:\s+(?!\d{{1,2}}\s+(?:{names})\b)\S+)*)",
            re.IGNORECASE,
        )
        self._year_re = (
            re.compile(year_pattern, re.IGNORECASE) if year_pattern else None
        )

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        text = str(records)
        year = datetime.date.today().year
        if self._year_re is not None and (match := self._year_re.search(text)):
            year = int(match.group(1))
        months: list[int] = []
        seen: set[int] = set()
        for line in text.splitlines():
            names = [_trailing_month(word) for word in line.split()]
            # A legend may run into the heading ("PILE PILEGENNAIO FEBBRAIO").
            while names and names[0] is None:
                names.pop(0)
            if len(names) >= 2 and all(number is not None for number in names):
                months = [number for number in names if number is not None]
                if seen & set(months):
                    from waste_collection_schedule import response_shape

                    raise response_shape.ResponseShapeError(
                        response_shape.source_name(source),
                        "the PDF holds more than one calendar for the same months",
                    )
                seen.update(months)
                continue
            if not months:
                continue
            position = 0
            for match in self._cell_re.finditer(line):
                day = int(match.group(1))
                weekday = self._weekdays.index(match.group(2).lower())
                while position < len(months):
                    month = months[position]
                    position += 1
                    try:
                        dated = datetime.date(year, month, day)
                    except ValueError:
                        continue
                    if dated.weekday() == weekday:
                        break
                else:
                    from waste_collection_schedule import response_shape

                    raise response_shape.ResponseShapeError(
                        response_shape.source_name(source),
                        f"day {day} {match.group(2)} fits none of the months "
                        f"{months} of {year}",
                    )
                for token in match.group(3).split():
                    key = self._keys.get(token.upper())
                    if key is not None:
                        yield dated, key


class TextCalendarGrid(Preprocessor[str, "tuple[datetime.date, str]"]):
    """Read a printed month-grid calendar out of a plain-text layer.

    The inverse of :class:`TextGroupedDates`, for the other way a text PDF
    presents a schedule: rather than a round's label introducing its dates, a
    month grid prints the dates and lists the rounds collected under them. The
    text layer comes out as a month heading, a weekday header, then alternating
    day rows and the round names printed in those days' cells::

        parse = parsers.PdfTextParser(min_chars=100)
        preprocess = preprocessors.TextCalendarGrid(
            keys=TYPE_MAP, stop_contains=("your collection schedule",)
        )
        transform = ICSTransformer(type_value_map=TYPE_MAP)

    The binding rule is the one a text extractor gives: the round names that
    follow a day row belong to the highest day number printed on that row. A
    round name is the first word of its line, matched case-insensitively against
    ``keys``; any other line inside the block is ignored, and the block ends at
    the next heading, day row, weekday header or stop phrase.

    Use :class:`~waste_collection_schedule.parsers.PdfTableParser` with
    :class:`PdfMonthColumns` instead when the extractor interleaves the columns
    of a multi-month page, which no line-by-line reading can unpick.

    Args:
        keys: the round names printed in the grid. Pass the transformer's
            ``type_value_map`` directly; its keys are exactly that set.
        stop_contains: phrases that also end a block, matched
            case-insensitively as substrings (a footer or a section title
            printed between the months).
        month_pattern: regex for the month heading, its first group the month
            name (resolved in any supported language) and its second the year.
    """

    def __init__(
        self,
        *,
        keys: Iterable[str],
        stop_contains: Iterable[str] = (),
        month_pattern: str = r"^([^\W\d_]+)\s+(\d{4})$",
    ):
        self._keys = {str(key).upper(): key for key in keys}
        self._stop_contains = tuple(phrase.lower() for phrase in stop_contains)
        self._month_re = re.compile(month_pattern, re.IGNORECASE)
        self._day_row_re = re.compile(_DAY_ROW_PATTERN)
        self._weekday_row_re = re.compile(_WEEKDAY_ROW_PATTERN)

    def _month_heading(self, line: str) -> "tuple[int, int] | None":
        match = self._month_re.match(line)
        if match is None:
            return None
        number = recurrence.month(match.group(1))
        return None if number is None else (number, int(match.group(2)))

    def _is_boundary(self, line: str) -> bool:
        lower = line.lower()
        return (
            self._month_heading(line) is not None
            or bool(self._weekday_row_re.match(line))
            or bool(self._day_row_re.match(line))
            or any(phrase in lower for phrase in self._stop_contains)
        )

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        lines = [line.strip() for line in str(records).splitlines() if line.strip()]
        month = year = None
        index = 0
        while index < len(lines):
            line = lines[index]
            heading = self._month_heading(line)
            if heading is not None:
                month, year = heading
                index += 1
                continue
            if not (month and year and self._day_row_re.match(line)):
                index += 1
                continue

            days = [int(token) for token in line.split() if 1 <= int(token) <= 31]
            found: list[str] = []
            end = index + 1
            while end < len(lines) and not self._is_boundary(lines[end]):
                key = self._keys.get(lines[end].split(" ")[0].upper())
                if key is not None:
                    found.append(key)
                end += 1

            if days and found:
                try:
                    collection_date = datetime.date(year, month, max(days))
                except ValueError:
                    collection_date = None
                if collection_date is not None:
                    for key in found:
                        yield collection_date, key
            index = end


def _date_from_groups(
    groups: "Mapping[str, str | None]", year: int
) -> "datetime.date | None":
    """Build a date from ``day``/``month``/optional ``year`` groups, else None.

    ``month`` may be a number or a month name in any supported language.
    """
    month = _month_number(groups["month"])
    if month is None:
        return None
    try:
        return datetime.date(
            int(groups.get("year") or year),
            month,
            int(groups["day"] or 0),
        )
    except ValueError:
        return None


@dataclass
class Schedule:
    """A recurring-collection descriptor: a start date, cadence and count.

    The reusable building block for sources that publish a *recurring* schedule
    (a base date plus a weekly/fortnightly cadence) rather than explicit dates.
    ``key`` is the waste-type string the transformer maps to a WasteType.
    """

    key: str
    start: datetime.date
    step: datetime.timedelta = field(default_factory=lambda: recurrence.WEEKLY)
    count: int = 1
    # When True, ``start`` is a (possibly historical) anchor: roll it forward by
    # ``step`` to the first occurrence on/after today before generating dates.
    anchor: bool = False
    # Optional season window. When ``until`` is set, the schedule runs in
    # windowed mode: ``start`` fixes only the cadence phase and every occurrence
    # within ``[not_before or start, until]`` is emitted (``count`` is ignored).
    # When ``until`` is unset, ``not_before`` simply drops earlier occurrences
    # from the count-based expansion. Model a seasonal schedule by yielding one
    # windowed Schedule per season segment (and none for no-collection months).
    not_before: datetime.date | None = None
    until: datetime.date | None = None
    # Optional ISO-week parity filter. When set to ``"even"`` / ``"odd"``, only
    # occurrences falling in an even- / odd-numbered ISO week are kept. This is
    # the correct way to express an "A week / B week" cadence keyed to the ISO
    # week number: pair it with ``step = WEEKLY`` and the parity selects every
    # other week, recomputed per date so it stays right across 53-week ISO years
    # (where naive fortnightly stepping would drift). The provider only has to
    # say which parity; no per-source week arithmetic.
    iso_week_parity: Literal["even", "odd"] | None = None
    # One-off adjustments the provider publishes alongside the cadence: ``extra``
    # dates are collected even though the cadence does not produce them (a
    # make-up run), ``exclude`` dates are not collected even though it does (a
    # public-holiday cancellation). ``extra`` dates are appended after the
    # projected ones and are not parity-filtered; ``exclude`` then drops matching
    # dates from both. Use these when the provider hands over explicit date
    # lists; use HolidayShift when a collection *moves* rather than disappears.
    extra: Sequence[datetime.date] = ()
    exclude: Sequence[datetime.date] = ()


class RecurrenceExpander(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Expand recurring-schedule descriptors into ``(date, key)`` rows.

    The reusable home for date projection. A source supplies a ``describe``
    callable that turns each parsed record into zero or more :class:`Schedule`
    descriptors (the only provider-specific part — reading the base date and
    cadence out of the response). This expander then fans each descriptor out
    into concrete dates via the core :mod:`recurrence` helpers, and a plain
    transformer maps each ``key`` to a WasteType::

        def _describe(record, source):
            yield Schedule("general", base_date, recurrence.FORTNIGHTLY, 13)

        class Source(BaseSource):
            preprocess = RecurrenceExpander(_describe)
            transform = ICSTransformer(type_value_map={"general": GENERAL_WASTE})

    Args:
        describe: Callable ``(record, source) -> Iterable[Schedule]``.
    """

    def __init__(
        self,
        describe: Callable[[Any, "BaseSource | None"], Iterable[Schedule]],
    ):
        self._describe = describe

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        for record in records:
            for schedule in self._describe(record, source):
                if schedule.until is not None:
                    # Windowed: recurring_within already honours not_before.
                    dates: Iterable[datetime.date] = recurrence.recurring_within(
                        schedule.start,
                        schedule.step,
                        not_before=schedule.not_before or schedule.start,
                        until=schedule.until,
                    )
                else:
                    if schedule.anchor:
                        dates = recurrence.recurring_from_anchor(
                            schedule.start, schedule.step, schedule.count
                        )
                    else:
                        dates = recurrence.recurring(
                            schedule.start, schedule.step, schedule.count
                        )
                    # Count-based expansion ignores not_before; apply it here.
                    if schedule.not_before is not None:
                        dates = [d for d in dates if d >= schedule.not_before]
                if schedule.iso_week_parity is not None:
                    want_even = schedule.iso_week_parity == "even"
                    dates = [
                        d for d in dates if (d.isocalendar().week % 2 == 0) == want_even
                    ]
                if schedule.extra:
                    dates = [*dates, *schedule.extra]
                if schedule.exclude:
                    cancelled = set(schedule.exclude)
                    dates = [d for d in dates if d not in cancelled]
                for collection_date in dates:
                    yield collection_date, schedule.key


class WeekdayRecurrence(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Project the weekday a record names into dates, from the next one on.

    The most common schedule a GIS layer or a property lookup publishes is not
    a date at all but a collection weekday ("Wednesday"), sometimes several at
    once ("Monday/Thursday"). Every such source used to write the same
    ``describe`` for :class:`RecurrenceExpander`; this is that ``describe``
    made reusable::

        parse = ArcGisFeatureParser()
        preprocess = WeekdayRecurrence(day="TRASHDAY", keys=("Trash", "Recycling"))
        transform = ICSTransformer(type_value_map={"Trash": ..., "Recycling": ...})

    Each weekday resolves through :func:`recurrence.weekday` (multilingual,
    full or abbreviated), so a record naming none is skipped rather than
    raising, which is what a layer queried at an address it does not cover
    returns.

    A record carrying one weekday field per service passes ``day`` as a
    mapping instead, and needs no ``keys``::

        preprocess = WeekdayRecurrence(
            day={"Trash_Day": "Trash", "Recycle_Day": "Recycling"}
        )

    A ``(date, key)`` pair is emitted once, so two fields (or two matched
    features) naming the same weekday for one service add nothing.

    Args:
        day: the record field holding the weekday name(s); a callable
            ``record -> str | None`` (e.g. for an ``(label, attributes)`` pair
            from a multi-layer parser); or a ``{field: key}`` mapping, one
            weekday field per waste-type key.
        keys: the waste-type key(s) each date is emitted under, the same for
            every record, or a callable ``record -> keys`` (the layer's label).
            Not used with a ``day`` mapping.
        count: how many dates to project per weekday.
        step: the gap between dates (``recurrence.WEEKLY`` by default).
        separator: splits a field naming several weekdays, each projected on
            its own.
    """

    def __init__(
        self,
        day: "str | Callable[[Any], str | None] | Mapping[str, str]",
        keys: "str | Sequence[str] | Callable[[Any], str | Sequence[str]]" = (),
        *,
        count: int = 26,
        step: datetime.timedelta = recurrence.WEEKLY,
        separator: "str | re.Pattern[str]" = re.compile(r"\s*(?:/|,|&|\band\b)\s*"),
    ):
        self.day = day
        self.keys = keys
        self.count = count
        self.step = step
        self.separator = (
            re.compile(re.escape(separator))
            if isinstance(separator, str)
            else separator
        )

    def _days(self, record: Any) -> "Iterable[tuple[str, Sequence[str]]]":
        """``(weekday text, keys)`` pairs this record schedules."""
        if isinstance(self.day, Mapping):
            for field_name, key in self.day.items():
                yield str(record.get(field_name) or ""), (key,)
            return
        value = self.day(record) if callable(self.day) else record.get(self.day)
        keys = self.keys(record) if callable(self.keys) else self.keys
        yield str(value or ""), ((keys,) if isinstance(keys, str) else keys)

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> "Iterable[tuple[datetime.date, str]]":
        seen: set[tuple[datetime.date, str]] = set()
        for record in records:
            for text, keys in self._days(record):
                for name in self.separator.split(text.strip()):
                    weekday = recurrence.weekday(name)
                    if weekday is None:
                        continue
                    start = recurrence.next_weekday(weekday)
                    for collection_date in recurrence.recurring(
                        start, self.step, self.count
                    ):
                        for key in keys:
                            if (collection_date, key) not in seen:
                                seen.add((collection_date, key))
                                yield collection_date, key


class Compose(Preprocessor[Any, Any]):
    """Apply several preprocessors in sequence; each consumes the previous output.

    Lets a source pipe a one-to-many stage into a follow-up adjustment stage::

        preprocess = Compose(
            RecurrenceExpander(_describe),   # records -> (date, key) rows
            HolidayShift(_adjust),           # shift/cancel rows on holidays
        )
    """

    def __init__(self, *stages: "Preprocessor"):
        self._stages = stages

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        for stage in self._stages:
            records = stage(records, source)
        return records


class HolidayShift(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Adjust or cancel ``(date, key)`` rows via a per-collection lookup.

    For providers that move or cancel collections that land on a public holiday.
    ``adjust`` is a callable ``(date, key, source) -> datetime.date | None``: it
    returns the (possibly shifted) collection date, or ``None`` to cancel that
    collection. The holiday data itself is whatever the source fetched during
    ``retrieve`` and made available (typically stashed on ``source``)::

        preprocess = Compose(RecurrenceExpander(_describe), HolidayShift(_adjust))

        def _adjust(collection_date, key, source):
            return source.holidays.get(key, {}).get(collection_date, collection_date)
    """

    def __init__(
        self,
        adjust: "Callable[[datetime.date, str, BaseSource | None], datetime.date | None]",
    ):
        self._adjust = adjust

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[tuple[datetime.date, str]]:
        for collection_date, key in records:
            shifted = self._adjust(collection_date, key, source)
            if shifted is not None:
                yield shifted, key


class LogOnce(Preprocessor[Any, Any]):
    """Log a migration/deprecation notice once per component, preserving rows."""

    def __init__(self, message: str, *, logger: str = __name__):
        import logging

        self.logger = logging.getLogger(logger)
        self.message = message
        self.logged = False

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> Iterable[Any]:
        if not self.logged:
            self.logger.warning(self.message)
            self.logged = True
        return records
