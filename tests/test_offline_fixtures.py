"""Offline replay of recorded source cassettes (no network, deterministic).

For every cassette under ``tests/fixtures/`` this replays the recorded HTTP
through the source's full ``fetch()`` pipeline (clock frozen to the recording
date) and checks it yields valid Collections. This is the offline counterpart
to the ``live`` TestNewStyleSourceTestCases: it exercises retrieve/parse/
transform in CI without touching a provider. Refresh with
``python tests/record_fixtures.py --all``.
"""

import calendar  # noqa: F401 - import stdlib calendar before the package path
import datetime
import hashlib
import json
import os
import sys
from contextlib import nullcontext
from unittest.mock import patch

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
from fixtures_support import (
    discover_choice_fixtures,
    discover_error_fixtures,
    discover_fixtures,
    slug,
)
from offline_replay import assert_fallback_budget
from test_declared_waste_types import assert_returned_waste_types_declared
from waste_collection_schedule import exceptions as exceptions_module
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.collection import Collection
from waste_collection_schedule.service import PdfPages

_FIXTURES = discover_fixtures()
_CHOICE_FIXTURES = discover_choice_fixtures()
_ERROR_FIXTURES = discover_error_fixtures()


def _by_source(fixtures):
    """Keep a source's cases on one worker under ``--dist loadgroup``.

    They often read the same PDF, which ``shared_pdf_layouts`` lays out once
    per worker.
    """
    return [
        pytest.param(
            *fixture,
            id="::".join(fixture[:-1]),
            marks=pytest.mark.xdist_group(fixture[0]),
        )
        for fixture in fixtures
    ]


# --------------------------------------------------------------------------
# The #7102 debt: how much of what a source sends is actually pinned.
#
# A recorded interaction now stores the request body, and replay refuses a
# request that does not match it. Cassettes recorded before that have no body
# field and are matched on method and URL alone, which pins nothing about the
# payload: a refactor can change what is sent and still replay green, and where
# several requests share a URL the fallback pairs them by position, so a changed
# body can be handed the response recorded for a different request.
#
# They are left that way deliberately. The fix is additive because seven
# pipeline sources cannot be recorded from this location at all (#7051, #7052,
# #7055, #7056, #7095), and a fix that forced a re-record would strand them.
#
# Two gates hold the remainder, because one number cannot do both jobs.
# --------------------------------------------------------------------------

# 1. The ratchet. Every recorded interaction with no stored body is a request
#    that cannot be pinned, whatever happens at replay time. It is a static
#    property of the committed fixtures, so it is exactly reproducible, and
#    re-recording a source is the only thing that moves it. Lower it every time
#    you re-record: that is how the debt gets paid off.
UNPINNED_INTERACTIONS = 980

# 2. The ceiling. How many requests a full replay may serve off the loose
#    method+url fallback rather than the exact key. This catches what the
#    static count cannot: a cassette that does carry bodies but still falls
#    back, which is what a request-building regression looks like.
#
#    Unlike the ratchet this figure is not exactly reproducible. Measured
#    over the full tree it currently lands around 151, because two
#    sources do not issue identical requests twice: app_abfallplus_de puts a
#    fresh uuid4 in its POST body (AppAbfallplusDe._client), and lobbe_app
#    varies by one on three cassettes. Nine cassettes are involved, so the
#    ceiling carries a margin of that order and no more. Never raise it for any
#    other reason: a refactor that unpins a source adds far more than nine.
FALLBACK_BUDGET = 160

# Cassettes this run replayed to completion. The ceiling is only meaningful over
# a full pass, so a filtered run (``-k``) or one with a failing replay skips it
# rather than reporting a number that means nothing.
_COMPLETED: set[str] = set()


def _resolve_case(module_name: str, case_slug: str):
    """Map a cassette back to its (Source class, TEST_CASE args)."""
    module = import_module(f"waste_collection_schedule.source.{module_name}")
    for key, args in module.Source.TEST_CASES.items():
        if slug(key) == case_slug:
            return module.Source, args
    return None, None


def _resolve_error_case(module_name: str, case_slug: str):
    """Map an error cassette back to its (Source class, ERROR_TEST_CASES args)."""
    module = import_module(f"waste_collection_schedule.source.{module_name}")
    for key, args in getattr(module.Source, "ERROR_TEST_CASES", {}).items():
        if slug(key) == case_slug:
            return module.Source, args
    return None, None


@pytest.fixture
def offline_throttle(module_name):
    """Skip provider request delays for every kind of cassette replay."""
    throttle_targets = {
        "app_abfallplus_de": "service.AppAbfallplusDe.time.sleep",
        "ahe_de": "service.AppAbfallplusDe.time.sleep",
        "rir_no": "service.RirCalendar.time.sleep",
        "swale_gov_uk": "service.SwaleCalendar.sleep",
        "bexley_gov_uk": "retrievers.time.sleep",
    }
    target = throttle_targets.get(module_name)
    throttle = (
        patch(f"waste_collection_schedule.{target}")
        if target is not None
        else nullcontext()
    )
    with throttle:
        yield


class _Pages:
    """The pages of one PDF, laid out on demand and kept for the next reader."""

    def __init__(self, pages):
        self._pages = pages
        self._done = []

    def __iter__(self):
        index = 0
        while True:
            if index == len(self._done):
                try:
                    self._done.append(next(self._pages))
                except StopIteration:
                    return
            yield self._done[index]
            index += 1


# The layouts of the module being replayed: (module name, {request: pages}).
_LAYOUTS: "tuple[str, dict[tuple, _Pages]]" = ("", {})


@pytest.fixture(autouse=True)
def shared_pdf_layouts(request):
    """Lay out a PDF once for all the cases of a source that read it.

    Many sources pick each address out of the same document, and laying it out
    is nearly all of the replay time. Every case still runs its own retrieve,
    parse and transform. Only the module at hand is kept, to bound the memory.
    """
    global _LAYOUTS
    callspec = getattr(request.node, "callspec", None)
    module_name = callspec.params.get("module_name", "") if callspec else ""
    if module_name != _LAYOUTS[0]:
        _LAYOUTS = (module_name, {})
    layouts = _LAYOUTS[1]
    extract_pages = PdfPages.extract_pages

    def shared(pdf_file, *, page_numbers=None, laparams=None, group_text=True):
        key = (
            hashlib.sha256(pdf_file.getvalue()).digest(),
            repr(page_numbers),
            repr(sorted(vars(laparams).items())) if laparams else None,
            group_text,
        )
        if key not in layouts:
            layouts[key] = _Pages(
                extract_pages(
                    pdf_file,
                    page_numbers=page_numbers,
                    laparams=laparams,
                    group_text=group_text,
                )
            )
        return iter(layouts[key])

    with patch.object(PdfPages, "extract_pages", shared):
        yield


def _check_petawawa_friday(rows) -> None:
    """The published icons keep the New Year and Good Friday shifts."""
    pairs = {(r.date, r.waste_type.id) for r in rows}
    assert (datetime.date(2026, 1, 3), wt.GENERAL_WASTE.id) in pairs
    assert any(day == datetime.date(2026, 7, 4) for day, _ in pairs)
    assert (datetime.date(2027, 3, 27), wt.GENERAL_WASTE.id) in pairs
    shifted = (datetime.date(2026, 1, 2), datetime.date(2027, 3, 26))
    assert not any(day in shifted for day, _ in pairs)
    trees = [r for r in rows if r.waste_type.id == wt.GARDEN_WASTE.id]
    assert len(trees) == 2
    assert all(r.description == "Natural Christmas trees only" for r in trees)


# Extra assertions on the collections of one replayed case. Only for a case whose
# replay is too slow to run a second time in a test of its own (this PDF takes
# 30-40 seconds to parse in CI).
_CASE_CHECKS = {
    ("ovwrc_com", "petawawa_friday_route"): _check_petawawa_friday,
}


@pytest.mark.parametrize(
    "module_name,case_slug,path",
    _by_source(_FIXTURES),
)
def test_offline_replay(module_name, case_slug, path, offline_throttle):
    cls, args = _resolve_case(module_name, case_slug)
    assert cls is not None, (
        f"cassette {module_name}/{case_slug} has no matching TEST_CASE"
    )

    with cassette.replaying(path):
        results = cls(**args).fetch()

    assert results, f"{module_name}::{case_slug}: replay produced no collections"
    assert_returned_waste_types_declared(module_name, case_slug, cls, results)
    for r in results:
        assert isinstance(r, Collection)
        assert isinstance(r.date, datetime.date)
        assert r.waste_type is not None
    case_check = _CASE_CHECKS.get((module_name, case_slug))
    if case_check is not None:
        case_check(results)
    _COMPLETED.add(os.path.abspath(path))


@pytest.mark.parametrize(
    "module_name,case_slug,path",
    _by_source(_ERROR_FIXTURES),
)
def test_offline_replay_expected_error(module_name, case_slug, path, offline_throttle):
    """Replay an ERROR_TEST_CASES cassette and check the same exception recurs.

    Counterpart to ``test_offline_replay`` for the failure path: a recorded
    input that's expected to raise (an out-of-area address rejected by an
    ArgumentGuard, say) must keep raising the same exception type offline, not
    just the success path.
    """
    cls, args = _resolve_error_case(module_name, case_slug)
    assert cls is not None, (
        f"error cassette {module_name}/{case_slug} has no matching ERROR_TEST_CASES entry"
    )

    with open(path, encoding="utf-8") as fh:
        expected = json.load(fh).get("expected_error")
    assert expected, f"{path} has no recorded expected_error"
    exc_type = getattr(exceptions_module, expected["type"], None)
    assert exc_type is not None, (
        f"{path}: recorded exception type {expected['type']!r} is not in "
        "waste_collection_schedule.exceptions"
    )

    with cassette.replaying(path), pytest.raises(exc_type):
        cls(**args).fetch()
    _COMPLETED.add(os.path.abspath(path))


@pytest.mark.parametrize(
    "module_name,path",
    _by_source(_CHOICE_FIXTURES),
)
def test_offline_choices(module_name, path, offline_throttle):
    """Replay a dependent_select source's get_parent_choices/get_choices.

    Exercises the dependent_select config-flow contract offline: the recorded
    HTTP is served back while we call the source's choice methods, asserting the
    parent list includes the recorded parent and the child list includes the
    recorded child. This is what the config flow consumes to populate the
    cascading dropdowns.
    """
    with open(path, encoding="utf-8") as fh:
        meta = json.load(fh)
    module = import_module(f"waste_collection_schedule.source.{module_name}")
    cls = module.Source

    if meta.get("widget") == "cascading_select":
        _replay_cascading_choices(cls, meta, path)
        return

    with cassette.replaying(path):
        if hasattr(cls, "get_parent_choices"):
            parents = cls.get_parent_choices()
            assert isinstance(parents, list) and parents
            assert meta["parent_value"] in parents
        children = cls.get_choices(meta["parent_value"])

    assert isinstance(children, list) and children
    if meta.get("child_value"):
        assert meta["child_value"] in children
    _COMPLETED.add(os.path.abspath(path))


def _replay_cascading_choices(cls, meta, path):
    """Replay an N-level cascading_select get_choices walk.

    For each populated cascade level, asserts get_choices(field, selections)
    returns the expected stored id when it returns any options. A provider may
    not present every level (an auto-fixed level returns []), so empties are
    tolerated, but at least one level must resolve — proving the live walk works.
    """
    fields = meta["fields"]
    expected = meta["expected"]
    any_resolved = False
    with cassette.replaying(path):
        selections = dict(meta["context"])
        for field in fields:
            if field not in expected:
                continue
            choices = cls.get_choices(field, dict(selections))
            assert isinstance(choices, list)
            if choices:
                values = [
                    str(c[1]) if isinstance(c, (list, tuple)) else str(c)
                    for c in choices
                ]
                assert str(expected[field]) in values, (
                    f"{field}: {expected[field]!r} not in {values}"
                )
                any_resolved = True
            selections[field] = expected[field]
    assert any_resolved, "no cascade level resolved any options"
    _COMPLETED.add(os.path.abspath(path))


def test_every_case_check_has_a_cassette():
    """A renamed or removed case must not silently drop its extra assertions."""
    assert _CASE_CHECKS.keys() <= {(m, c) for m, c, _ in _FIXTURES}


def test_the_unpinned_interaction_count_only_goes_down():
    """Every recorded interaction that stores no request body is #7102 debt.

    Static, so it costs nothing and is exactly reproducible: it reads the
    committed cassettes and counts. Re-recording a source is the only thing
    that moves it, which is what makes it a ratchet.
    """
    paths = [p for _, _, p in _FIXTURES] + [p for _, p in _CHOICE_FIXTURES]
    unpinned: dict[str, int] = {}
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            interactions = json.load(fh).get("interactions", [])
        missing = sum(1 for it in interactions if "body" not in it)
        if missing:
            unpinned[path] = missing
    total = sum(unpinned.values())

    assert total <= UNPINNED_INTERACTIONS, (
        f"{total} recorded interactions store no request body, up from "
        f"{UNPINNED_INTERACTIONS}. A cassette that does not store what was sent "
        f"cannot tell a refactor from a behaviour change (#7102). Re-record "
        f"with `python tests/record_fixtures.py <module>` rather than raising "
        f"this number."
    )
    assert total == UNPINNED_INTERACTIONS, (
        f"Only {total} recorded interactions now store no request body, down "
        f"from {UNPINNED_INTERACTIONS}. Lower UNPINNED_INTERACTIONS to {total}: "
        f"it is a debt register that ratchets down, and slack in it lets the "
        f"debt grow back unnoticed."
    )


def test_the_replay_fallback_budget_is_not_exceeded():
    """No more requests may go unpinned at replay time than already do (#7102).

    Runs after the replays above and reads the per-cassette counters
    ``cassette.replaying`` leaves behind. Nothing here replays anything itself,
    so the gate costs no extra time.
    """
    paths = [os.path.abspath(p) for _, _, p in _FIXTURES]
    paths += [os.path.abspath(p) for _, p in _CHOICE_FIXTURES]
    if not _COMPLETED.issuperset(paths):
        pytest.skip(
            f"{len(_COMPLETED & set(paths))} of {len(paths)} cassettes replayed "
            "to completion in this run; the fallback ceiling only means anything "
            "over a full pass"
        )

    summary = assert_fallback_budget(
        paths, cassette.REPLAY_FALLBACKS, cassette.REPLAY_MATCHES, FALLBACK_BUDGET
    )
    print(f"\ncassette fallback debt: {summary}")
