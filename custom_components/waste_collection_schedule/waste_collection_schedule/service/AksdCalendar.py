"""The waste calendar of A.K.S.D. Kft. (Debrecen and 19 settlements around it).

https://www.aksd.hu/hulladeknaptar holds the streets of one settlement, chosen by
a post of its postal code, with the collection days as rules in words:

* "Csütörtök", "Hétfő, péntek": every week;
* "Minden páros héten péntek": every even (or odd, "páratlan") ISO week;
* "Tárgyhó második páros hét csütörtök": the second Thursday of the month that
  falls in an even week. The 2027 calendar PDFs of Hajdúbagos and Hosszúpályi
  have the days this gives (but for one in Hajdúbagos, 19 August for 26);
* "Márciustól novemberig minden páratlan héten kedd": from March to November;
* a note without a day (garden waste is brought to a collection point): none.
"""

import json
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from waste_collection_schedule import lookups, recurrence
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

NAME_MAP = {
    "black": "General waste",
    "yellow": "Recycling",
    "brown": "Garden waste (bin)",
    "green": "Garden waste (bag)",
    "lockable": "Food waste",
}
SEASONAL_TYPES = {"brown", "green"}
SEASON_MONTHS = range(3, 13)
# The settlements that are more than one postal code have one list for all.
ZIP_CODES = {
    "Álmosd": "4285",
    "Bagamér": "4286",
    "Debrecen": "4024",
    "Ebes": "4211",
    "Fülöp": "4266",
    "Hajdúbagos": "4273",
    "Hajdúszovát": "4212",
    "Hosszúpályi": "4274",
    "Kokad": "4284",
    "Létavértes": "4281",
    "Mikepércs": "4271",
    "Monostorpályi": "4275",
    "Nagyhegyes": "4064",
    "Nyírábrány": "4264",
    "Nyíracsád": "4262",
    "Nyíradony": "4254",
    "Nyírmártonfalva": "4263",
    "Sáránd": "4272",
    "Újléta": "4288",
    "Vámospércs": "4287",
}
# The only one there was: what a configuration without a settlement means.
DEFAULT_SETTLEMENT = "Debrecen"
CALENDAR_URL = "https://www.aksd.hu/hulladeknaptar"
ZIP_URL = "https://www.aksd.hu/ajax/save_customer_zip"
DAYS_AHEAD = 366


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().strip())
    return "".join(c for c in text if not unicodedata.combining(c))


@dataclass(frozen=True)
class _Rule:
    """A rule in words: which days of the year it means."""

    weekdays: frozenset[int]
    odd_weeks: bool | None
    nth_in_month: int | None
    months: range | None

    def includes(self, day: date) -> bool:
        if day.weekday() not in self.weekdays or not self._in_week(day):
            return False
        if self.months is not None and day.month not in self.months:
            return False
        if self.nth_in_month is None:
            return True
        same_days = (day - timedelta(weeks=back) for back in range(5))
        earlier = [d for d in same_days if d.month == day.month and self._in_week(d)]
        return len(earlier) == self.nth_in_month

    def _in_week(self, day: date) -> bool:
        return self.odd_weeks is None or self.odd_weeks == bool(
            day.isocalendar().week % 2
        )


def _parse_rule(text: str) -> _Rule:
    words = re.findall("[a-z]+", _normalize(text))
    parity = {"paratlan": True, "paros": False}
    number = {"elso": 1, "masodik": 2, "harmadik": 3}
    monthly = "targyho" in words
    nth = next((number[w] for w in words if w in number), None)
    if monthly != (nth is not None):
        raise ValueError(f"unknown rule of the AKSD calendar: {text}")
    months = None
    if "marciustol" in words:
        if "novemberig" not in words:
            raise ValueError(f"unknown season of the AKSD calendar: {text}")
        months = range(3, 12)
    return _Rule(
        weekdays=frozenset(
            day for w in words if (day := recurrence.weekday(w)) is not None
        ),
        odd_weeks=next((parity[w] for w in words if w in parity), None),
        nth_in_month=nth,
        months=months,
    )


def _no_collection(day: date, settlement: str) -> bool:
    """The holidays without collection, as the calendar page says."""
    return (day.month, day.day) == (1, 1) or (
        settlement == DEFAULT_SETTLEMENT and (day.month, day.day) == (8, 20)
    )


class _CalendarClient:
    _session: Any

    def __init__(self, street: str | None = None, municipality: str | None = None):
        self._street = street or ""
        self._zip_code = lookups.resolve(
            ZIP_CODES,
            municipality or DEFAULT_SETTLEMENT,
            argument="municipality",
            normalize=lookups.normalize_loose,
        )
        self._settlement = next(
            name for name, code in ZIP_CODES.items() if code == self._zip_code
        )

    def _get_streets(self) -> Any:
        session = self._session
        r = session.get(CALENDAR_URL, timeout=30)
        r.raise_for_status()
        r = session.post(
            ZIP_URL,
            data={"zip": self._zip_code, "type": "residential", "close": "false"},
            timeout=30,
        )
        r.raise_for_status()
        r = session.get(CALENDAR_URL, timeout=30)
        r.raise_for_status()
        return r

    def retrieve(self):
        return self._get_streets()

    def parse(self, response):
        match = re.search(
            "const wasteCalendarStreets = (\\[.*?\\]);\\s*\\n", response.text
        )
        if not match:
            raise ValueError("Could not find street data on the AKSD calendar page")
        streets = json.loads(match.group(1))
        wanted = _normalize(self._street)
        street = next(
            (
                s
                for s in streets
                if wanted == _normalize(s["label"])
                or wanted in [_normalize(v) for v in s.get("searchValues", [])]
            ),
            None,
        )
        if street is None:
            names = sorted({s["label"] for s in streets})
            close = [name for name in names if wanted and wanted in _normalize(name)]
            raise SourceArgumentNotFoundWithSuggestions(
                "street", self._street, close or names
            )
        return list(self._collections(street["options"]))

    def _collections(self, options: dict[str, list[str]]) -> Iterator[tuple[date, str]]:
        today = date.today()
        days = [today + timedelta(days=n) for n in range(DAYS_AHEAD)]
        for bin_type, rules in options.items():
            for rule in map(_parse_rule, rules):
                for day in days:
                    if (
                        rule.includes(day)
                        and not _no_collection(day, self._settlement)
                        and (
                            bin_type not in SEASONAL_TYPES or day.month in SEASON_MONTHS
                        )
                    ):
                        yield day, NAME_MAP.get(bin_type) or str(bin_type)


class CalendarRetriever(RetrieverFunc):
    def __call__(self, source: BaseSource) -> Any:
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.retrieve()


class CalendarParser(Parser[list[tuple[date, str]]]):
    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[tuple[date, str]]:
        if source is None:
            raise ValueError("Calendar parser requires a source")
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.parse(response)
