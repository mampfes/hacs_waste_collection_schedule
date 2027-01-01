"""AksdCalendar retrieval and parsing, using the pipeline HTTP session."""

import json
import logging
import re
import unicodedata
from datetime import date, timedelta
from typing import Any

from bs4 import BeautifulSoup

from waste_collection_schedule import recurrence
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.preprocessors import Schedule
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
ZIP_CODE = "4024"
CALENDAR_URL = "https://www.aksd.hu/hulladeknaptar"
ZIP_URL = "https://www.aksd.hu/ajax/save_customer_zip"
DAYS_AHEAD = 366
HOLIDAY_URL = "https://www.aksd.hu/unnepi-nyitva-tartas-es-szemetszallitasi-rend"
# The whole rule, without accents: any other wording moves nothing.
HOLIDAY_RULE = re.compile(
    r"mely alol a januar 1\., illetve debrecenben az augusztus 20\. is kivetelt "
    r"kepez\. az ezen napokon elmarado szallitast a legkozelebbi szombati napon "
    r"potoljuk \(hetfo, kedd: megelozo szombat ?/ ?szerda, csutortok, pentek: "
    r"soron kovetkezo szombat\)"
)
NO_COLLECTION = ((1, 1), (8, 20))

_LOGGER = logging.getLogger(__name__)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().strip())
    return "".join(c for c in text if not unicodedata.combining(c))


def _parse_rule(text: str) -> tuple[bool, set[int]]:
    """Return (odd_weeks_only, weekdays) for a text such as
    "Csütörtök" or "Minden páratlan héten kedd vagy péntek"."""
    norm = _normalize(text)
    odd_only = "paratlan" in norm
    days = {
        day
        for word in re.findall("[a-z]+", norm)
        if (day := recurrence.weekday(word)) is not None
    }
    return (odd_only, days)


def _holidays(page: str, years: range) -> dict[date, date]:
    """``{holiday: Saturday it is made up on}`` by the rule the page states."""
    text = BeautifulSoup(page, "html.parser").get_text(" ")
    if not HOLIDAY_RULE.search(" ".join(_normalize(text).split())):
        _LOGGER.warning("The holiday rule of %s could not be read", HOLIDAY_URL)
        return {}
    moves = {}
    for day in (
        date(year, *month_day) for year in years for month_day in NO_COLLECTION
    ):
        weekday = day.weekday()
        if weekday < 5:
            # Monday and Tuesday: the Saturday before; else the one after.
            saturday = -2 - weekday if weekday < 2 else 5 - weekday
            moves[day] = day + timedelta(days=saturday)
    return moves


class _CalendarClient:
    _session: Any

    def __init__(self, street: str):
        self._street = street

    def _get_streets(self) -> Any:
        session = self._session
        r = session.get(CALENDAR_URL, timeout=30)
        r.raise_for_status()
        r = session.post(
            ZIP_URL,
            data={"zip": ZIP_CODE, "type": "residential", "close": "false"},
            timeout=30,
        )
        r.raise_for_status()
        r = session.get(CALENDAR_URL, timeout=30)
        r.raise_for_status()
        return r

    def retrieve(self):
        response = self._get_streets()
        # Without the page the weekly days still stand.
        response.holiday_page = ""
        try:
            rule = self._session.get(HOLIDAY_URL, timeout=30)
            if rule.status_code == 200:
                response.holiday_page = rule.text
        except OSError as error:  # what every request error is
            _LOGGER.warning("%s could not be fetched: %s", HOLIDAY_URL, error)
        return response

    def parse(self, response):
        match = re.search(
            "const wasteCalendarStreets = (\\[.*?\\]);\\s*\\n", response.text
        )
        if not match:
            raise ValueError("Could not find street data on the AKSD calendar page")
        streets = json.loads(match.group(1))
        wanted = _normalize(self._street)
        # Some streets differ only in accents: the exact label comes first.
        exact = unicodedata.normalize("NFC", self._street.strip().lower())
        street = next(
            (
                s
                for s in streets
                if exact == unicodedata.normalize("NFC", s["label"].strip().lower())
            ),
            None,
        ) or next(
            (
                s
                for s in streets
                if wanted == _normalize(s["label"])
                or wanted in [_normalize(v) for v in s.get("searchValues", [])]
            ),
            None,
        )
        if street is None:
            suggestions = sorted(
                {
                    s["label"]
                    for s in streets
                    if wanted and wanted in _normalize(s["label"])
                }
            )
            if suggestions:
                raise SourceArgumentNotFoundWithSuggestions(
                    "street", self._street, suggestions[:20]
                )
            raise SourceArgumentNotFound("street", self._street)
        today = date.today()
        until = today + timedelta(days=DAYS_AHEAD - 1)
        holidays = _holidays(
            getattr(response, "holiday_page", ""), range(today.year, until.year + 1)
        )
        schedules = []
        for bin_type, rules in street["options"].items():
            for rule in rules:
                odd_only, weekdays = _parse_rule(rule)
                for weekday in sorted(weekdays):
                    moved = [
                        holiday
                        for holiday in holidays
                        if holiday.weekday() == weekday
                        and (not odd_only or holiday.isocalendar().week % 2)
                        and (
                            bin_type not in SEASONAL_TYPES
                            or holiday.month in SEASON_MONTHS
                        )
                    ]
                    schedules.append(
                        Schedule(
                            key=NAME_MAP.get(bin_type) or str(bin_type),
                            start=recurrence.next_weekday(weekday, on_or_after=today),
                            until=until,
                            iso_week_parity="odd" if odd_only else None,
                            exclude=moved,
                            extra=[
                                holidays[day]
                                for day in moved
                                if today <= holidays[day] <= until
                            ],
                        )
                    )
        return schedules


def in_season(row, _source) -> bool:
    collection_date, label = row
    return (
        label not in {NAME_MAP[t] for t in SEASONAL_TYPES}
        or collection_date.month in SEASON_MONTHS
    )


class CalendarRetriever(RetrieverFunc):
    def __call__(self, source: BaseSource) -> Any:
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.retrieve()


class CalendarParser(Parser[list[Schedule]]):
    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[Schedule]:
        if source is None:
            raise ValueError("Calendar parser requires a source")
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.parse(response)
