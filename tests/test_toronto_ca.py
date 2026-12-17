"""
Offline tests for the Toronto (ON) source's date handling.

Toronto's collection_calendar.csv gives the actual pickup date in WeekStarting.
In holiday weeks that date is shifted (Friday 2026-12-25 -> Saturday
2026-12-26) while the waste-type cells keep the route's usual weekday letter.
The rows below are copied from the live CSV for the Friday2 and Thursday1
routes. Network calls are mocked.

Not auto-discovered by pytest (see pytest.ini python_files). Run it explicitly:

    pytest tests/test_toronto_ca.py
"""

import os
import sys
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

sys.path.append(
    os.path.abspath(
        os.path.join(
            os.path.dirname(__file__),
            "..",
            "custom_components",
            "waste_collection_schedule",
        )
    )
)

from waste_collection_schedule.source import toronto_ca

CSV = """_id,Calendar,WeekStarting,GreenBin,Garbage,Recycling,YardWaste, ChristmasTree
209,Thursday1,2026-01-02,R,R,0,0,0
210,Thursday1,2026-01-08,R,0,R,0,0
367,Friday2,2026-01-03,F,0,0,0,0
368,Friday2,2026-01-09,F,F,0,0,F
418,Friday2,2026-12-26,F,F,0,0,0
"""


def _response(json_data=None, text=None):
    response = MagicMock()
    response.json.return_value = json_data
    response.text = text
    return response


def _fetch(area_name):
    def get(url, **kwargs):
        if url == toronto_ca.PROPERTY_LOOKUP_URL:
            return _response({"result": {"rows": [{"KEYSTRING": "key"}]}})
        if url == toronto_ca.SCHEDULE_LOOKUP_URL:
            cursor = {"array": [{"AREA_NAME": area_name}]}
            return _response({"result": {"rows": [{"AREACURSOR1": cursor}]}})
        if url == toronto_ca.CSV_URL:
            return _response(text=CSV)
        raise AssertionError(f"unexpected URL {url}")

    session = MagicMock()
    session.get.side_effect = get
    with patch.object(toronto_ca.requests, "Session", return_value=session):
        entries = toronto_ca.Source("any address").fetch()
    return sorted((e.date, e.type) for e in entries)


@pytest.mark.parametrize(
    "area_name, expected",
    [
        (
            "Friday2",
            [
                # New Year's Day: Friday Jan 2 pickup moved to Saturday Jan 3
                (date(2026, 1, 3), "GreenBin"),
                (date(2026, 1, 9), "ChristmasTree"),
                (date(2026, 1, 9), "Garbage"),
                (date(2026, 1, 9), "GreenBin"),
                # Christmas Day: Friday Dec 25 pickup moved to Saturday Dec 26
                (date(2026, 12, 26), "Garbage"),
                (date(2026, 12, 26), "GreenBin"),
            ],
        ),
        (
            "Thursday1",
            [
                # New Year's Day: Thursday Jan 1 pickup moved to Friday Jan 2
                (date(2026, 1, 2), "Garbage"),
                (date(2026, 1, 2), "GreenBin"),
                (date(2026, 1, 8), "GreenBin"),
                (date(2026, 1, 8), "Recycling"),
            ],
        ),
    ],
)
def test_holiday_shifted_weeks_keep_week_starting_date(area_name, expected):
    assert _fetch(area_name) == expected
