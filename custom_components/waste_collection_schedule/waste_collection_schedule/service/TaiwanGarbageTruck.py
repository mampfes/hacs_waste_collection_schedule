"""Garbage truck stops in Taiwan.

In Taiwan you bring your waste to the truck. The cities publish the list of
stops with the time and, in most places, the weekdays. This module holds what
those lists have in common: finding a stop by its name and turning a weekday
into dates.
"""

import datetime
import re
import unicodedata
from collections.abc import Iterable

import holidays

from waste_collection_schedule import recurrence
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
)

_WEEKS = 13
_DIGITS = "一二三四五六七八九"
_SECTION = re.compile(f"([{_DIGITS}])段")


def clean(name: str) -> str:
    """Write a stop or an address one way: 臺/台, 一段/1段, no spaces."""
    name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name)).replace("臺", "台")
    return _SECTION.sub(lambda m: f"{_DIGITS.index(m[1]) + 1}段", name)


def pick_stop(names: Iterable[str], wanted: str) -> str:
    """The stop called ``wanted``, or the only one that has it in its name."""
    stops = {clean(name): name for name in names}
    key = clean(wanted)
    if key in stops:
        return stops[key]
    found = [name for stop, name in stops.items() if key in stop]
    if len(found) == 1:
        return found[0]
    if found:
        raise SourceArgAmbiguousWithSuggestions("stop", wanted, sorted(found)[:20])
    road = re.match(r".*?[路街道]", key)
    near = [n for stop, n in stops.items() if road and road[0] in stop]
    raise SourceArgumentNotFoundWithSuggestions("stop", wanted, sorted(near)[:20])


def _new_year(years: Iterable[int]) -> set[datetime.date]:
    """The first three days of Chinese New Year, when no truck runs."""
    days = holidays.country_holidays(
        "TW", years=years, language="en_US", observed=False
    )
    return {day for day, name in days.items() if name == "Chinese New Year"}


def collection_days(weekday: int) -> list[datetime.date]:
    """The coming dates on a weekday (Monday is 0) without Chinese New Year."""
    days = recurrence.recurring(
        recurrence.next_weekday(weekday), recurrence.WEEKLY, _WEEKS
    )
    closed = _new_year({day.year for day in days})
    return [day for day in days if day not in closed]
