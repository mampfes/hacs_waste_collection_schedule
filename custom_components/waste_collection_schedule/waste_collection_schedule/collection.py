import datetime
import logging
from typing import TYPE_CHECKING, Any, Union, overload

from .colors import normalize_color
from .waste_types import (
    DEFAULT_DISPLAY_LANGUAGE,
    WasteType,
    display_name,
    normalize_language,
)

_LOGGER = logging.getLogger(__name__)


def _clean_optional_str(value):
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    stripped = value.strip()
    return stripped or None


class Collection:
    """A single waste collection event: (date, WasteType).

    New-style (preferred): Collection(date=..., waste_type=GENERAL_WASTE)
    Sources using BaseSource return these directly.
    """

    if TYPE_CHECKING:
        # The package exports the ``CollectionFactory`` callable as
        # ``Collection``. These TYPE_CHECKING-only overloads describe both the
        # call shapes that the factory accepts at runtime: the new-style
        # ``Collection(date=..., waste_type=...)`` and the legacy
        # ``Collection(date=..., t=..., icon=...)``. They affect type checking
        # only; the runtime ``__init__`` below is unchanged.
        @overload
        def __init__(
            self,
            date: datetime.date,
            waste_type: WasteType,
            *,
            color: str | None = None,
        ): ...

        @overload
        def __init__(
            self,
            date: datetime.date,
            t: str,
            icon: str | None = ...,
            picture: str | None = ...,
            location: str | None = ...,
            description: str | None = ...,
            *,
            color: str | None = ...,
        ): ...

        def __init__(self, date: datetime.date, *args: Any, **kwargs: Any): ...

    else:

        def __init__(
            self,
            date: datetime.date,
            waste_type: WasteType,
            *,
            color: str | None = None,
        ):
            self._init_impl(date, waste_type, color)

    def _init_impl(
        self, date: datetime.date, waste_type: WasteType, color: str | None = None
    ):
        self._date = date
        self._waste_type = waste_type
        self._source_color = normalize_color(color)
        self._color_override: str | None = None
        self._color_override_source = "customize"
        self._type_override: str | None = None
        self._customize_key: str | None = None
        self._color_customize_key: str | None = None
        self._icon_override: str | None = None
        self._picture: str | None = None
        self._location: str | None = None
        self._description: str | None = None
        # None means an all-day collection.
        self._start_time: datetime.time | None = None
        self._end_time: datetime.time | None = None
        self._original_label: str | None = None
        self._bin_label: str | None = None
        # True only when _description was filled in by a transformer's
        # carry_raw_label fallback (transformers.BaseTransformer._collections),
        # never when the source set its own description (e.g. via
        # description_key, real ICS DESCRIPTION metadata). Lets a consumer
        # (SourceShell's "show original label" option) clear just the
        # auto-carried fallback text without ever touching a source's genuine
        # per-event description.
        self._description_is_raw_label_fallback: bool = False
        # Language of the canonical display name (``type``). Bound by whoever
        # renders the collection (SourceShell, the config flow) rather than read
        # from a process-wide setting, so concurrent fetches with different
        # languages cannot see each other's labels (#7025).
        self._display_language: str = DEFAULT_DISPLAY_LANGUAGE

    @property
    def date(self) -> datetime.date:
        return self._date

    @property
    def daysTo(self) -> int:
        return (self._date - datetime.datetime.now().date()).days

    @property
    def waste_type(self) -> WasteType:
        return self._waste_type

    @property
    def display_language(self) -> str:
        return self._display_language

    def set_display_language(self, language: str | None) -> None:
        """Render ``type`` in ``language`` (base code; falls back to English)."""
        self._display_language = normalize_language(language)

    @property
    def type(self) -> str:
        return self._type_override or display_name(
            self._waste_type, self._display_language
        )

    @property
    def icon(self) -> str:
        return self._icon_override or self._waste_type.icon

    @property
    def color(self) -> str:
        """Effective display color: user override, source, then canonical default."""
        return self._color_override or self._source_color or self._waste_type.color

    @property
    def color_source(self) -> str:
        if self._color_override is not None:
            return self._color_override_source
        return "source" if self._source_color is not None else "default"

    def set_source_color(self, color: str | None):
        """Attach a provider's display color without changing the global type."""
        self._source_color = normalize_color(color)

    def set_color(self, color: str | None, *, source: str = "customize"):
        """Set or clear a user customization, preserving the source default."""
        self._color_override = normalize_color(color)
        self._color_override_source = source

    @property
    def picture(self):
        return self._picture

    @property
    def location(self):
        return self._location

    @property
    def description(self):
        # A transformer's carry_raw_label fallback that just repeats the
        # canonical name in the bound display language adds nothing. This is
        # decided here, at render time, because the transformer runs inside
        # fetch() and does not know the display language (#7025).
        if (
            self._description_is_raw_label_fallback
            and self._description
            == display_name(self._waste_type, self._display_language)
        ):
            return None
        return self._description

    @property
    def start_time(self) -> datetime.time | None:
        """Local start time; None means an all-day collection."""
        return self._start_time

    @property
    def end_time(self) -> datetime.time | None:
        return self._end_time

    def set_times(
        self, start: datetime.time | None, end: datetime.time | None = None
    ) -> None:
        """Set the time window of a collection that is not all-day."""
        self._start_time = start
        self._end_time = end if start is not None else None

    def _times_dict(self) -> dict[str, str]:
        times = {"start_time": self._start_time, "end_time": self._end_time}
        return {k: v.strftime("%H:%M") for k, v in times.items() if v is not None}

    @property
    def original_label(self) -> str | None:
        """Provider label for filtering and metadata, independent of description."""
        return self._original_label

    def set_original_label(
        self, label: str | None, *, for_identity: bool = True
    ) -> None:
        """Retain the label; use it for bin identity only when the source opts in."""
        self._original_label = _clean_optional_str(label)
        self._bin_label = self._original_label if for_identity else None

    @property
    def _bin_identity(self) -> str:
        return self._bin_label or self.waste_type.id

    def _merge_description(self, other: "Collection") -> None:
        # An equal genuine description must promote a fallback too; otherwise
        # a later language change could hide the source's own metadata.
        if (
            other.description
            and other.description == self.description
            and not other.description_is_raw_label_fallback
        ):
            self._description_is_raw_label_fallback = False
        if other.description and other.description != self.description:
            self.set_description(
                ", ".join(
                    dict.fromkeys(filter(None, [self.description, other.description]))
                )
            )

    @property
    def description_is_raw_label_fallback(self) -> bool:
        """True when ``description`` came from a transformer's carry_raw_label
        fallback, not from the source's own description_key/metadata."""
        return self._description_is_raw_label_fallback

    def set_description_from_raw_label(self, description):
        """Set ``description`` and mark it as a carry_raw_label fallback.

        Used only by ``transformers.BaseTransformer._collections`` — a
        consumer wanting to hide just the auto-carried label (and never a
        source's genuine per-event description) checks
        ``description_is_raw_label_fallback`` before clearing it.
        """
        self._description = _clean_optional_str(description)
        if self._original_label is None:
            self.set_original_label(description)
        self._description_is_raw_label_fallback = True

    def set_type(self, t: str):
        self._type_override = t

    def set_icon(self, icon: str):
        self._icon_override = icon

    def set_picture(self, picture: str):
        self._picture = picture

    def set_date(self, date: datetime.date):
        self._date = date

    def set_location(self, location):
        self._location = _clean_optional_str(location)

    def set_description(self, description):
        self._description = _clean_optional_str(description)
        self._description_is_raw_label_fallback = False

    def as_dict(self) -> dict:
        d = {
            "date": self._date.isoformat(),
            "type": self.type,
            "type_id": self.waste_type.id,
            "original_label": self.original_label,
            "color": self.color,
            "color_source": self.color_source,
            "icon": self.icon,
            "picture": self.picture,
        }
        if self._location is not None:
            d["location"] = self._location
        if self.description is not None:
            d["description"] = self.description
        d.update(self._times_dict())
        return d

    # State that as_dict() (the display view) drops but customize and the
    # aggregator read, so a stored collection is restored exactly.
    _STORED_STATE = (
        "source_color",
        "color_override",
        "color_override_source",
        "color_customize_key",
        "type_override",
        "customize_key",
        "icon_override",
        "picture",
        "location",
        "description",
        "original_label",
        "bin_label",
        "description_is_raw_label_fallback",
    )

    def as_storage_dict(self) -> dict:
        """Return the full state for from_storage_dict().

        Changing the keys needs a version bump of every Store that persists it.
        """
        wt = self._waste_type
        return {
            "date": self._date.isoformat(),
            "waste_type": {
                "id": wt.id,
                "icon": wt.icon,
                "color": wt.color,
                "names": wt.names,
            },
            **{k: getattr(self, f"_{k}") for k in self._STORED_STATE},
            # optional keys: all-day entries are stored as before
            **self._times_dict(),
        }

    @staticmethod
    def from_storage_dict(d: dict) -> "Collection":
        """Rebuild a collection from as_storage_dict()."""
        from .waste_types import ALL_TYPES

        # canonical types from the catalogue: newer names, icons and colours
        # apply, and identity checks such as `waste_type is PAPER` hold
        waste_type = next(
            (t for t in ALL_TYPES if t.id == d["waste_type"]["id"]), None
        ) or WasteType(**d["waste_type"])
        c = Collection(datetime.date.fromisoformat(d["date"]), waste_type)
        for k in Collection._STORED_STATE:
            setattr(c, f"_{k}", d[k])
        c.set_times(
            *(
                datetime.time.fromisoformat(d[k]) if k in d else None
                for k in ("start_time", "end_time")
            )
        )
        return c

    def __getitem__(self, key):
        return self.as_dict()[key]

    def __setitem__(self, key, value):
        if key == "type":
            self.set_type(value)
        elif key == "icon":
            self.set_icon(value)
        elif key == "picture":
            self.set_picture(value)
        elif key == "date":
            self._date = (
                datetime.date.fromisoformat(value) if isinstance(value, str) else value
            )
        elif key == "location":
            self.set_location(value)
        elif key == "description":
            self.set_description(value)

    def __contains__(self, key):
        return key in self.as_dict()

    def get(self, key, default=None):
        return self.as_dict().get(key, default)

    def update(self, d: dict):
        for k, v in d.items():
            self[k] = v

    # Read-side Mapping protocol. The pre-refactor Collection subclassed ``dict``
    # ("to enable JSON serialization"), so ``dict(c)``, ``{**c}``, ``len(c)``,
    # iteration and ``c.items()/keys()/values()`` all worked — chiefly for
    # user-authored value/date templates that receive the collection as their
    # variable. This restores that surface over ``as_dict()`` without
    # reintroducing dict inheritance (which would clash with the custom
    # __eq__/__hash__). Note: ``json.dumps(c)`` still needs ``c.as_dict()`` — a
    # plain object is not JSON-encodable the way a dict subclass was.
    def keys(self):
        return self.as_dict().keys()

    def values(self):
        return self.as_dict().values()

    def items(self):
        return self.as_dict().items()

    def __iter__(self):
        return iter(self.as_dict())

    def __len__(self):
        return len(self.as_dict())

    @property
    def _identity_key(self) -> str:
        """Stable, locale-independent identity for equality and hashing.

        Uses the type override when one was set (legacy ``set_type``), else the
        canonical ``WasteType.id``. Deliberately NOT ``self.type`` (the display
        name), which follows the UI language, so two collections must not
        compare equal in one language and unequal in another.
        """
        return self._type_override or self._waste_type.id

    def __repr__(self):
        return f"Collection{{date={self.date}, waste_type={self._waste_type.id}}}"

    def __eq__(self, other):
        if not isinstance(other, Collection):
            return NotImplemented
        return self.date == other.date and self._identity_key == other._identity_key

    def __hash__(self):
        return hash((self.date, self._identity_key))


class LegacyCollection(Collection):
    """Adapter for old-style sources that pass t= and icon= strings."""

    def __init__(
        self,
        date: datetime.date,
        t: str,
        icon=None,
        picture=None,
        location=None,
        description=None,
        *,
        color: str | None = None,
    ):
        from .waste_types import OTHER

        ad_hoc = WasteType(
            id=f"legacy_{t}",
            icon=icon or OTHER.icon,
            color=OTHER.color,
            names={"en": t},
        )
        super().__init__(date=date, waste_type=ad_hoc, color=color)
        self._picture = picture
        self._location = _clean_optional_str(location)
        self._description = _clean_optional_str(description)


def _collection_factory(
    date: datetime.date,
    t=None,
    icon=None,
    picture=None,
    location=None,
    description=None,
    waste_type=None,
    *,
    color: str | None = None,
) -> Collection:
    if waste_type is not None:
        c = Collection(date=date, waste_type=waste_type, color=color)
        if picture is not None:
            c.set_picture(picture)
        if location is not None:
            c.set_location(location)
        if description is not None:
            c.set_description(description)
        return c
    if t is not None:
        return LegacyCollection(
            date=date,
            t=t,
            color=color,
            icon=icon,
            picture=picture,
            location=location,
            description=description,
        )
    raise ValueError("Collection requires either waste_type or t parameter")


class _CollectionMeta:
    def __call__(self, *args, **kwargs):
        return _collection_factory(*args, **kwargs)

    def __instancecheck__(self, instance):
        return isinstance(instance, Collection)

    def __subclasscheck__(self, subclass):
        return issubclass(subclass, Collection)

    # The package exports this factory instance as ``Collection`` for backward
    # compatibility. Existing sources annotate with ``Collection | None``, which
    # is evaluated at definition time, so the instance must support ``|`` like a
    # real class would. Delegate to the underlying Collection class.
    def __or__(self, other):
        return Union[Collection, other]  # noqa: UP007

    def __ror__(self, other):
        return Union[other, Collection]  # noqa: UP007


if TYPE_CHECKING:
    # At runtime ``CollectionFactory`` is a ``_CollectionMeta`` instance that
    # constructs the right Collection/LegacyCollection and supports
    # ``isinstance`` / ``|``. The package exports it as ``Collection``. Type
    # checkers need a real class so that both annotations (``list[Collection]``)
    # and the legacy constructor call (``Collection(date=..., t=..., icon=...)``)
    # type-check. ``Collection`` (below) carries a TYPE_CHECKING-only overload
    # accepting the legacy keyword arguments, so aliasing the factory to the
    # class is exact for the type checker.
    CollectionFactory = Collection
else:
    CollectionFactory = _CollectionMeta()


class CollectionGroup:
    """A group of collections on the same date (for calendar/sensor display)."""

    def __init__(self, date: datetime.date):
        self._date = date
        self._icon: str | None = None
        self._picture: str | None = None
        self._color: str | None = None
        self._types: list[str] = []
        self._collections: list[dict] = []
        self._locations: list[str] = []
        self._descriptions: list[str] = []

    @staticmethod
    def create(group):
        x = CollectionGroup(group[0].date)
        # Like the icon, a group shows one color: a lone collection's own, else
        # the first one's (the icon is generic there, but a card still needs a color).
        x._color = group[0].color
        if len(group) == 1:
            x._icon = group[0].icon
            x._picture = group[0].picture
        else:
            x._icon = f"mdi:numeric-{len(group)}-box-multiple"
        x._types = [it.type for it in group]
        x._collections = [it.as_dict() for it in group]

        ordered_locs = [
            it.location.strip()
            for it in group
            if isinstance(it.location, str) and it.location.strip()
        ]
        x._locations = list(dict.fromkeys(ordered_locs))

        ordered_descs = [
            it.description.strip()
            for it in group
            if isinstance(it.description, str) and it.description.strip()
        ]
        x._descriptions = list(dict.fromkeys(ordered_descs))

        return x

    @property
    def date(self) -> datetime.date:
        return self._date

    @property
    def daysTo(self) -> int:
        return (self._date - datetime.datetime.now().date()).days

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
    def types(self) -> list:
        return self._types

    @property
    def locations(self):
        return self._locations or None

    @property
    def location(self):
        return ", ".join(self._locations) if self._locations else None

    @property
    def descriptions(self):
        return self._descriptions or None

    @property
    def description(self):
        return ", ".join(self._descriptions) if self._descriptions else None

    def as_dict(self) -> dict:
        d = {
            "date": self._date.isoformat(),
            "icon": self._icon,
            "picture": self._picture,
            "types": self._types,
            "collections": self._collections,
        }
        if self._locations:
            d["locations"] = self._locations
            d["location"] = ", ".join(self._locations)
        if self._descriptions:
            d["descriptions"] = self._descriptions
            d["description"] = ", ".join(self._descriptions)
        return d

    def __getitem__(self, key):
        return self.as_dict()[key]

    def __contains__(self, key):
        return key in self.as_dict()

    def get(self, key, default=None):
        return self.as_dict().get(key, default)

    # Read-side Mapping protocol, as on Collection (the pre-refactor
    # CollectionGroup also subclassed dict). Restores dict(g), {**g}, len(g),
    # iteration and g.items()/keys()/values() for templates.
    def keys(self):
        return self.as_dict().keys()

    def values(self):
        return self.as_dict().values()

    def items(self):
        return self.as_dict().items()

    def __iter__(self):
        return iter(self.as_dict())

    def __len__(self):
        return len(self.as_dict())

    def __repr__(self):
        return f"CollectionGroup{{date={self.date}, types={self.types}}}"


CollectionBase = Collection
