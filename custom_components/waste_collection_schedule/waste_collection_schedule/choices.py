"""Drop-downs for sources that already know the valid values of their params.

A source that answers a wrong or missing value with
``SourceArgumentNotFoundWithSuggestions`` / ``SourceArgumentRequiredWithSuggestions``
knows every value it would accept. :class:`SuggestedChoices` offers those values
in the config flow's :func:`~waste_collection_schedule.config_params.cascading_select`
wizard, so the source declares nothing twice::

    PARAMS = (
        suggested_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

The params stay the same, so existing configurations and YAML are not affected.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from functools import partial
from typing import Any

from waste_collection_schedule.config_params import ConfigParam, cascading_select
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentSuggestionsExceptionBase,
)
from waste_collection_schedule.field_terms import FieldTerm
from waste_collection_schedule.lookups import normalize_text

# A value no provider lists.
_UNKNOWN = "qzxqzx"

# The option that leaves a level out. The wizard asks for an answer to every level
# it shows, and a source may work without one of them.
NOT_GIVEN = "–"

# Walks through a form kept between two of its steps (an abandoned one stays).
_MAX_WALKS = 4


def suggested_select(*levels: str | tuple[str, str | FieldTerm]) -> ConfigParam:
    """A ``cascading_select`` whose levels can be answered with ``NOT_GIVEN``."""
    param = cascading_select(*levels)

    def given(value: Any) -> Any:
        return None if value == NOT_GIVEN else value

    return replace(param, coercions=dict.fromkeys(param.fields, given))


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
    one it works without can be answered with :data:`NOT_GIVEN`. Any other
    failure (the provider is down) is left to the config flow, which falls back
    to text fields.

    Args:
        offers: values the source accepts in one settlement without suggesting
            them there: ``{"district": {"Eger": ["társasházas"]}}``. The level
            can be left out.
    """

    def __init__(
        self, offers: Mapping[str, Mapping[str, Iterable[str]]] | None = None
    ) -> None:
        self._offers = offers or {}
        # The downloads of each walk, by the step it has answered last. A step takes
        # them out while it runs, so two walks never use the same ones at once.
        self._walks: dict[tuple, dict[str, _Remembering]] = {}

    def __get__(
        self, instance: object, owner: type
    ) -> Callable[[str, dict[str, str]], list[str]]:
        return partial(self._choices, owner)

    def _error(
        self, source_cls: Any, params: Mapping[str, Any], walk: dict[str, _Remembering]
    ) -> SourceArgumentException | None:
        source = source_cls(**params)
        if "session" not in walk:
            walk["session"] = _Remembering(source.session)
        walk["session"].next_fetch()
        source._session = walk["session"]
        try:
            source.fetch()
        except SourceArgumentException as error:
            return error
        return None

    def _choices(
        self, source_cls: Any, field: str, selections: Mapping[str, Any]
    ) -> list[str]:
        params = {
            key: value
            for key, value in selections.items()
            if value not in (None, "", NOT_GIVEN) and key != field
        }
        levels = next(
            list(param.fields)
            for param in source_cls.PARAMS
            if param.widget == "cascading_select" and field in param.fields
        )
        step = levels.index(field)

        def key(answered: int) -> tuple:
            return tuple(levels[: answered + 1]), tuple(
                str(params.get(level, "")) for level in levels[:answered]
            )

        # The first step reads the provider afresh.
        walk = self._walks.pop(key(step - 1), {}) if step else {}
        options = self._options(source_cls, field, params, levels, walk)
        if field != levels[-1]:
            self._walks[key(step)] = walk
            for old in list(self._walks)[:-_MAX_WALKS]:
                self._walks.pop(old, None)
        return options

    def _options(
        self,
        source_cls: Any,
        field: str,
        params: dict[str, Any],
        levels: list[str],
        walk: dict[str, _Remembering],
    ) -> list[str]:
        if offered := self._offers.get(field, {}).get(str(params.get(levels[0], ""))):
            return [NOT_GIVEN, *offered]

        def named(error: SourceArgumentException | None) -> list[str]:
            if not isinstance(error, SourceArgumentSuggestionsExceptionBase):
                return []
            if error.argument != field:
                return []
            return sorted({str(s) for s in error.suggestions}, key=_natural)

        if field == levels[0]:
            options = named(self._error(source_cls, {**params, field: _UNKNOWN}, walk))
            if not options:
                # Without it nothing can be asked: the form takes it as text.
                raise ValueError(f"{source_cls.__name__} names no {field}")
            return options
        without = self._error(source_cls, params, walk)
        if options := named(without):
            return options
        options = named(self._error(source_cls, {**params, field: _UNKNOWN}, walk))
        later = levels[levels.index(field) + 1 :]
        if options and (without is None or without.argument in later):
            return [NOT_GIVEN, *options]
        return options
