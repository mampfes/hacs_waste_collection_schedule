"""The bulky waste notices of STKH Sopron és Térsége Nonprofit Kft. (Hungary).

A settlement's page links a "Lomtalanítási Tájékoztató – <settlement>, 2026" PDF
beside its calendars. It prints the day and the form of the collection in one
place, in carelessly varying punctuation::

    2026. július 27. - hétfő – közterületi (házhoz menő)
    2026. május 27. (szerda) – gyűjtőpontos
    2026. május 28. csütörtök (közterületi házhoz menő)

A day is given only where that place holds one date (or one range of days) and
nothing else. Where it differs by district or street the notice gives several, or
says so, and no day is given. The other documents linked beside it ("Fertőd –
Tőzeggyármajor", the towns' district lists) are for parts of a settlement and are
not read.
"""

from __future__ import annotations

import datetime
import logging
import re
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import parsers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service import StkhCalendar as stkh
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_CAPTION = re.compile(r"Lomtalanítási\s+Tájékoztató\b.*?(?<!\d)(20\d\d)(?!\d)", re.I)
_TITLE = re.compile(r"Lomtalanítási\s+tájékoztató\s+(20\d\d)", re.IGNORECASE)
_SECTION = re.compile(
    r"lomtalanítás\s+(?:időpontja\s+és\s+)?formája\s*:(.*?)Lomtalanítás\s+során",
    re.IGNORECASE,
)
# ("árpilis" is a misprint of Chernelházadamonya's notice.)
_MONTHS = {**MONTHS, "árpilis": 4}
_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
_DAY = re.compile(
    r"(?P<printed>(?P<year>20\d\d)\s*\.?\s*"
    rf"(?P<month>{'|'.join(_MONTHS)})\s*\.?\s*"
    r"(?P<day>\d{1,2})(?:\s*[-–]\s*(?P<to>\d{1,2}))?(?!\d)\.?)"
    rf"\s*[-–]?\s*\(?\s*(?P<weekday>{'|'.join(_WEEKDAYS)})?\s*\)?"
    r"\s*[-–]?\s*\(?\s*"
    r"(?P<form>közterületi\s*\(?\s*házhoz\s+menő|gyűjtőpontos)\s*\)?\s*\.?",
    re.IGNORECASE,
)
# A section that is expected to give no day for the whole settlement.
_BY_PART = re.compile(r"körzet|városrész|felől|felé|\d\s*,\s*\d", re.IGNORECASE)
_PLACE = re.compile(
    r"Gyűjtőpont\s+helyszíne\s*:\s*(.*?)\s*"
    r"(?:Az\s+elszállítást\s+megelőző|A\s+lom\s+hulladékokat)"
)
_ANNOUNCED = re.compile(
    r"megelőző\s+gyűjtés\s+időtartama\s*:\s*Önkormányzat\s+helyben\s+hirdeti\s+ki"
)


def notice_links(response: Any) -> list[str]:
    """The settlement's notices of this year and later, else the latest linked."""
    found: dict[str, int] = {}
    for anchor in parsers.HtmlParser("a[data-caption][href]")(response):
        url = str(anchor["href"])
        caption = _CAPTION.search(str(anchor["data-caption"]))
        # ("omtalan" in the address is what tells a notice from a calendar.)
        if caption and "omtalan" in url and url.lower().endswith(".pdf"):
            found[url] = int(caption[1])
    if not found:
        return []
    year = datetime.date.today().year
    first = min(year, max(found.values()))
    return [url for url, printed in found.items() if printed >= first]


def links(response: Any, *keys: Any, **params: Any) -> list[str]:
    """The calendars on a settlement's page, and its bulky waste notices."""
    return stkh.calendar_links(response, *keys, **params) + notice_links(response)


def is_notice(url: str) -> bool:
    return "omtalan" in url


def _is_notice_response(response: Any) -> bool:
    # The address asked for, so that a redirected notice is not read as a calendar.
    asked = getattr(getattr(response, "request", None), "url", None)
    return is_notice(str(asked or "")) or is_notice(str(response.url))


def bulky_day(text: str) -> IcsEvent | None:
    """The day of one notice's text, None when it names none for everybody.

    Raises ValueError for a notice that is not understood.
    """
    text = " ".join(text.split())
    found = _SECTION.search(text)
    if not found:
        raise ValueError("no date section in the notice")
    section = found[1].strip()
    day = _DAY.fullmatch(section)
    if not day:
        if _BY_PART.search(section):
            return None
        raise ValueError(f"unreadable day: {section!r}")
    year = int(day["year"])
    title = _TITLE.search(text)
    if title and int(title[1]) != year:
        raise ValueError(f"a day of {year} in a notice of {title[1]}")
    when = datetime.date(year, _MONTHS[day["month"].lower()], int(day["day"]))
    weekday = day["weekday"]
    if weekday and _WEEKDAYS.index(weekday.lower()) != when.weekday():
        raise ValueError(f"{when} is printed as {weekday}")
    notes = [day["printed"]] if day["to"] else []
    if day["form"].lower() == "gyűjtőpontos":
        place = _PLACE.search(text)
        if place and 0 < len(place[1]) <= 120:
            # The full stop of the sentence, not that of "Alkotmány u.".
            note = "Gyűjtőpont: " + re.sub(r"(?<!\bu)\s*\.$", "", place[1])
            if _ANNOUNCED.search(text):
                note += " (a leadás idejét az önkormányzat hirdeti ki)"
            notes.append(note)
    return IcsEvent(when, BULKY, None, "; ".join(notes) or None)


class WithNotices(Parser["list[IcsEvent]"]):
    """The calendars read by ``parser``, and the days of the notices among them.

    A notice only adds to the calendars: one that cannot be read is logged and
    left out.
    """

    def __init__(self, parser: Parser[list[IcsEvent]]) -> None:
        self.parser = parser
        # (pypdf keeps the justified lines in order.)
        self.text = parsers.PdfTextParser()

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        notices = [item for item in responses if _is_notice_response(item)]
        calendars = [item for item in responses if item not in notices]
        events = list(self.parser(calendars, source))
        if not events:
            return events  # a notice alone is no schedule
        days: dict[int, set[IcsEvent]] = {}
        for item in notices:
            try:
                day = bulky_day(self.text(item, source))
            except Exception as error:  # a broken PDF raises any of many
                _LOGGER.warning("No bulky waste day read in %s: %s", item.url, error)
                continue
            if day:
                days.setdefault(day.date.year, set()).add(day)
        for year, found in sorted(days.items()):
            if len({event.date for event in found}) > 1:
                _LOGGER.warning("The bulky waste notices of %s disagree", year)
                continue
            events.append(sorted(found, key=str)[0])
        return events
