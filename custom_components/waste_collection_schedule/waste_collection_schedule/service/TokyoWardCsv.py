"""Collection days of wards in Tokyo that publish them as a CSV file.

These files have a row per part of the ward with the weekdays for each kind of
waste, like 月曜日、木曜日 (every Monday and Thursday) or 第1・第3土曜日 (the first
and third Saturday of the month).
"""

import csv
import datetime
import io
import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from waste_collection_schedule import recurrence
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions

_WEEKS = 26


def _plain(text: str) -> str:
    """Normal digits, and one sign for 1〜16番 (there are two in use)."""
    return unicodedata.normalize("NFKC", text).replace("\N{WAVE DASH}", "~")


def read_rows(response: Any, *_: Any) -> list[dict[str, str]]:
    """The rows of a Shift-JIS file."""
    return list(csv.DictReader(io.StringIO(_plain(response.content.decode("cp932")))))


def pick_area(areas: Mapping[str, Any], wanted: str) -> Any:
    """The row of an area, or an error with the areas in the same town."""
    key = re.sub(r"\s+", "", _plain(wanted))
    if key in areas:
        return areas[key]
    town = re.split(r"\d", key)[0]
    near = [area for area in areas if town and area.startswith(town)]
    raise SourceArgumentNotFoundWithSuggestions("area", wanted, near or list(areas))


def collection_days(text: str) -> Iterable[datetime.date]:
    """The coming dates for 月曜日、木曜日 or 第1・第3土曜日, without New Year."""
    weeks = {int(number) for number in re.findall(r"第(\d)", text)}
    for name in set(re.findall(r"(.)曜", text)):
        weekday = recurrence.weekday(f"{name}曜日")
        if weekday is None:
            continue
        for day in recurrence.recurring(
            recurrence.next_weekday(weekday), recurrence.WEEKLY, _WEEKS
        ):
            # Nothing is collected from 31 December to 3 January, and it is not
            # moved to another day.
            closed = (day.month, day.day) in {(12, 31), (1, 1), (1, 2), (1, 3)}
            if not closed and (not weeks or (day.day - 1) // 7 + 1 in weeks):
                yield day
