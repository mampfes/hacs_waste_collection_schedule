import datetime
import os
import sys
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

from waste_collection_schedule.service.GreenwichCalendar import _CalendarClient


class _FrozenDate(datetime.date):
    @classmethod
    def today(cls):
        return cls(2027, 1, 1)


def _mock_response(day: str):
    resp = MagicMock()
    resp.json.return_value = {"Day": day}
    return resp


def test_bank_holiday_delay_from_past_usual_day_is_kept():
    client = _CalendarClient(address="29 - Coupland Place - London - SE18 7SN")
    overrides = {datetime.date(2026, 12, 31): datetime.date(2027, 1, 3)}
    raw = (_mock_response("Thursday"), datetime.date(2027, 1, 14), overrides)

    with patch(
        "waste_collection_schedule.service.GreenwichCalendar.datetime.date",
        _FrozenDate,
    ):
        entries = client.parse(raw)

    by_type = {}
    for entry in entries:
        by_type.setdefault(entry["type"], []).append(entry["date"])

    assert datetime.date(2027, 1, 3) in by_type["recycling"]
    assert datetime.date(2027, 1, 3) in by_type["food and garden"]
    assert datetime.date(2027, 1, 3) in by_type["general"]
    assert all(d >= datetime.date(2027, 1, 1) for d in by_type["recycling"])


def test_no_past_dates_without_bank_holiday_override():
    client = _CalendarClient(address="29 - Coupland Place - London - SE18 7SN")
    raw = (_mock_response("Thursday"), datetime.date(2027, 1, 7), {})

    with patch(
        "waste_collection_schedule.service.GreenwichCalendar.datetime.date",
        _FrozenDate,
    ):
        entries = client.parse(raw)

    assert len([e for e in entries if e["type"] == "recycling"]) == 10
    assert len([e for e in entries if e["type"] == "general"]) == 5
    assert all(e["date"] >= datetime.date(2027, 1, 1) for e in entries)


@pytest.mark.parametrize(
    ("week", "expected"),
    [("Week A", datetime.date(2027, 1, 14)), ("Week B", datetime.date(2027, 1, 7))],
)
def test_black_top_week_is_anchored_on_the_table_year(week, expected):
    """The Week B start has no year and must not default to the current one."""
    client = _CalendarClient(address="29 - Coupland Place - London - SE18 7SN")
    client._session = MagicMock()
    client._session.get.return_value.text = """
        <table>
          <thead><tr><th>Week</th><th>Week A</th><th>Week B</th></tr></thead>
          <tbody><tr>
            <td>1</td>
            <td>Monday 29 December 2025 to Friday 2 January 2026</td>
            <td>Monday 5 January to Friday 9 January 2026</td>
          </tr></tbody>
        </table>
    """

    assert (
        client._get_black_top_bin_next_collection_date(week, datetime.date(2027, 1, 7))
        == expected
    )
