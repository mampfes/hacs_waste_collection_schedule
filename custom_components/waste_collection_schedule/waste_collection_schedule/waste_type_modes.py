"""Shared defaults for providers exposing individual waste-type modes."""

from copy import deepcopy

DISABLED = "disabled"
STANDARD = "standard"
INDIVIDUAL = "individual"
MODES = (DISABLED, STANDARD, INDIVIDUAL)


def waste_type_mode(rule):
    if not rule.get("show", True):
        return DISABLED
    if rule.get("use_dedicated_calendar", True) is False or any(
        value is not None and value != ""
        for key, value in rule.items()
        if key not in ("show", "use_dedicated_calendar")
    ):
        return INDIVIDUAL
    return STANDARD


def apply_waste_type_modes(selectable, current, submitted):
    """Return a draft and ordered edit targets, without changing saved rules.

    Disabled types keep their complete customization. Standard is an explicit
    reset to an independently named calendar; individual keeps saved values.
    Other (e.g. legacy raw-label or glob) rules remain untouched.
    """
    modes = {
        key: submitted.get(key, waste_type_mode(current.get(key, {})))
        for key in selectable
    }
    if any(mode not in MODES for mode in modes.values()) or all(
        mode == DISABLED for mode in modes.values()
    ):
        raise ValueError("invalid_waste_selection")
    draft = deepcopy(dict(current))
    edits = []
    for key, mode in modes.items():
        if mode == STANDARD:
            draft[key] = {"show": True, "use_dedicated_calendar": True}
        else:
            rule = draft.setdefault(key, {})
            rule["show"] = mode != DISABLED
            if mode == INDIVIDUAL:
                rule.setdefault("use_dedicated_calendar", True)
                edits.append(key)
    return draft, edits
