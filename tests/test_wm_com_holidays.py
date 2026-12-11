"""Offline tests for the WasteManagementCalendar holiday adjustment logic.

WM returns the holiday date and the delay length as structured fields while
the prose notice frequently omits the date entirely, so the shift has to be
derived from ``holidayDate`` and ``resiHolidayDelayType`` rather than parsed
out of the message. The payload below is a verbatim capture from the live
guest API, which lets these run without touching the network.
"""

import calendar  # noqa: F401 - load stdlib before adding the integration path
import os
import sys
from datetime import date, datetime

import pytest

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    ),
)

from waste_collection_schedule.service.WasteManagementCalendar import (
    _DELAY_RE,
    _WEEK_SCOPE_RE,
    _delay_offset,
    _holiday_shifts,
    _parse_holiday_message,
)

# Verbatim holidayData entry from rest-api.wm.com/holidays, captured
# 2026-11-25 for a WM of Alameda County residential address. Note that
# holidayHours carries the delay but no date at all: the date exists only in
# the structured holidayDate field.
THANKSGIVING_2026 = {
    "additionalHolidayDesc": "Thanksgiving Day 2026",
    "holidayName": "Thanksgiving Day 2026",
    "holidayHours": (
        "Service(s) scheduled during the holiday week will be delayed by one "
        "day. Please ensure your cart(s) are accessible."
    ),
    "resiHolidayHours": (
        "Service(s) scheduled during the holiday week will be delayed by one "
        "day. Please ensure your cart(s) are accessible."
    ),
    "resiHolidayDelayType": "1 Day Delay",
    "holidayDate": "2026-11-26",
    "holidayId": "3",
}

# Same shape, but the notice scopes the delay to the holiday itself rather
# than the week. Used to confirm the conservative default.
SINGLE_DAY_HOLIDAY = {
    "holidayName": "Independence Day 2027",
    "holidayHours": "Service scheduled on the holiday will be delayed by one day.",
    "resiHolidayDelayType": "1 Day Delay",
    "holidayDate": "2027-07-05",
}


def test_delay_offset_prefers_structured_field():
    assert _delay_offset(THANKSGIVING_2026) == 1


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Service(s) will be delayed by one day.", 1),
        ("Your service will be on a 2 day delay.", 2),
        ("Collections will be delayed one day.", 1),
        ("Expect service delays of up to 3 days.", 3),
        ("Offices are closed. Carts should be accessible.", None),
    ],
)
def test_delay_offset_falls_back_to_prose(text, expected):
    """The past participle "delayed" must match, not just "delay"."""
    assert _delay_offset({"holidayHours": text}) == expected


def test_delay_regex_matches_past_participle():
    """Regression: "delayed by one day" previously did not match at all."""
    assert _DELAY_RE.search("will be delayed by one day")


def test_week_scope_detected_from_notice():
    assert _WEEK_SCOPE_RE.search(THANKSGIVING_2026["holidayHours"])
    assert not _WEEK_SCOPE_RE.search(SINGLE_DAY_HOLIDAY["holidayHours"])


def test_thanksgiving_shifts_the_rest_of_the_week():
    """A Thursday holiday moves Thursday to Friday and Friday to Saturday."""
    shifts = _holiday_shifts(datetime(2026, 11, 26), 1, whole_week=True)
    assert shifts == {
        datetime(2026, 11, 26): datetime(2026, 11, 27),
        datetime(2026, 11, 27): datetime(2026, 11, 28),
    }
    # Collections earlier in the same week are untouched.
    assert datetime(2026, 11, 24) not in shifts


def test_single_day_scope_moves_only_the_holiday():
    shifts = _holiday_shifts(datetime(2027, 7, 5), 1, whole_week=False)
    assert shifts == {datetime(2027, 7, 5): datetime(2027, 7, 6)}


def test_monday_holiday_cascades_through_friday():
    shifts = _holiday_shifts(datetime(2026, 9, 7), 1, whole_week=True)
    assert len(shifts) == 5
    assert shifts[datetime(2026, 9, 7)] == datetime(2026, 9, 8)
    assert shifts[datetime(2026, 9, 11)] == datetime(2026, 9, 12)


@pytest.mark.parametrize(
    "holiday,observed",
    [
        (datetime(2026, 7, 4), datetime(2026, 7, 3)),  # Saturday -> Friday before
        (datetime(2027, 7, 4), datetime(2027, 7, 5)),  # Sunday -> Monday after
    ],
)
def test_weekend_holiday_is_observed_on_adjacent_weekday(holiday, observed):
    shifts = _holiday_shifts(holiday, 1, whole_week=False)
    assert observed in shifts
    assert holiday not in shifts


def test_prose_parser_still_handles_dated_messages():
    """The text path is a fallback and must keep working unchanged."""
    assert _parse_holiday_message(
        "Due to the Thanksgiving holiday, your service on 11/26 will be on a "
        "1 day delay.",
        today=date(2026, 11, 25),
    ) == {datetime(2026, 11, 26): datetime(2026, 11, 27)}


def test_prose_parser_handles_weekday_collections_phrasing():
    assert _parse_holiday_message(
        "Thanksgiving is on Thursday, November 26th. Weekday collections will "
        "experience a delay of one day.",
        today=date(2026, 11, 25),
    ) == {
        datetime(2026, 11, 26): datetime(2026, 11, 27),
        datetime(2026, 11, 27): datetime(2026, 11, 28),
    }


def test_notice_without_a_date_yields_nothing_from_prose_alone():
    """Regression: this is the payload shape that silently produced no shift."""
    assert _parse_holiday_message(THANKSGIVING_2026["holidayHours"]) == {}
