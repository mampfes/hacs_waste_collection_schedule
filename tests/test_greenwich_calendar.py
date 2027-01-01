import datetime
import os
import sys
from unittest.mock import MagicMock, patch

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
    assert datetime.date(2027, 1, 3) in by_type["garden"]
    assert datetime.date(2027, 1, 3) in by_type["food"]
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
    assert len([e for e in entries if e["type"] == "food"]) == 5
    assert all(e["date"] >= datetime.date(2027, 1, 1) for e in entries)
