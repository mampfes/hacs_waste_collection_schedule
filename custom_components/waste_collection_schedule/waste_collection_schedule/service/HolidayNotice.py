"""Collection moves a council announces on a web page, not in its schedule.

Some councils keep the normal pattern in their collection schedule over
Christmas and New Year, and publish the revised days as prose or a table on a
page of their own::

    Friday 25 December 2026 | Collections move to Monday 28 December 2026

:class:`PublishedHolidayMoves` reads such a page and moves the rows it names::

    preprocess = Compose(
        ExplodeList(_rows),
        PublishedHolidayMoves("https://www.example.gov.uk/christmas-bins"),
    )
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Collection, Iterable, Sequence
from typing import TYPE_CHECKING, Any

from bs4 import BeautifulSoup

from waste_collection_schedule.preprocessors import HolidayShift, Preprocessor

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
_DATE = (
    rf"(?:({'|'.join(_WEEKDAYS)})\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\s+"
    rf"({'|'.join(_MONTHS)})(?:\s+(\d{{4}}))?"
)
_MOVE = re.compile(rf"{_DATE}[^0-9]{{0,80}}?\bmoves?\s+to\s+{_DATE}", re.IGNORECASE)
_MAX_MOVE = datetime.timedelta(days=14)


def _resolve(
    parts: Sequence[str | None], around: datetime.date
) -> datetime.date | None:
    """The date of a ``_DATE`` match, a missing year being the nearest to ``around``.

    The weekday has to match when the year is missing, so a page left over from
    last year does not move this year's collections.
    """
    weekday, day, month, year = (part or "" for part in parts)
    years = [int(year)] if year else range(around.year - 1, around.year + 2)
    options = []
    for candidate in years:
        try:
            option = datetime.date(
                candidate, _MONTHS.index(month.lower()) + 1, int(day)
            )
        except ValueError:
            continue
        if year or not weekday or _WEEKDAYS[option.weekday()] == weekday.lower():
            options.append(option)
    return min(options, key=lambda option: abs(option - around), default=None)


def published_moves(
    text: str, around: datetime.date
) -> dict[datetime.date, datetime.date]:
    """Read ``{normal date: revised date}`` from "<date> ... move to <date>" text.

    Args:
        text: the page's visible text.
        around: the date a move without a year is resolved against.
    """
    moves = {}
    for match in _MOVE.finditer(re.sub(r"\s+", " ", text)):
        groups = match.groups()
        normal = _resolve(groups[:4], around)
        if normal is None:
            continue
        revised = _resolve(groups[4:], normal)
        if revised is not None and abs(revised - normal) <= _MAX_MOVE:
            moves[normal] = revised
    return moves


class PublishedHolidayMoves(Preprocessor[Any, "tuple[datetime.date, str]"]):
    """Move ``(date, key)`` rows to the days a council's notice page announces.

    The notice is an addition to a schedule that is already complete, so a page
    that cannot be fetched is logged and the rows pass through unchanged.

    Args:
        urls: the notice page, then any fallbacks; the first that announces a
            move is used.
        months: the months the notice covers. The page is only requested when a
            row falls in one of them.
        timeout: request timeout in seconds.
    """

    def __init__(
        self, *urls: str, months: Collection[int] = (12, 1), timeout: int = 30
    ):
        if not urls:
            raise ValueError("PublishedHolidayMoves needs at least one URL")
        self.urls = urls
        self.months = months
        self.timeout = timeout

    def _moves(
        self, source: BaseSource, around: datetime.date
    ) -> dict[datetime.date, datetime.date]:
        for url in self.urls:
            try:
                response = source.session.get(url, timeout=self.timeout)
                response.raise_for_status()
            except OSError as error:  # both HTTP clients' errors derive from it
                _LOGGER.warning("Holiday notice %s not available: %s", url, error)
                continue
            text = BeautifulSoup(response.text, "html.parser").get_text(" ")
            moves = published_moves(text, around)
            if moves:
                return moves
        return {}

    def __call__(
        self, records: Any, source: BaseSource | None = None
    ) -> Iterable[tuple[datetime.date, str]]:
        rows = list(records)
        affected = [day for day, _ in rows if day.month in self.months]
        if source is None or not affected:
            return rows
        moves = self._moves(source, min(affected))
        return HolidayShift(lambda day, _key, _source: moves.get(day, day))(
            rows, source
        )
