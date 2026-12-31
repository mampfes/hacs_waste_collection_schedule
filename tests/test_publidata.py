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
