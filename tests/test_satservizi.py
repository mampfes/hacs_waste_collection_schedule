"""Offline tests for the SAT Servizi preprocessor.

The dated-rule expansion and expiry warning are logic the recorded
fixtures cannot exercise (they freeze one December), so they are covered
here with rules built relative to today. No network.
"""

from __future__ import annotations

import datetime
import logging

from custom_components.waste_collection_schedule.waste_collection_schedule.service.SatServizi import (
    ConnectionsPreprocessor,
)

TODAY = datetime.date.today()


def _rule(garbage, day_to, day_from=None, **extra):
    rule = {
        "type_id": "UD",
        "garbage": garbage,
        "day_type": "DOW",
        "days": ["1"],
        "day_from": (day_from or TODAY - datetime.timedelta(days=30)).isoformat(),
        "day_to": day_to.isoformat(),
    }
    rule.update(extra)
    return rule


def _warnings(caplog):
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno >= logging.WARNING and "expire" in r.getMessage()
    ]


def test_expiry_warning_when_whole_calendar_ends_soon(caplog):
    end = TODAY + datetime.timedelta(days=10)
    rules = [_rule("Umido", end), _rule("Vetro", end)]
    with caplog.at_level(logging.WARNING):
        rows = ConnectionsPreprocessor()(rules)
    assert rows
    (warning,) = _warnings(caplog)
    assert "Umido" in warning and "Vetro" in warning
    assert end.isoformat() in warning


def test_expiry_warning_partial_type_disappears(caplog):
    rules = [
        _rule("Umido", TODAY + datetime.timedelta(days=300)),
        _rule("Vetro", TODAY + datetime.timedelta(days=5)),
    ]
    with caplog.at_level(logging.WARNING):
        ConnectionsPreprocessor()(rules)
    (warning,) = _warnings(caplog)
    assert "Vetro" in warning and "Umido" not in warning


def test_no_expiry_warning_with_successor_or_seasonal_subrule(caplog):
    rules = [
        # Seasonal extra rule ends soon, the type itself continues.
        _rule("Umido", TODAY + datetime.timedelta(days=5)),
        _rule("Umido", TODAY + datetime.timedelta(days=300)),
        _rule("Vetro", TODAY + datetime.timedelta(days=300)),
    ]
    with caplog.at_level(logging.WARNING):
        ConnectionsPreprocessor()(rules)
    assert _warnings(caplog) == []


def test_no_expiry_warning_when_rules_run_far_ahead(caplog):
    rules = [_rule("Umido", TODAY + datetime.timedelta(days=200))]
    with caplog.at_level(logging.WARNING):
        ConnectionsPreprocessor()(rules)
    assert _warnings(caplog) == []


def test_expiry_warning_when_calendar_already_empty(caplog):
    # All rules ended a few days ago: rows are empty (RAISE_ON_EMPTY
    # turns that into the repair issue) and the warning names the types.
    end = TODAY - datetime.timedelta(days=3)
    rules = [_rule("Umido", end)]
    with caplog.at_level(logging.WARNING):
        rows = ConnectionsPreprocessor()(rules)
    assert rows == []
    (warning,) = _warnings(caplog)
    assert "Umido" in warning


def test_description_carries_putout_window_and_notes():
    rule = _rule(
        "Umido",
        TODAY + datetime.timedelta(days=200),
        time_from="20:00:00",
        time_to="24:00:00",
        notes="  Sacchetto   compostabile ",
    )
    rows = ConnectionsPreprocessor()([rule])
    assert rows
    assert all(
        r.description == "Esporre dalle 20:00 alle 24:00. Sacchetto compostabile"
        for r in rows
    )
    assert all(r.title == "Umido" for r in rows)


def test_description_omits_all_day_window():
    rule = _rule(
        "Umido",
        TODAY + datetime.timedelta(days=200),
        time_from="00:00:00",
        time_to="24:00:00",
        notes="",
    )
    rows = ConnectionsPreprocessor()([rule])
    assert rows and all(r.description is None for r in rows)
