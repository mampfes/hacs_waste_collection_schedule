import datetime
import fnmatch
import importlib
import logging
import traceback
from collections.abc import Iterable
from copy import copy
from threading import Lock
from typing import Protocol, cast

from .collection import Collection, LegacyCollection
from .colors import validate_color
from .waste_types import display_name, normalize_language

_LOGGER = logging.getLogger(__name__)

# Characters that mark a customize key as an fnmatch glob pattern.
_GLOB_CHARS = "*?["


def _is_legacy_collection(entry: object) -> bool:
    if isinstance(entry, LegacyCollection):
        return True
    cls = type(entry)
    return cls.__name__ == "LegacyCollection" and cls.__module__.endswith(
        "waste_collection_schedule.collection"
    )


def _is_glob(key: str) -> bool:
    return any(ch in key for ch in _GLOB_CHARS)


def _match_customize_keys(
    customize: dict[str, "Customize"], keys: list[str]
) -> "Customize | None":
    """Return the Customize entry matching any of ``keys``.

    An exact key match always wins and is tried for every candidate key (in the
    order given) before any glob is considered, so an exact match on one key can
    never be shadowed by a glob match on another. If no candidate matches
    exactly, each candidate is matched against every customize key that contains
    an fnmatch glob wildcard (``*``, ``?`` or ``[...]``); the first such glob key
    in definition order wins. Matching is case-sensitive, like the exact lookup.
    """
    for key in keys:
        c = customize.get(key)
        if c is not None:
            return c
    for pattern, candidate in customize.items():
        if _is_glob(pattern) and any(fnmatch.fnmatchcase(k, pattern) for k in keys):
            return candidate
    return None


def match_customize(
    customize: dict[str, "Customize"], waste_type: str
) -> "Customize | None":
    """Return the Customize entry for a single waste-type key.

    An exact key match always wins. If no exact key exists, the waste type is
    matched against any customize key that contains an fnmatch glob wildcard
    (``*``, ``?`` or ``[...]``), e.g. ``"Sonderabfall *"``. The first matching
    glob key (in definition order) is used. Matching is case-sensitive, like
    the exact lookup.
    """
    return _match_customize_keys(customize, [waste_type])


class Fetchable(Protocol):
    def fetch(self) -> list[Collection]: ...


class SourceModule(Protocol):
    TITLE: str
    DESCRIPTION: str
    URL: str

    Source: Fetchable


class Customize:
    """Customize one waste collection type."""

    def __init__(
        self,
        waste_type: str,
        alias: str | None = None,
        show: bool = True,
        icon: str | None = None,
        picture: str | None = None,
        use_dedicated_calendar: bool = False,
        dedicated_calendar_title: str | None = None,
        color: str | None = None,
        day_offset: int | None = None,
    ):
        self._waste_type = waste_type
        self._alias = alias
        self._show = show
        self._icon = icon
        self._picture = picture
        self._color = validate_color(color) if color is not None else None
        self._use_dedicated_calendar = use_dedicated_calendar
        self._dedicated_calendar_title = dedicated_calendar_title
        self._day_offset = day_offset

    @property
    def waste_type(self):
        return self._waste_type

    @property
    def alias(self):
        return self._alias

    @property
    def show(self):
        return self._show

    @property
    def icon(self):
        return self._icon

    @property
    def picture(self):
        return self._picture

    @property
    def color(self) -> str | None:
        return self._color

    @property
    def use_dedicated_calendar(self):
        return self._use_dedicated_calendar

    @property
    def dedicated_calendar_title(self):
        return self._dedicated_calendar_title

    @property
    def day_offset(self) -> int | None:
        """Per-type day offset, or None to use the source's day_offset."""
        return self._day_offset

    def __repr__(self):
        return f"Customize{{waste_type={self._waste_type}, alias={self._alias}, show={self._show}, icon={self._icon}, picture={self._picture}, day_offset={self._day_offset}}}"


def _get_customize_key(entry: Collection) -> str:
    """Primary key used to look an entry up in the customize dict.

    New-style sources: the canonical ``WasteType.id`` (e.g. "general_waste"),
    which is stable and locale-independent.
    Legacy sources: the display string (e.g. "Refuse").
    """
    if _is_legacy_collection(entry):
        return entry.type
    return entry.waste_type.id


def _customize_keys(entry: Collection) -> list[str]:
    """Candidate keys to look an entry up in the customize dict.

    Legacy sources are only ever matched by their display string, exactly as
    before. New-style (pipeline) sources are matched by their canonical
    ``WasteType.id`` first, then by the localised display name, then by the
    entry's ``description`` (if any) as a last-resort fallback.

    The display-name fallback is what actually fixes per-type customisation for
    pipeline sources (issue #6936): the config flow presents, stores and builds
    sensors from the display labels the user sees, so every customize key the UI
    writes is a display name, never an id. Accepting both keys lets that stored
    customisation apply while keeping the id as the preferred, locale-independent
    key (and the one the library's own tests assert). User-typed fnmatch globs,
    also written against the displayed labels, keep working for the same reason.

    The ``description`` fallback exists because a ``type_value_map`` can map
    several distinct provider labels onto one canonical WasteType (e.g.
    Neunkirchen Siegerland's "Restmülltonne"/"Spartonne Restmüll"/"Container
    Restmüll" all resolve to General Waste) — the source carries the original
    label into ``description`` in that case, and matching customize keys
    against it too is what lets a user hide (or rename/re-icon) just the one
    variant that doesn't apply to their address, by writing a customize entry
    keyed on that raw label (exactly or via glob), without losing the other
    variant(s) they do have.
    """
    if _is_legacy_collection(entry):
        return [entry.type]
    # id and display name preferred; de-duplicate in case either equals the
    # description (e.g. an English preserved label, or no description set).
    keys = [entry.waste_type.id, entry.type]
    if entry.original_label:
        keys.append(entry.original_label)
    if entry.description:
        keys.append(entry.description)
    return list(dict.fromkeys(keys))


def filter_function(entry: Collection, customize: dict[str, Customize]):
    c = _match_customize_keys(customize, _customize_keys(entry))
    if c is None:
        return True
    return c.show


def resolve_day_offset(
    entry: Collection, customize: dict[str, Customize], default: int
) -> int:
    """Day offset for ``entry``: its customize entry's, else ``default``.

    Uses the same lookup as :func:`customize_function` (exact keys before
    globs, legacy vs new-style keys), so it must be called *before*
    customize_function renames the entry via an alias. A per-type value
    replaces the source-level ``default`` rather than adding to it; ``None``
    means "not set" and falls back to ``default``.
    """
    c = _match_customize_keys(customize, _customize_keys(entry))
    if c is not None and c.day_offset is not None:
        return c.day_offset
    return default


def customize_function(entry: Collection, customize: dict[str, Customize]):
    keys = _customize_keys(entry)
    c = _match_customize_keys(customize, keys)
    if c is not None:
        entry._customize_key = c.waste_type
        if c.alias is not None:
            entry.set_type(c.alias)
        if c.icon is not None:
            entry.set_icon(c.icon)
        if c.picture is not None:
            entry.set_picture(c.picture)
    color = _match_customize_keys(
        {k: v for k, v in customize.items() if v.color is not None},
        [entry.original_label, *keys] if entry.original_label else keys,
    )
    if color is not None:
        entry.set_color(color.color)
        entry._color_customize_key = color.waste_type
    return entry


def apply_day_offset(entry: Collection, day_offset: int) -> Collection:
    entry.set_date(entry.date + datetime.timedelta(days=day_offset))
    return entry


def raw_labels_of(entries: Iterable[Collection]) -> list[str]:
    """Retained provider labels, independently of visible descriptions."""
    return sorted({e.original_label for e in entries if e.original_label})


class SourceShell:
    def __init__(
        self,
        source: Fetchable,
        customize: dict[str, Customize],
        title: str,
        description: str,
        url: str | None,
        calendar_title: str | None,
        unique_id: str,
        day_offset: int,
        ignore_duplicates: bool = False,
        show_original_label: bool = True,
        display_language: str | None = None,
    ):
        self._source = source
        self._customize = customize
        self._title = title
        self._description = description
        self._url = url
        self._calendar_title = calendar_title
        self._unique_id = unique_id
        self._refreshtime: datetime.datetime | None = None
        self._last_error: Exception | None = None
        self._entries: list[Collection] = []
        self._sensor_entries: list[Collection] = []
        self._day_offset = day_offset
        self._ignore_duplicates = ignore_duplicates
        self._show_original_label = show_original_label
        self._raw_labels: list[str] = []
        self._type_candidates: dict[str, set[tuple[str, ...]]] = {}
        # Language of the canonical waste-type names this shell renders. Held
        # per shell and bound to every collection it fetches, instead of a
        # process-wide setting that a fetch on an executor thread would read
        # (#7025). Home Assistant sets it from hass.config.language.
        self._display_language = normalize_language(display_language)
        self._entries_lock = Lock()

    @property
    def display_language(self) -> str:
        return self._display_language

    def set_display_language(self, language: str | None) -> None:
        """Change the display language and re-render the current entries.

        Called on the event loop (entry setup, reload); the next fetch binds
        the new language to its entries as well.
        """
        with self._entries_lock:
            self._display_language = normalize_language(language)
            self._bind_display_language(self._sensor_entries)
            if self._sensor_entries:
                # Merge afresh: the visible fallback descriptions depend on
                # language, and the previous merge may have hidden a label.
                self._entries = self._calendar_entries()
            else:
                self._bind_display_language(self._entries)

    def _bind_display_language(self, entries: Iterable[Collection]) -> None:
        language = self._display_language
        for e in entries:
            e.set_display_language(language)

    @property
    def raw_labels(self) -> list[str]:
        """Original provider labels seen in the last fetch (#7444)."""
        return self._raw_labels

    @property
    def type_candidates(self) -> dict[str, set[tuple[str, ...]]]:
        """Customize lookup candidates before aliases and visibility are applied."""
        return self._type_candidates

    @property
    def refreshtime(self):
        return self._refreshtime

    @property
    def last_error(self) -> Exception | None:
        """Error of the last fetch, None if it succeeded."""
        return self._last_error

    @property
    def title(self):
        return self._title

    @property
    def description(self):
        return self._description

    @property
    def url(self):
        return self._url

    @property
    def calendar_title(self):
        return self._calendar_title or self._title

    @property
    def unique_id(self):
        return self._unique_id

    @property
    def day_offset(self):
        return self._day_offset

    def fetch(self) -> bool:
        """Fetch data from source and report whether it succeeded."""
        try:
            # fetch returns a list of Collection's
            entries: Iterable[Collection] = self._source.fetch()
        except Exception as err:
            self._last_error = err
            _LOGGER.error(
                f"fetch failed for source {self._title}:\n{traceback.format_exc()}"
            )
            return False
        # Provider I/O stays outside the lock. Language binding, customization
        # and publication form one operation with respect to language changes.
        entries = list(entries)
        with self._entries_lock:
            # Providers answer with an empty page during short outages. That
            # contradicts dates they already published, so it counts as a failed
            # fetch: the dates stay, and the next fetch is not skipped as done.
            if not entries and (upcoming := self._count_upcoming()):
                self._last_error = ValueError("No collections found.")
                _LOGGER.warning(
                    f"{self._title} returned no collections, keeping {upcoming} "
                    "upcoming collections of the previous fetch"
                )
                return False
            self._last_error = None
            return self._process_entries(entries)

    def _count_upcoming(self) -> int:
        today = datetime.date.today()
        return sum(e.date >= today for e in self._sensor_entries)

    def _process_entries(self, entries: list[Collection]) -> bool:
        """Bind and publish a fetch while holding ``_entries_lock``."""
        self._refreshtime = datetime.datetime.now()

        # Bind the display language before anything reads ``type``: customize
        # matching below compares the localised name, as the config flow
        # stored it.
        self._bind_display_language(entries)

        # Strip incidental whitespace from legacy sources' raw type strings.
        #
        # Restricted to LegacyCollection (and only when stripping actually
        # changes something): calling set_type() unconditionally on every
        # entry would set Collection._type_override on pipeline-sourced
        # entries too, which makes Collection._identity_key (and therefore
        # equality/hashing/dedup) fall back to the localised display string
        # instead of the locale-independent WasteType.id, defeating its
        # purpose (#6942). Pipeline entries' display names come from the
        # controlled WASTE_TYPES catalogue and are not expected to carry
        # incidental whitespace, so they are left untouched here.
        for e in entries:
            if _is_legacy_collection(e):
                stripped = e.type.strip()
                if stripped != e.type:
                    e.set_type(stripped)

        # Remember the raw labels before any of them are hidden below, so the
        # config flow can offer them in the customize selection (#7444).
        self._raw_labels = raw_labels_of(entries)
        candidates: dict[str, set[tuple[str, ...]]] = {}
        for entry in entries:
            keys = tuple(_customize_keys(entry))
            candidates.setdefault(keys[0], set()).add(keys)
        self._type_candidates = candidates

        # Checked on the provider's own dates: hidden types count as published,
        # and a day offset must not move a date into another year.
        today = self._refreshtime.date()
        current_year_dropped = (
            getattr(self._source, "KEEP_CURRENT_YEAR", False)
            and bool(entries)
            and min(e.date for e in entries).year > today.year
        )

        # filter hidden entries
        visible = filter(lambda x: filter_function(x, self._customize), entries)

        # customize fetched entries and apply the day offset. The offset is
        # resolved per entry before customize_function runs, because an alias
        # renames the entry and would change which customize key it matches.
        # A per-type customize day_offset replaces the source-level one.
        result: list[Collection] = []
        for x in visible:
            offset = resolve_day_offset(x, self._customize, self._day_offset)
            x = customize_function(x, self._customize)
            if offset != 0:
                x = apply_day_offset(x, offset)
            result.append(x)

        # Hide a transformer's auto-carried raw label (carry_raw_label) if the
        # user doesn't want it — but never a source's own genuine description
        # (real ICS DESCRIPTION metadata via description_key, say), which
        # never sets description_is_raw_label_fallback in the first place.
        # Runs before the dedup merge below so a hidden label isn't folded
        # into anything.
        if not self._show_original_label:
            for e in result:
                if e.description_is_raw_label_fallback:
                    e.set_description(None)

        if current_year_dropped:
            # Already customized by the previous fetch. New data wins on overlap,
            # e.g. a Jan 1 collection that a day offset moves to Dec 31.
            kept = [
                e
                for e in self._sensor_entries
                if e.date >= today and e.date.year == today.year and e not in result
            ]
            if kept:
                _LOGGER.info(
                    f"{self._title}: kept {len(kept)} collections of the current "
                    "year from the previous fetch"
                )
            result = kept + result

        # Sensor filters need the distinct bins before the calendar's merge.
        # Copy because merging descriptions below mutates the retained event.
        self._sensor_entries = [copy(e) for e in result]

        self._entries = self._calendar_entries()
        return True

    def _calendar_entries(self) -> list[Collection]:
        """Build the display view without mutating the distinct sensor bins."""
        result = [copy(e) for e in self._sensor_entries]
        if self._ignore_duplicates:
            by_key: dict[tuple, Collection] = {}
            for e in result:
                key = (e.date, e._identity_key)
                kept = by_key.get(key)
                if kept is None:
                    by_key[key] = e
                else:
                    kept._merge_description(e)
            result = list(by_key.values())
        return result

    def get_dedicated_calendar_types(self) -> set[str]:
        """Return set of waste types with a dedicated calendar.

        Dedicated calendars require an exact type key. Glob customize keys are
        skipped here: a single pattern can match many fetched types, so a
        per-type dedicated calendar cannot be derived from it.
        """
        types = set()

        for key, customize in self._customize.items():
            if _is_glob(key):
                continue
            if customize.show and customize.use_dedicated_calendar:
                types.add(key)

        return types

    def get_calendar_title_for_type(self, type: str) -> str:
        """Return calendar title for waste type (used for dedicated calendars)."""
        c = match_customize(self._customize, type)
        if c is not None and c.dedicated_calendar_title:
            return c.dedicated_calendar_title

        return self.get_collection_type_name(type)

    def get_collection_type_name(self, type: str) -> str:
        c = match_customize(self._customize, type)
        if c is not None and c.alias:
            return c.alias

        for entry in self._entries:
            if type in (entry.type, entry.waste_type.id):
                return entry.type
        return next(
            (
                display_name(t, self._display_language)
                for t in getattr(self._source, "WASTE_TYPES", ())
                if t.id == type
            ),
            type,
        )

    @staticmethod
    def create(
        source_name: str,
        customize: dict[str, Customize],
        source_args,
        calendar_title: str | None = None,
        day_offset: int = 0,
        ignore_duplicates: bool | None = None,
        show_original_label: bool = True,
        display_language: str | None = None,
    ) -> "SourceShell | None":
        """Build a SourceShell for ``source_name``.

        ``ignore_duplicates=None`` means "the user hasn't explicitly set this
        option on this config entry yet" — resolved below to the source's own
        declared default (``IGNORE_DUPLICATES_DEFAULT``), falling back to
        ``False`` if it declares none. Pass an explicit ``True``/``False`` to
        apply the user's stored choice instead, which always wins over the
        source's default (a user who explicitly wants duplicates merged, or
        explicitly doesn't, is not overridden by the source's opinion).

        ``show_original_label`` (default ``True``) controls whether a
        transformer's carry_raw_label fallback is visible in ``description``.
        Unlike ``ignore_duplicates`` there is no per-source default to
        resolve: a source either can produce that fallback or it can't, and
        when it can, showing it is the sensible default the source author
        already opted into by setting carry_raw_label — the option only ever
        needs a plain ``True``/``False`` from the config entry.
        """
        # load source module
        try:
            source_module: SourceModule = cast(
                SourceModule,
                importlib.import_module(
                    f"waste_collection_schedule.source.{source_name}"
                ),
            )
        except ImportError as e:
            if str(e).startswith(
                f"No module named 'waste_collection_schedule.source.{source_name}'"
            ):
                _LOGGER.error(f"source not found: {source_name}")
            else:
                _LOGGER.error(
                    f"error loading source {source_name}:\n{e} \n{traceback.format_exc()}"
                )
            return None

        # create source
        try:
            source: Fetchable = source_module.Source(**source_args)  # type: ignore
        except Exception as e:
            _LOGGER.error(
                f"error creating source {source_name} with arguments "
                f"{source_args}: {e}\n"
                "This is usually caused by a stale/invalid configuration, e.g. "
                "after the source's arguments changed in an update, or a "
                "'customize' entry that was nested under 'args' instead of "
                "being a sibling of it. Please check the source's "
                f"documentation and reconfigure it.\n{traceback.format_exc()}"
            )
            return None

        # read metadata from Source class first, fall back to module level
        source_cls = source_module.Source
        title: str = (
            getattr(source_cls, "TITLE", None)
            or getattr(source_module, "TITLE", "")
            or ""
        )
        description: str = (
            getattr(source_cls, "DESCRIPTION", None)
            or getattr(source_module, "DESCRIPTION", "")
            or ""
        )
        url: str = (
            getattr(source_cls, "URL", None) or getattr(source_module, "URL", "") or ""
        )
        if ignore_duplicates is None:
            ignore_duplicates = _resolve_ignore_duplicates_default(
                source_cls, source_module
            )

        # create source shell
        g = SourceShell(
            source=source,
            customize=customize,
            title=title,
            description=description,
            url=url,
            calendar_title=calendar_title,
            unique_id=calc_unique_source_id(source_name, source_args),
            day_offset=day_offset,
            ignore_duplicates=ignore_duplicates,
            show_original_label=show_original_label,
            display_language=display_language,
        )

        return g


def calc_unique_source_id(source_name: str, source_args) -> str:
    return source_name + str(sorted(source_args.items()))


def _resolve_ignore_duplicates_default(source_cls, source_module) -> bool:
    """A source's declared default for the "Ignore Duplicate Entries per Day"
    option: ``IGNORE_DUPLICATES_DEFAULT`` on the Source class (pipeline) first,
    else the same name at module level (legacy), else ``False``. Same
    class-then-module precedence already used for TITLE/DESCRIPTION/URL.
    """
    cls_value = getattr(source_cls, "IGNORE_DUPLICATES_DEFAULT", None)
    if cls_value is not None:
        return bool(cls_value)
    return bool(getattr(source_module, "IGNORE_DUPLICATES_DEFAULT", False))


def _load_source_class(source_name: str):
    """Import a source module and return its Source class, or None."""
    try:
        source_module: SourceModule = cast(
            SourceModule,
            importlib.import_module(f"waste_collection_schedule.source.{source_name}"),
        )
        return source_module.Source, source_module
    except Exception:
        return None, None


def default_ignore_duplicates(source_name: str) -> bool:
    """The same resolution as ``SourceShell.create``, from just a source name.

    For the config flow to pre-fill the "Ignore Duplicate Entries per Day"
    option with the source's own opinion before the user has ever set it
    explicitly on this config entry. Returns ``False`` (never raises) if the
    source can't be imported — the config flow shouldn't fail over a
    pre-filled checkbox value.
    """
    source_cls, source_module = _load_source_class(source_name)
    if source_cls is None:
        return False
    return _resolve_ignore_duplicates_default(source_cls, source_module)


def source_supports_show_original_label(source_name: str) -> bool:
    """Whether ``source_name``'s transform declares ``carry_raw_label``.

    For the config flow to decide whether the "show original provider
    label" option is even relevant for this source — most sources never
    set it, and showing an always-no-op checkbox for them is confusing
    (#7426). Returns ``False`` (never raises) if the source can't be
    imported, has no ``transform`` (a ``classify()``-based source), or
    isn't a pipeline source at all (legacy sources have no transformer
    concept, so this never applies to them).
    """
    source_cls, _ = _load_source_class(source_name)
    transform = getattr(source_cls, "transform", None)
    return bool(getattr(transform, "carries_raw_label", False))
