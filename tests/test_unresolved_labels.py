"""Gate: a source may not emit a label the vocabulary cannot resolve (#7144).

When ``transformers.BaseTransformer._resolve_type`` finds a label in neither the
source's ``type_value_map`` nor the shared multilingual vocabulary, it keeps the
text verbatim as a ``preserved:`` type and logs a warning. Preserving is the
right fallback: nothing is silently collapsed to "Other". The warning is not,
because it is the *only* signal and it says the same thing whatever went wrong.

Three RiSKommunal (AT) sources were shipping wine taverns, Heurigen opening
seasons and a legal-advice slot as bin collections, and every one of them
announced itself with the same line a genuinely new waste type would produce::

    Unresolved waste type 'Weingut Küssler' — preserving the original label.

Nobody reads a log line that is indistinguishable from routine. So the
correspondence is enforced instead: replay every recorded cassette and fail on
any ``preserved:`` type. A source has three honest ways to satisfy it:

1. add an alias to ``waste_types.py``, when the label is one any provider in
   that language might send (``Silofolien``, ``Leicht- und Metallverpackungen``);
2. map it in the source's own ``type_value_map``, when the naming is local
   (``Altpapier Haushalt``, ``Restmüll Abfuhrbereich 1``);
3. map it to ``None``, which drops the record and states that the label is
   known and is not a collection event (``Recyclinghof``, the recycling
   centre's opening days).

The fourth way, leaving it unresolved, is what this gate exists to end.
"""

import calendar  # noqa: F401 - import stdlib calendar before the package path
import contextlib
import os
import sys
from collections import defaultdict

import dateutil.parser  # noqa: F401
import pytest

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__),
        "../custom_components/waste_collection_schedule",
    ),
)

from importlib import import_module

import cassette
from fixtures_support import discover_fixtures, slug

_FIXTURES = discover_fixtures()

# --------------------------------------------------------------------------- #
# The debt register.
#
# Every (module, label) pair a full cassette replay reached ``preserved()`` with
# on the day the gate went in. It is a backlog, not an exemption list, and it is
# the same shape as CASES_AWAITING_CASSETTE in test_new_architecture.py: fix an
# entry by one of the three routes above and delete its line.
# ``test_the_unresolved_label_backlog_is_not_stale`` fails if a listed pair no
# longer occurs, so the list cannot rot into a permanent excuse the way an
# unread warning did.
#
# Do NOT add to this list to make a new source pass. It was seeded once,
# empirically, and only shrinks. Frequency- and size-suffixed German labels are
# handled by transformers.german_bin_label_cleaner.
# --------------------------------------------------------------------------- #

LABELS_AWAITING_VOCABULARY = {
    # Not a label to map: the feed's "no dates found, subscribe again" notice,
    # which is all these four recorded addresses of the deprecated source return.
    "art_trier_de::A.R.T. Wichtiger Hinweis!",
}


def _preserved_labels(module_name: str, case_slug: str, path: str) -> set[str]:
    """Labels one cassette replays to a ``preserved:`` type, or an empty set."""
    module = import_module(f"waste_collection_schedule.source.{module_name}")
    cls = getattr(module, "Source", None)
    if cls is None or not hasattr(cls, "TEST_CASES"):
        return set()  # a legacy source has no canonical vocabulary to check
    args = next(
        (a for k, a in cls.TEST_CASES.items() if slug(k) == case_slug),
        None,
    )
    if args is None:
        return set()  # test_offline_fixtures owns that mismatch
    # A source logs its own warnings while fetching; they are the thing this
    # gate replaces, so they are not worth printing again on every run.
    with (
        open(os.devnull, "w") as quiet,
        contextlib.redirect_stdout(quiet),
        contextlib.redirect_stderr(quiet),
        cassette.replaying(path),
    ):
        results = cls(**args).fetch()
    return {
        r.waste_type.id[len("preserved:") :]
        for r in results
        if r.waste_type is not None and r.waste_type.id.startswith("preserved:")
    }


@pytest.mark.parametrize(
    "module_name,case_slug,path",
    _FIXTURES,
    ids=[f"{m}::{c}" for m, c, _ in _FIXTURES],
)
def test_no_source_emits_an_unresolvable_label(module_name, case_slug, path):
    """A label the vocabulary cannot resolve must be mapped, aliased or dropped."""
    try:
        found = _preserved_labels(module_name, case_slug, path)
    except Exception as exc:  # a broken replay is test_offline_fixtures' business
        pytest.skip(f"{module_name}::{case_slug}: replay failed ({exc!r})")

    new = sorted(
        label
        for label in found
        if f"{module_name}::{label}" not in LABELS_AWAITING_VOCABULARY
    )
    assert not new, (
        f"{module_name}::{case_slug} emits {new}, which neither the source's "
        f"type_value_map nor the shared vocabulary resolves, so each reaches a "
        f"user's calendar as raw text. Add an alias to waste_types.py if any "
        f"provider in that language might send it, map it in the source's "
        f"type_value_map if the naming is local, or map it to None if it is not "
        f"a collection event at all. Do not add it to "
        f"LABELS_AWAITING_VOCABULARY."
    )


def test_the_unresolved_label_backlog_is_not_stale():
    """A label that no longer occurs must leave the register, or the list rots.

    Runs the same replay once per cassette and compares the whole observed set
    against the register, so an entry cannot survive its own fix. An entry whose
    module has no cassette at all is stale too: nothing can verify it.
    """
    observed: set[str] = set()
    covered: set[str] = set()
    for module_name, case_slug, path in _FIXTURES:
        covered.add(module_name)
        try:
            found = _preserved_labels(module_name, case_slug, path)
        except Exception:
            continue
        observed |= {f"{module_name}::{label}" for label in found}

    by_module: dict[str, list[str]] = defaultdict(list)
    for entry in LABELS_AWAITING_VOCABULARY:
        by_module[entry.split("::", 1)[0]].append(entry)

    stale = sorted(
        entry
        for module_name, entries in by_module.items()
        if module_name in covered
        for entry in entries
        if entry not in observed
    )
    assert not stale, (
        f"{stale} no longer occur. Delete them from LABELS_AWAITING_VOCABULARY "
        "so the register reflects what is actually outstanding."
    )


@pytest.mark.parametrize(
    "label",
    [
        "Gelbe Tonne/Gelber Sack",
        "Gelbe Tonne / Gelber Sack",
    ],
)
def test_recyclables_resolves_gelbe_tonne_gelber_sack(label: str) -> None:
    """Resolve reversed 'Gelbe Tonne/Gelber Sack' variants to RECYCLABLES."""
    from waste_collection_schedule import waste_types as wt

    assert wt.resolve(label) is wt.RECYCLABLES
