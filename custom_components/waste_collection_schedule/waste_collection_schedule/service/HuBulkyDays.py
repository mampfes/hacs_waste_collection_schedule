"""The bulky waste days printed beside the table of a MOHU-template calendar.

The template has a "Lomtalanítás" section above the table of the regular rounds. Some
providers print the settlement's day in it, in one of these forms::

    2027. március 20.           2027 február 18.          2027. február. 17.
    2027.05.18.                 2027. május 4-5.          2027. március 22-én és 23-án
    2027. június 1. (kedd) és 2027. június 3. (csütörtök)
    2027. március 6., szeptember 15.

ÉAK prints two days to choose from in a line of its own instead::

    Lomtalanítás napja: 2027. március 12. vagy 2027. szeptember 3., (előre egyeztetett ...

Only that section is read, and only dates of the year in the calendar's title. A section
gives no day when the day is on request or not yet agreed, or when it differs by district
or street.
"""

from __future__ import annotations

import datetime
import logging
import re
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import lookups, parsers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

BULKY = "Lomtalanítás"

_TITLE = re.compile(r"(20\d\d)\.\s*évi\s+hulladéknaptár", re.IGNORECASE)
_SECTION = re.compile(r"^\s*Lomtalanítás\b(.*?)(?=^\s*Hulladékudvar)", re.DOTALL | re.M)
# A section whose heading stands below the next one's (TAPPE).
_SWAPPED = re.compile(
    r"^(\s*Lomtalanítás:)(\s*Hulladékudvarok:)(\s*20\d\d\.[\d. ,]*(?:és[\d. ,]+)?)$",
    re.M,
)
# The days a household may choose from, "A további oldalakon" where they differ.
_OFFERED = re.compile(r"Lomtalanítás\s+napja:(.*?)Bejelentkezési", re.DOTALL)
# Why a section has no day for the whole settlement.
_NO_COMMON_DAY = re.compile(
    r"kérhető"  # on request
    r"|egyeztetés\s+alatt"  # not yet agreed
    r"|megvalósult"  # over
    r"|felosztás|egyes\s+utcákat"  # by street
    r"|körzet|városrész|\bK\d\b|\b(?:kelet|nyugat|észak|dél):"  # by district
    r"|,\s+[A-ZÁÉÍÓÖŐÚÜŰ]\w+[eoö]n\s+20\d\d"  # "..., Fövenyesen 2026.04.07-én"
    r"|\d\.,\s*\d{1,2}\.(?!\s*\d)"  # "június 7., 21., 30.": by street
    r"|(?:családi|Társasház)\s+\d+\s*:"  # by district
    r"|között|hetében"  # within a period, on the household's own collection day
    r"|kapcsolatban\s+érdeklődhet|bejelentés\s+köteles",  # no day printed
    re.IGNORECASE,
)
# Békés: each of the two days is for one part of the town.
_BY_DISTRICT = re.compile(r"vegyék\s+figyelembe\s+az\s+érvényes\s+körzetbeosztást")
_DATE = re.compile(
    # "20027" is a printing error for 2027.
    r"(?<!\d)(?P<year>200?\d\d)(?:\.\s*|\s+)"
    rf"(?:(?P<number>0[1-9]|1[0-2])\.|(?P<name>(?i:{'|'.join(MONTHS)}))\.?\s)"
    # Not the last day to register for it, "2026.04.22-ig".
    r"\s*(?P<day>\d{1,2})(?!\d|\.?-ig\b)"
    r"(?:\s*[-–]\s*(?P<to>\d{1,2})(?!\d)"
    r"|(?:-[áé]n)?\s+és\s+(?P<also>\d{1,2})-[áé]n)?"
    r"(?:-[áé]n)?\.?"
    # The part of the settlement, "(Badacsonyörs)". A weekday is in lower case.
    r"(?:\s*\((?P<part>[A-ZÁÉÍÓÖŐÚÜŰ][^)]*)\))?"
)
# A year printed once for several days: "2027. március 6., szeptember 15.",
# "2026. március 13. és november 6.", "2027.03.13. és 03.20.".
_MONTH_DAY = (
    rf"(?:(?i:{'|'.join(MONTHS)})\s+\d{{1,2}}|(?:0[1-9]|1[0-2])\.\s*\d{{1,2}})(?!\d)"
)
_YEAR_ONCE = re.compile(
    rf"(20\d\d\.\s*)({_MONTH_DAY}(?:\s*[-–]\s*\d{{1,2}})?\.(?:,\s*|\s+és\s+))"
    rf"(?={_MONTH_DAY})"
)
# "Bejelentési határidő 2027. május 13.": the last day to register for it.
_DEADLINE = re.compile(r"Bejelentési\s+határidő.*", re.IGNORECASE | re.DOTALL)
_NOTES = (
    (re.compile(r"várható", re.IGNORECASE), "Várható időpont"),
    (
        re.compile(
            r"lomtalanítási\s+igényét|előzetes\s+bejelent(?:kez)?és"
            r"|regisztrációhoz\s+kötött",
            re.IGNORECASE,
        ),
        "Előzetes bejelentkezés szükséges",
    ),
)


def _events(
    section: str, year: str | None, settlement: str | None
) -> list[IcsEvent] | None:
    """The days of one section, None when they are another part's.

    Without the ``year`` of a title the printed one counts.
    """
    repeated = 1
    while repeated:
        section, repeated = _YEAR_ONCE.subn(r"\1\2\1", section, count=1)
    notes = [note for pattern, note in _NOTES if pattern.search(section)]
    events: list[IcsEvent] = []
    for match in _DATE.finditer(section):
        printed = match["year"]
        own_year = printed[:2] + printed[-2:]
        if year and own_year != year:
            continue
        part = match["part"]
        if (
            part
            and settlement
            and lookups.normalize_loose(part) != lookups.normalize_loose(settlement)
        ):
            return None
        month = int(match["number"] or MONTHS[match["name"].lower()])
        days = [int(match["day"])]
        round_of_days = bool(match["to"])
        if match["also"]:
            # Two days in a row are one round, others are two.
            round_of_days = int(match["also"]) == days[0] + 1
            if not round_of_days:
                days.append(int(match["also"]))
        text = (
            [own_year + match[0][len(printed) :].split(" (")[0]]
            if round_of_days
            else []
        )
        if notes:
            text = [days_text.rstrip(".") for days_text in text]
        for day in days:
            try:
                when = datetime.date(int(own_year), month, day)
            except ValueError:  # no such day
                continue
            events.append(IcsEvent(when, BULKY, None, "; ".join(text + notes) or None))
    return events


def bulky_days(text: str, settlement: str | None = None) -> list[IcsEvent] | None:
    """The days in the sections of a calendar's text.

    A round of several days is given on its first day, the day the waste must be out,
    and the printed days are in the description.

    ``settlement`` leaves out a day printed for another part of it. None means that no
    day is expected: not a calendar, or one with no day for the whole settlement. An
    empty list means that a day was expected but not read.
    """
    title = _TITLE.search(text)
    if "Lomtalanítás napja:" in text:
        offered = _OFFERED.search(text)
        days = _events(offered[1], title and title[1], settlement) if offered else None
        choice = "Több nap közül választható, előzetes bejelentkezés szükséges"
        return [day._replace(description=choice) for day in days or []] or None
    text = _SWAPPED.sub(r"\1\3\2", text)
    sections = [_DEADLINE.sub("", m[1]) for m in _SECTION.finditer(text)]
    if not sections or _BY_DISTRICT.search(text):
        return None
    if any(_NO_COMMON_DAY.search(section) for section in sections):
        # Also where a second calendar in the same PDF, a part's own, has a day.
        return None
    events: list[IcsEvent] = []
    for section in sections:
        days = _events(section, title and title[1], settlement)
        if days is None:
            return None
        events.extend(days)
    return events


class WithBulkyDays(Parser["list[IcsEvent]"]):
    """The events of ``parser``, and the bulky waste days of the same PDFs."""

    def __init__(self, parser: Parser[list[IcsEvent]]) -> None:
        self.parser = parser
        self.layout = parsers.PdfWordLayoutParser()

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        events = list(self.parser(response, source))
        # With a postal code the calendar is that part's own.
        settlement = str(getattr(source, "params", {}).get("municipality") or "")
        if re.search(r"\d{4}", settlement):
            settlement = ""
        for item in response if isinstance(response, (list, tuple)) else [response]:
            if not parsers.is_pdf(item):
                continue
            for layout in self.layout(item, source):
                text = "\n".join(line.text for line in layout.lines)
                days = bulky_days(text, settlement or None)
                if days == []:
                    _LOGGER.warning("No bulky waste day read in %s", item.url)
                # A day the parser also read by street is given once.
                printed = {day.date for day in days or []}
                events = [
                    event
                    for event in events
                    if event.title != BULKY or event.date not in printed
                ]
                events.extend(days or [])
        return events
