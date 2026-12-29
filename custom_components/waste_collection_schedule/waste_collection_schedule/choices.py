"""Drop-downs for sources that already know the valid values of their params.

A source that answers a wrong or missing value with
``SourceArgumentNotFoundWithSuggestions`` / ``SourceArgumentRequiredWithSuggestions``
knows every value it would accept. :class:`SuggestedChoices` offers those values
in the config flow's :func:`~waste_collection_schedule.config_params.cascading_select`
wizard, so the source declares nothing twice::

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from typing import Any

from waste_collection_schedule import retrievers
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentSuggestionsExceptionBase,
)
from waste_collection_schedule.lookups import normalize_text

# A value no provider lists.
_UNKNOWN = "qzxqzx"


class OptionalChoices(list):
    """The options of a cascade level that may also be left empty.

    Returned by a ``get_choices`` in place of a plain list where the source
    works without the level, or where the user's value may not be listed.
    """


class PagedNames:
    """Every name on an index the provider spreads over several pages.

    Args:
        start: ``callable(source) -> urls`` of the first page of each index (a
            ``Lookup`` or ``Chain`` does).
        pick: ``callable(response) -> (names, next page's URL or None)``.
    """

    # An index that links back to itself must not hang the form.
    _MAX_PAGES = 50

    def __init__(
        self,
        start: Callable[[Any], Iterable[str]],
        pick: Callable[[Any], tuple[Iterable[str], str | None]],
    ) -> None:
        self._start = start
        self._pick = pick
        self._page = retrievers.Request(lambda url, **_: url)

    def __call__(self, source: Any) -> list[str]:
        waiting = list(self._start(source))
        read: set[str] = set()
        found: list[str] = []
        while waiting and len(read) < self._MAX_PAGES:
            url = waiting.pop(0)
            if url in read:
                continue
            read.add(url)
            names, following = self._pick(self._page(source, url))
            found.extend(names)
            if following:
                waiting.append(following)
        return found


def _natural(value: object) -> list[tuple[int, int, str]]:
    """Sort key: accents ignored, numbers by value ("2." before "10.")."""
    letters = unicodedata.normalize("NFKD", normalize_text(value))
    plain = "".join(char for char in letters if not unicodedata.combining(char))
    parts = re.split(r"(\d+)", plain)
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts if p]


class _Remembering:
    """A session for one walk through the form, repeating no download.

    The fetches behind the levels differ in one value, so most requests are the
    same. A request made twice within one fetch is meant (a retry) and is sent.
    """

    def __init__(self, session: Any) -> None:
        self._session = session
        self._answers: dict[str, Any] = {}
        self._asked: set[str] = set()

    def next_fetch(self) -> None:
        self._asked.clear()

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._session, name)
        if name not in ("get", "post", "request"):
            return found

        def send(*args: Any, **kwargs: Any) -> Any:
            key = repr((name, args, sorted(kwargs.items())))
            if key in self._asked or key not in self._answers:
                answer = found(*args, **kwargs)
                if answer.status_code >= 400:
                    self._answers.pop(key, None)
                    return answer
                self._answers[key] = answer
            self._asked.add(key)
            return self._answers[key]

        return send


class SuggestedChoices:
    """A ``get_choices`` offering the values the source suggests itself.

    For each level the source is fetched without a value and, unless that
    already names the valid ones, once more with a value nobody lists. A level
    the source does not ask about has no options and is skipped by the wizard;
    one it works without is offered as :class:`OptionalChoices`. Any other
    failure (the provider is down) is left to the config flow, which falls back
    to text fields.

    Args:
        lists: for a field whose error names no values, a ``Lookup`` (or
            ``callable(source) -> names``) that reads them.
        settled_by: for a field that is another way to say what an earlier one
            does, that earlier field: ``{"district": "street"}`` asks for the
            district only where the street given does not tell it.
        offers: values the source accepts in one settlement without suggesting
            them there: ``{"district": {"Eger": ["társasházas"]}}``. The level
            may be left empty.
    """

    def __init__(
        self,
        settled_by: Mapping[str, str] | None = None,
        offers: Mapping[str, Mapping[str, Iterable[str]]] | None = None,
        **lists: Callable[[Any], Iterable[str]],
    ) -> None:
        self._settled_by = settled_by or {}
        self._offers = offers or {}
        self._lists = lists
        self._session: _Remembering | None = None

    def __get__(
        self, instance: object, owner: type
    ) -> Callable[[str, dict[str, str]], list[str]]:
        return partial(self._choices, owner)

    def _error(
        self, source_cls: Any, params: Mapping[str, Any]
    ) -> SourceArgumentException | None:
        source = source_cls(**params)
        if self._session is None:
            self._session = _Remembering(source.session)
        self._session.next_fetch()
        source._session = self._session
        try:
            source.fetch()
        except SourceArgumentException as error:
            return error
        return None

    def _choices(
        self, source_cls: Any, field: str, selections: Mapping[str, Any]
    ) -> list[str]:
        params = {
            key: value for key, value in selections.items() if value not in (None, "")
        }
        params.pop(field, None)
        levels = next(
            list(param.fields)
            for param in source_cls.PARAMS
            if param.widget == "cascading_select" and field in param.fields
        )
        if field == levels[0]:
            self._session = None  # a new walk reads the provider afresh
        try:
            return self._options(source_cls, field, params, levels)
        finally:
            if field == levels[-1]:
                self._session = None

    def _options(
        self, source_cls: Any, field: str, params: dict[str, Any], levels: list[str]
    ) -> list[str]:
        if field in self._lists:
            names = self._lists[field](retrievers.detached_source(params))
            return sorted(set(names), key=_natural)

        if offered := self._offers.get(field, {}).get(str(params.get(levels[0], ""))):
            return OptionalChoices(offered)

        def named(error: SourceArgumentException | None) -> list[str]:
            if not isinstance(error, SourceArgumentSuggestionsExceptionBase):
                return []
            if error.argument != field:
                return []
            return sorted({str(s) for s in error.suggestions}, key=_natural)

        if field == levels[0]:
            options = named(self._error(source_cls, {**params, field: _UNKNOWN}))
            if not options:
                # Without it nothing can be asked: the form takes it as text.
                raise ValueError(f"{source_cls.__name__} names no {field}")
            return options
        without = self._error(source_cls, params)
        if options := named(without):
            return options
        if without is None and self._settled_by.get(field) in params:
            return []
        options = named(self._error(source_cls, {**params, field: _UNKNOWN}))
        later = levels[levels.index(field) + 1 :]
        if without is None or without.argument in later:
            return OptionalChoices(options)
        return options
