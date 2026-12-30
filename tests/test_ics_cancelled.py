"""Collections that a feed marks as cancelled are not collections."""

import datetime
import os
import sys

import pytest

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule.service.ICS import ICS  # isort:skip

START = datetime.date.today() + datetime.timedelta(days=7)
WEEK = datetime.timedelta(weeks=1)


def _event(day: datetime.date, *extra: str) -> str:
    lines = [
        "BEGIN:VEVENT",
        "UID:wcs-test",
        "SUMMARY:General waste",
        f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
        *extra,
        "END:VEVENT",
    ]
    return "\n".join(lines) + "\n"


def _dates(method: str, *events: str) -> list[datetime.date]:
    feed = f"BEGIN:VCALENDAR\nVERSION:2.0\n{''.join(events)}END:VCALENDAR\n"
    return sorted(entry[0] for entry in getattr(ICS(), method)(feed))


@pytest.mark.parametrize("method", ["convert", "convert_events"])
def test_cancelled_occurrence_of_a_weekly_event_is_dropped(method) -> None:
    cancelled = START + WEEK
    dates = _dates(
        method,
        _event(START, "RRULE:FREQ=WEEKLY;COUNT=4"),
        _event(
            cancelled,
            f"RECURRENCE-ID;VALUE=DATE:{cancelled:%Y%m%d}",
            "STATUS:CANCELLED",
        ),
    )
    assert dates == [START, START + 2 * WEEK, START + 3 * WEEK]


@pytest.mark.parametrize("method", ["convert", "convert_events"])
@pytest.mark.parametrize(
    ("status", "expected"),
    [("CANCELLED", []), ("CONFIRMED", [START]), ("TENTATIVE", [START])],
)
def test_single_event_by_status(method, status, expected) -> None:
    assert _dates(method, _event(START, f"STATUS:{status}")) == expected
