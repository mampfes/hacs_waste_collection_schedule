"""Offline tests for the Publidata opening_hours parsing."""

from datetime import UTC, date, datetime

import pytest
from waste_collection_schedule.service.Publidata import collection_dates

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _schedule(opening_hours, schedule_type="regular"):
    return {
        "schedule_type": schedule_type,
        "start_at": "2026-01-01T00:00:00.000+00:00",
        "end_at": "2026-01-01T00:00:00.000+00:00",
        "opening_hours": opening_hours,
    }


@pytest.mark.parametrize(
    "opening_hours, expected",
    [
        (
            "2026 Jan 19,Feb 16,Mar 16 06:00-22:00",
            [date(2026, 1, 19), date(2026, 2, 16), date(2026, 3, 16)],
        ),
        (
            "2026 Jan 17,2027 Jan 16 06:00-23:59",
            [date(2026, 1, 17), date(2027, 1, 16)],
        ),
    ],
)
def test_listed_dates(opening_hours, expected):
    assert list(collection_dates([_schedule(opening_hours)], NOW)) == expected


def test_listed_closing_exception():
    schedules = [
        _schedule("2026 Jan 03,2025 May 03 06:00-22:00"),
        _schedule("2026 Jan 03,2026 Jan 10 off", "closing_exception"),
    ]
    assert list(collection_dates(schedules, NOW)) == [date(2025, 5, 3)]


@pytest.mark.parametrize(
    "opening_hours, days",
    [
        ("2025 Apr 01-30 Tu[2] 00:00-23:59", [8]),
        ("2025 Apr 01,03-05,08", [1, 3, 4, 5, 8]),
    ],
)
def test_month_days(opening_hours, days):
    schedule = {"schedule_type": "regular", "opening_hours": opening_hours}
    assert list(collection_dates([schedule])) == [date(2025, 4, d) for d in days]


def test_closure_ranges():
    schedules = [
        {"schedule_type": "regular", "opening_hours": "2026 Jul,Aug Tu"},
        {"schedule_type": "closing_exception", "opening_hours": "2026 Jul 20-30 off"},
        {
            "schedule_type": "closing_exception",
            "opening_hours": "2026 Aug 17-2026 Aug 18,2026 Aug 24-2026 Aug 28 off",
        },
    ]
    assert list(collection_dates(schedules)) == [
        date(2026, 7, 7),
        date(2026, 7, 14),
        date(2026, 8, 4),
        date(2026, 8, 11),
    ]


def test_descending_day_range_is_skipped():
    schedule = {"schedule_type": "regular", "opening_hours": "2026 Apr 28-03"}
    assert list(collection_dates([schedule])) == []
