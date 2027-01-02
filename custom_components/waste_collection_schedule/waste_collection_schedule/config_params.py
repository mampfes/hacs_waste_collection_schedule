"""Standard configuration parameter types for waste collection sources.

Each param type declares what information the source needs from the user
and how the framework should collect it (GUI widget, validation, labels).

Sources declare PARAMS as a list of param types. The framework reads
these to build the config flow GUI automatically.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from waste_collection_schedule.exceptions import (
    SourceArgumentExceptionMultiple,
    SourceArgumentRequired,
)
from waste_collection_schedule.field_terms import (
    ADDRESS,
    API_KEY,
    AREA_ID,
    CITY,
    CITY_ID,
    CUSTOMER_NUMBER,
    DISTRICT,
    HOUSE_NUMBER,
    LATITUDE,
    LOCATION,
    LOCATION_ID,
    LONGITUDE,
    MUNICIPALITY,
    POSTCODE,
    SERVICE_ID,
    STREET,
    UPRN,
    WASTE_TYPES,
    FieldTerm,
)


@dataclass(frozen=True)
class ConfigParam:
    """Base for all config parameter types."""

    # How this param maps to Source.__init__ kwargs
    fields: dict[str, str]  # {"init_param_name": "display_label", ...}

    # Standard labels per language ({lang: {field_name: label}}). The doc/
    # translation generator (update_docu_links.py) writes these into the
    # generated config-flow translations, so the UI shows localised labels.
    # Languages may be a subset of the allowlist; missing ones fall back to en.
    labels: dict[str, dict[str, str]] = field(default_factory=dict)

    # Description per language
    descriptions: dict[str, dict[str, str]] = field(default_factory=dict)

    # The widget type the config flow should render. One of: "text", "select",
    # "map", "location", "uprn_lookup", "postcode", "address", "dependent_select",
    # "cascading_select", "alternatives", "integer" (NumberSelector, box mode),
    # "boolean" (BooleanSelector), "object" (ObjectSelector, arbitrary
    # dict/YAML). This is the discriminator the config-flow schema builder
    # switches on to pick a selector; add new widget kinds additively (never
    # repurpose an existing string), so existing PARAMS keep rendering
    # unchanged.
    widget: str = "text"

    # Whether the user must provide a value for every field in this param.
    required: bool = True

    # Default values per field ({field_name: default}). Applied before
    # validation, so a field with a default is satisfied without user input.
    # Typed Any (not just str) so a boolean()/integer() default keeps its
    # native type through apply_defaults into Source.__init__.
    defaults: dict[str, Any] = field(default_factory=dict)

    # How to normalise a supplied value, per field ({field_name: callable}).
    # Applied after defaults and before validation, and only to a value that is
    # not None, so an unset optional field stays None rather than becoming the
    # string "None". Populated automatically from the FieldTerm's `coerce` (a
    # UPRN is text whoever asks for it), or explicitly for a one-off.
    coercions: dict[str, Any] = field(default_factory=dict)

    # Mutually-exclusive input groups, each a tuple of field names. When set
    # (see ``alternatives``), validation requires exactly one group to be fully
    # provided rather than every field.
    groups: tuple[tuple[str, ...], ...] = ()

    # For a "select" widget (``dropdown``): the fixed option list the config
    # flow renders as a dropdown. Empty for other widgets. By default the
    # selector accepts custom values; translated and labeled lists are fixed.
    options: list[str | tuple[str, str]] = field(default_factory=list)

    # Optional key under Home Assistant's selector translations for the options.
    translation_key: str | None = None

    # For an "alternatives" widget: the flattened member params, each keeping its
    # own widget/options. The config-flow schema builder renders each member
    # field with its proper selector (all forced optional) instead of falling
    # back to free text (#6940). Empty for non-alternatives params.
    members: tuple["ConfigParam", ...] = field(default_factory=tuple)


def _title(field_name: str, label: str | None) -> str:
    """A field's display label: the explicit ``label`` or a Title-Cased name."""
    return label or field_name.replace("_", " ").title()


def _labels(
    field_name: str, english: str, others: dict[str, str] | None
) -> dict[str, dict[str, str]]:
    """The label of one field by language, for a field without a FieldTerm."""
    return {
        language: {field_name: text}
        for language, text in {"en": english, **(others or {})}.items()
    }


def _compose(
    widget: str,
    *bindings: "tuple[FieldTerm, str]",
    optional: bool = False,
    defaults: dict[str, str] | None = None,
    groups: tuple[tuple[str, ...], ...] = (),
) -> ConfigParam:
    """Build a ConfigParam by binding standard ``FieldTerm``s to wire names.

    Each binding is ``(term, wire_name)``: the term supplies the label and help
    text in every supported language, the wire name is how the value reaches
    ``Source.__init__``/the server. This keeps the field's meaning (and its
    localisation) standard while only the wire name varies per source.
    """
    fields: dict[str, str] = {}
    labels: dict[str, dict[str, str]] = {}
    descriptions: dict[str, dict[str, str]] = {}
    coercions: dict[str, Any] = {}
    for term, wire in bindings:
        fields[wire] = term.labels["en"]
        for lang, label in term.labels.items():
            labels.setdefault(lang, {})[wire] = label
        for lang, help_text in term.descriptions.items():
            descriptions.setdefault(lang, {})[wire] = help_text
        if term.coerce is not None:
            coercions[wire] = term.coerce
    return ConfigParam(
        fields=fields,
        widget=widget,
        labels=labels,
        descriptions=descriptions,
        required=(not optional) and not groups,
        defaults=defaults or {},
        coercions=coercions,
        groups=groups,
    )


def _term_label_maps(
    bindings: "list[tuple[str, FieldTerm | str | None]]",
) -> tuple[dict[str, str], dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Resolve ``(wire_name, term-or-label)`` bindings to fields/labels/descriptions.

    Used by the cascade params, whose levels may be a plain label string or a
    standard ``FieldTerm`` (preferred, multilingual).
    """
    fields: dict[str, str] = {}
    labels: dict[str, dict[str, str]] = {}
    descriptions: dict[str, dict[str, str]] = {}
    for wire, term_or_label in bindings:
        if isinstance(term_or_label, FieldTerm):
            fields[wire] = term_or_label.labels["en"]
            for lang, label in term_or_label.labels.items():
                labels.setdefault(lang, {})[wire] = label
            for lang, help_text in term_or_label.descriptions.items():
                descriptions.setdefault(lang, {})[wire] = help_text
        else:
            display = _title(wire, term_or_label)
            fields[wire] = display
            labels.setdefault("en", {})[wire] = display
    return fields, labels, descriptions


def apply_defaults(params: Sequence[ConfigParam], values: dict) -> dict:
    """Return ``values`` with every declared field present.

    A field with a declared default gets that default when missing or empty. A
    field of a non-required param gets ``None``, so that every field declared in
    PARAMS is a key in the result whether or not the user supplied it. Without
    that, an omitted optional field was absent from ``source.params`` while an
    omitted defaulted one was present, so a source could only be sure of reading
    it with ``.get()`` and could not tell "not configured" apart from "not a
    field of this source". It also meant an ``__init__`` written as
    ``ort: str | None = None`` was doing real work, since deleting it changed the
    key from present-and-None to absent.

    A field with a declared default never takes the ``None``, whatever that
    default is. Otherwise ``text_field("address_suffix", default="")`` is
    unreachable: the default is applied and then immediately overwritten,
    because the ``None``-filling pass reads ``""`` as unset. That mattered
    beyond the declaration being decorative, since these fields are
    interpolated into outgoing requests, and ``requests`` drops a ``None`` form
    value entirely where ``""`` is sent as an empty field (#7138).
    """
    prepared = dict(values)
    for param in params:
        for field_name, default in param.defaults.items():
            if prepared.get(field_name) in (None, ""):
                prepared[field_name] = default
        if not param.required:
            for field_name in param.fields:
                # A declared default is a deliberate value, including "". Only a
                # field with no default falls through to None.
                if field_name in param.defaults:
                    continue
                # An empty string counts as unset here for the same reason it does
                # above: the config flow submits "" for an optional text box the
                # user never filled in, and that must not read differently from
                # the same field omitted in YAML.
                if prepared.get(field_name) in (None, ""):
                    prepared[field_name] = None
    return prepared


def apply_coercions(params: Sequence[ConfigParam], values: dict) -> dict:
    """Return ``values`` with each field normalised by its declared coercion.

    Runs after ``apply_defaults`` so a declared default is normalised the same way
    a user-supplied value is, and before ``validate`` so validation and every
    later stage see one canonical form.

    A None value is left alone: an unset optional field must stay None rather
    than become the string ``"None"``, which is what a naive ``str()`` over the
    whole dict would produce (and what one provider was briefly asked for, see
    ``abfall_lro_de``).
    """
    prepared = dict(values)
    for param in params:
        for field_name, coerce in param.coercions.items():
            if prepared.get(field_name) is not None:
                prepared[field_name] = coerce(prepared[field_name])
    return prepared


def validate(params: Sequence[ConfigParam], values: dict) -> None:
    """Validate user-supplied values against declared PARAMS.

    Raises SourceArgumentRequired for any field of a required ConfigParam that
    is absent or empty. For a param declaring mutually-exclusive ``groups`` (see
    ``alternatives``), requires exactly one group to be fully provided.
    """
    for param in params:
        if param.groups:
            provided = [
                group
                for group in param.groups
                if all(values.get(f) not in (None, "") for f in group)
            ]
            # Exactly one group must be fully provided: zero means nothing was
            # entered, more than one means the mutually-exclusive groups were
            # both filled in (e.g. UPRN *and* postcode), which is ambiguous.
            if len(provided) != 1:
                raise SourceArgumentExceptionMultiple(
                    list(param.fields),
                    "provide exactly one of: "
                    + " or ".join(
                        "(" + " + ".join(group) + ")" for group in param.groups
                    ),
                )
            continue
        if not param.required:
            continue
        for field_name in param.fields:
            value = values.get(field_name)
            if value is None or value == "":
                raise SourceArgumentRequired(
                    field_name,
                    "this argument is required.",
                )


def coords(lat: str = "lat", lon: str = "lon") -> ConfigParam:
    """Location by map/coordinates. Framework shows a map picker."""
    return _compose("map", (LATITUDE, lat), (LONGITUDE, lon))


def location(field: str = "location", *, optional: bool = False) -> ConfigParam:
    """Map picker storing latitude and longitude together under one field."""
    return _compose("location", (LOCATION, field), optional=optional)


def uprn(field_name: str = "uprn") -> ConfigParam:
    """UK Unique Property Reference Number. Framework shows address lookup."""
    return _compose("uprn_lookup", (UPRN, field_name))


def postcode(
    postcode_field: str = "postcode",
    house_field: str | None = None,
) -> ConfigParam:
    """Postcode with optional house number."""
    bindings = [(POSTCODE, postcode_field)]
    if house_field:
        bindings.append((HOUSE_NUMBER, house_field))
    return _compose("postcode", *bindings)


def address(
    street_field: str = "street",
    number: str = "house_number",
    postcode_field: str = "postcode",
    city_field: str | None = None,
) -> ConfigParam:
    """Full address entry with optional city."""
    bindings = [
        (STREET, street_field),
        (HOUSE_NUMBER, number),
        (POSTCODE, postcode_field),
    ]
    if city_field:
        bindings.append((CITY, city_field))
    return _compose("address", *bindings)


def municipality(field: str = "municipality", *, optional: bool = False) -> ConfigParam:
    """Municipality / commune (standard field; bind to a wire name)."""
    return _compose("text", (MUNICIPALITY, field), optional=optional)


def city(field: str = "city", *, optional: bool = False) -> ConfigParam:
    """City / town (standard field; bind to a wire name)."""
    return _compose("text", (CITY, field), optional=optional)


def district(field: str = "district", *, optional: bool = False) -> ConfigParam:
    """District / part of a municipality (standard field)."""
    return _compose("text", (DISTRICT, field), optional=optional)


def street(field: str = "street", *, optional: bool = False) -> ConfigParam:
    """Street (standard field; bind to a wire name)."""
    return _compose("text", (STREET, field), optional=optional)


def house_number(field: str = "house_number", *, optional: bool = False) -> ConfigParam:
    """House number (standard field; bind to a wire name)."""
    return _compose("text", (HOUSE_NUMBER, field), optional=optional)


def street_address(field: str = "address", *, optional: bool = False) -> ConfigParam:
    """A whole address on one line, as a single free-text field.

    For a provider whose lookup takes the address as one string ("15 Melville
    Street, Albany WA 6330"), rather than the separate street/number/postcode
    inputs that ``address()`` renders. Use this instead of
    ``text_field("address", "Street Address")``: the label and help come from the
    standard ADDRESS term in every supported language, and the value is stripped
    on the way in, which an exact-match lookup usually depends on.
    """
    return _compose("text", (ADDRESS, field), optional=optional)


def location_id(field: str = "location_id", *, optional: bool = False) -> ConfigParam:
    """An opaque per-location identifier (standard field)."""
    return _compose("text", (LOCATION_ID, field), optional=optional)


def area_id(field: str = "area_id", *, optional: bool = False) -> ConfigParam:
    """An opaque per-area identifier (standard field)."""
    return _compose("text", (AREA_ID, field), optional=optional)


def city_id(field: str = "city_id", *, optional: bool = False) -> ConfigParam:
    """An opaque per-city identifier (standard field)."""
    return _compose("text", (CITY_ID, field), optional=optional)


def service_id(field: str = "service_id", *, optional: bool = False) -> ConfigParam:
    """A provider/service identifier (standard field)."""
    return _compose("text", (SERVICE_ID, field), optional=optional)


def customer_number(
    field: str = "customer_number", *, optional: bool = False
) -> ConfigParam:
    """A customer/account number (standard field)."""
    return _compose("text", (CUSTOMER_NUMBER, field), optional=optional)


def waste_types(field: str = "waste_types", *, optional: bool = True) -> ConfigParam:
    """An optional waste-type filter (standard field; optional by default)."""
    return _compose("text", (WASTE_TYPES, field), optional=optional)


def dropdown(
    field_name: str,
    options: Sequence[str | tuple[str, str]],
    label: str | FieldTerm | None = None,
    optional: bool = False,
    default: str | None = None,
    translation_key: str | None = None,
) -> ConfigParam:
    """Select from a fixed list of options.

    Use (display label, stored value) pairs for fixed choices with names
    that do not need translation. Plain strings keep their existing behaviour.

    Required by default; pass ``optional=True`` for a selection the source can
    do without (e.g. a manual override that otherwise auto-resolves), or
    ``default=`` for one that has a sensible pre-filled choice. A default makes
    the field optional, as it does everywhere else, and belongs here rather than
    in an ``__init__`` signature so ``PARAMS`` stays the single source of truth.
    """
    if isinstance(label, FieldTerm):
        fields, labels, descriptions = _term_label_maps([(field_name, label)])
    else:
        display = _title(field_name, label)
        fields = {field_name: display}
        labels = {"en": {field_name: display}}
        descriptions = {}
    return ConfigParam(
        fields=fields,
        widget="select",
        labels=labels,
        descriptions=descriptions,
        defaults={field_name: default} if default is not None else {},
        required=default is None and not optional,
        options=list(options),
        translation_key=translation_key,
    )


def dependent_select(
    parent_field: str,
    child_field: str,
    label: str | None = None,
    child_label: str | None = None,
) -> ConfigParam:
    """Cascading two-level dropdown (e.g. municipality → district).

    The parent value is collected first; the child selector is then populated
    by calling ``Source.get_choices(parent_value)`` with the chosen parent.

    Sources that use this param MUST implement a class method that returns the
    child options for a given parent::

        @classmethod
        def get_choices(cls, parent_value: str) -> list[str]:
            ...

    Sources MAY also implement a class method that returns the parent options::

        @classmethod
        def get_parent_choices(cls) -> list[str]:
            ...

    When ``get_parent_choices`` is present the config flow renders the parent as
    a dropdown of those options; when it is absent the parent is a free-text
    field (the source resolves a typed value in ``get_choices``/``__init__``).
    Both methods run at config-flow time and may fetch live, so the framework
    calls them off the event loop.
    """
    parent_display = _title(parent_field, label)
    child_display = _title(child_field, child_label)
    return ConfigParam(
        fields={parent_field: parent_display, child_field: child_display},
        widget="dependent_select",
        labels={
            "en": {parent_field: parent_display, child_field: child_display},
        },
        descriptions={
            "en": {
                parent_field: f"Select your {parent_display.lower()}.",
                child_field: f"Select your {child_display.lower()} (depends on {parent_display}).",
            },
        },
    )


def cascading_select(
    *levels: str | tuple[str, str | FieldTerm],
    labels: dict[str, dict[str, str]] | None = None,
) -> ConfigParam:
    """An N-level cascading dropdown (the general form of ``dependent_select``).

    Each level's options are fetched from the source given the levels chosen so
    far, so a provider with a kommune -> district -> street -> house-number
    wizard is expressible in one param. Each ``level`` is a field name, a
    ``(field, label)`` pair for a custom English label, or a ``(field, term)``
    pair binding a standard ``FieldTerm`` (preferred: multilingual label/help).

    The source MUST implement a class method that returns the options for one
    level given the prior selections::

        @classmethod
        def get_choices(cls, field: str, selections: dict[str, str]) -> list[str] | list[tuple[str, str]]:
            ...

    A returned option may be a plain string (label and stored value are the
    same) or a ``(label, value)`` pair, so the dropdown can show a human name
    while storing an opaque id. A level whose ``get_choices`` returns ``[]`` for
    the current selections is not applicable and is skipped.

    Levels are individually optional in the form (the cascade requiredness is
    data-dependent); pair the source with ``RAISE_ON_EMPTY = True`` so an
    incomplete selection surfaces as a clear error rather than empty data.
    """
    bindings: list[tuple[str, FieldTerm | str | None]] = []
    for level in levels:
        if isinstance(level, tuple):
            bindings.append((level[0], level[1]))
        else:
            bindings.append((level, None))
    fields, built_labels, descriptions = _term_label_maps(bindings)
    return ConfigParam(
        fields=fields,
        widget="cascading_select",
        labels=labels or built_labels,
        descriptions=descriptions,
        required=False,
    )


def multi_value_lookup(
    lookup_field: str,
    result_fields: list[str],
    label: str | None = None,
) -> ConfigParam:
    """Define one user input that the source resolves to multiple internal params.

    Example: the user enters a postcode, the source looks it up and stores
    both an area_id and a district_id internally.  The framework collects the
    single lookup_field value; the Source.__init__ is responsible for the
    resolution logic that populates the internal state.

    Unlike address(), this does NOT pass the result fields to Source.__init__
    as kwargs — only lookup_field is passed.  The source handles the mapping
    internally (e.g. by calling an API in __init__).
    """
    display = _title(lookup_field, label)
    return ConfigParam(
        fields={lookup_field: display},
        widget="text",
        labels={
            "en": {lookup_field: display},
        },
        descriptions={
            "en": {
                lookup_field: f"Enter your {display.lower()}. The source will resolve it to the required internal parameters.",
            },
        },
    )


def text_field(
    field_name: str,
    label: str | None = None,
    default: str | None = None,
    optional: bool = False,
    term: "FieldTerm | None" = None,
    coerce: "Callable[[Any], Any] | None" = None,
    labels: dict[str, str] | None = None,
) -> ConfigParam:
    """Free text entry — the escape hatch for a field with no standard concept.

    Prefer a standard field factory (``municipality()``, ``street_address()``, …)
    so the label is localised for free. When a genuinely novel field still maps to
    a known concept, pass ``term=`` to get the multilingual label/help; otherwise
    a plain ``label`` is English-only, and ``labels=`` adds it in the languages of
    the provider's country (``{"hu": "..."}``).

    Required by default. Two ways to relax that:

    - ``default=...`` makes the field optional and pre-fills it (e.g. an
      embedded public API key).
    - ``optional=True`` makes the field optional with no default, for a
      refinement the source can do without (e.g. an extra street or route
      filter alongside a required city).

    ``coerce=`` normalises the value on the way in, for a provider-specific form
    a standard concept cannot describe (zero-padding a reference to a fixed
    width, upper-casing a code). It is applied to a non-None value only. If the
    normalisation is a property of the *concept* rather than of this provider,
    put it on the ``FieldTerm`` instead so every source binding that term gets
    it.
    """
    if term is not None:
        param = _compose(
            "text",
            (term, field_name),
            optional=optional or default is not None,
            defaults={field_name: default} if default is not None else None,
        )
        if coerce is None:
            return param
        return replace(param, coercions={**param.coercions, field_name: coerce})
    display = _title(field_name, label)
    return ConfigParam(
        fields={field_name: display},
        widget="text",
        labels=_labels(field_name, display, labels),
        defaults={field_name: default} if default is not None else {},
        coercions={field_name: coerce} if coerce is not None else {},
        required=default is None and not optional,
    )


def api_key(
    field_name: str = "api_key",
    label: str | None = None,
    default: str | None = None,
) -> ConfigParam:
    """A free-text field for a provider API key (public, keyed endpoints).

    A thin, semantic wrapper over the standard API_KEY term. Pass ``default``
    for a provider that ships an embedded/public key, so the user need not
    supply one (but can override it if the provider rotates the key).
    """
    if label is not None:
        return text_field(field_name, label, default=default)
    return _compose(
        "text",
        (API_KEY, field_name),
        optional=default is not None,
        defaults={field_name: default} if default is not None else None,
    )


def integer(
    field_name: str,
    label: str | None = None,
    *,
    optional: bool = True,
    default: int | None = None,
) -> ConfigParam:
    """A free-form integer field (e.g. a day-count offset).

    An opaque/advanced field with no standard concept behind it, so the label
    is English-only (pass ``label=`` for a friendlier name than the
    Title-Cased field name). Optional by default, since a numeric refinement
    a source can do without usually has a sensible zero/None behaviour;
    pass ``optional=False`` for a genuinely mandatory count.
    """
    display = _title(field_name, label)
    return ConfigParam(
        fields={field_name: display},
        widget="integer",
        labels={"en": {field_name: display}},
        defaults={field_name: default} if default is not None else {},
        required=default is None and not optional,
    )


def boolean(
    field_name: str,
    label: str | None = None,
    *,
    default: bool | None = None,
    labels: dict[str, str] | None = None,
) -> ConfigParam:
    """A true/false toggle (e.g. verify_ssl).

    An opaque/advanced field with no standard concept behind it, so the label
    is English-only unless ``labels=`` gives it in further languages
    (``{"hu": "..."}``). Always optional in the form: HA's BooleanSelector always
    submits a concrete True/False, so there is no "missing value" case to
    require against; pass ``default=`` for the value used when the field is
    left at its initial state.
    """
    display = _title(field_name, label)
    return ConfigParam(
        fields={field_name: display},
        widget="boolean",
        labels=_labels(field_name, display, labels),
        defaults={field_name: default} if default is not None else {},
        required=False,
    )


def raw_object(
    field_name: str,
    label: str | None = None,
    *,
    optional: bool = True,
) -> ConfigParam:
    """An arbitrary object/mapping (e.g. extra POST params or HTTP headers).

    Rendered as Home Assistant's free-form object/YAML editor (ObjectSelector);
    the value reaches ``Source.__init__`` as a plain ``dict``. An opaque/
    advanced field with no standard concept behind it, so the label is
    English-only.
    """
    display = _title(field_name, label)
    return ConfigParam(
        fields={field_name: display},
        widget="object",
        labels={"en": {field_name: display}},
        required=not optional,
    )


def alternatives(*groups: list[ConfigParam]) -> ConfigParam:
    """Mutually-exclusive input groups: the user provides exactly one group.

    Each group is a list of ConfigParams. For example, a UPRN OR a postcode plus
    house name/number::

        PARAMS = [alternatives([uprn()], [postcode(), text_field("house")])]

    All fields are declared (so __init__ accepts them) and individually
    optional; :func:`validate` then requires exactly one group to be fully
    provided. The config flow renders the fields as optional.
    """
    fields: dict[str, str] = {}
    labels: dict[str, dict[str, str]] = {}
    descriptions: dict[str, dict[str, str]] = {}
    defaults: dict[str, str] = {}
    group_field_names: list[tuple[str, ...]] = []
    members: list[ConfigParam] = []
    for group in groups:
        names: list[str] = []
        for param in group:
            members.append(param)
            fields.update(param.fields)
            names.extend(param.fields)
            for lang, mapping in param.labels.items():
                labels.setdefault(lang, {}).update(mapping)
            for lang, mapping in param.descriptions.items():
                descriptions.setdefault(lang, {}).update(mapping)
            defaults.update(param.defaults)
        group_field_names.append(tuple(names))
    return ConfigParam(
        fields=fields,
        labels=labels,
        descriptions=descriptions,
        widget="alternatives",
        required=False,
        defaults=defaults,
        groups=tuple(group_field_names),
        members=tuple(members),
    )
