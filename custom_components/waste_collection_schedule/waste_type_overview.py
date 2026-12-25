"""Plan options-flow edits without changing existing customize key identities."""

from copy import deepcopy
from fnmatch import fnmatchcase

DISABLED = "disabled"
STANDARD = "standard"
INDIVIDUAL = "individual"
KEEP = "keep"
MODES = (DISABLED, STANDARD, INDIVIDUAL)


def mode(key, rules):
    if key not in rules:
        return STANDARD
    return INDIVIDUAL if rules[key].get("show", True) else DISABLED


def matching_rule_key(group, rules):
    """Use the SourceShell precedence: exact candidates before glob rules."""
    exact = next((candidate for candidate in group if candidate in rules), None)
    if exact is not None:
        return exact
    return next(
        (
            pattern
            for pattern in rules
            if any(char in pattern for char in "*?[")
            and any(fnmatchcase(candidate, pattern) for candidate in group)
        ),
        None,
    )


def form_rows(rows):
    """Use readable unique field names without altering stored rule keys."""
    fields = {}
    for key, (label, target, default) in rows.items():
        field = label
        if field == "types" or field in fields:
            field = f"{label} ({key})"
        while field in fields:
            field += " "
        fields[field] = (label, target, default)
    return fields


def overview_rows(labels, candidates, rules):
    """Map each type to its existing exact key, if that mapping is unambiguous.

    A type may have several distinct provider variants or inherit a glob.
    In those cases do not pretend its effective settings are a single rule.
    Keep the canonical row read-only and expose the existing rules separately.
    Never create technical-label rows unless a rule already exists.
    """
    rows = {}
    used = set()
    matches_by_type = {}
    for key, label in labels.items():
        groups = candidates.get(key) or {(key, label)}
        matches = set()
        for group in groups:
            matches.add(matching_rule_key(group, rules))
        matches_by_type[key] = matches

    for key, label in labels.items():
        matches = matches_by_type[key]
        if matches == {None}:
            rows[key] = (label, key, mode(key, rules))
        elif len(matches) == 1:
            match = next(iter(matches))
            if (
                any(char in match for char in "*?[")
                or sum(match in others for others in matches_by_type.values()) > 1
            ):
                rows[key] = (label, None, KEEP)
            else:
                rows[key] = (label, match, mode(match, rules))
                used.add(match)
        else:
            rows[key] = (label, None, KEEP)
    for key in rules:
        if key not in used and not any(row[1] == key for row in rows.values()):
            # A canonical row with mixed rules must not overwrite an existing
            # exact rule; use a separate field identity for the latter.
            field = key
            while field in rows:
                field += ":rule"
            rows[field] = (key, key, mode(key, rules))
    return rows


def apply_modes(rows, rules, submitted):
    """Return a draft, explicitly modified keys and ordered customize forms."""
    draft = deepcopy(dict(rules))
    changed = []
    edits = []
    for field, (_, key, default) in rows.items():
        selected = submitted.get(field, default)
        if key is None:
            if selected != KEEP:
                raise ValueError("Invalid inherited rule mode")
            continue
        if selected not in MODES:
            raise ValueError("Invalid waste type mode")
        if selected == default:
            continue
        if selected == STANDARD:
            draft.pop(key, None)
        elif selected == DISABLED:
            draft.setdefault(key, {})["show"] = False
        else:
            rule = draft.setdefault(key, {})
            if not rule.get("show", True):
                rule["show"] = True
            edits.append(key)
        if draft.get(key) != rules.get(key) or (key in draft) != (key in rules):
            changed.append(key)
    return draft, changed, edits
