"""The bulky waste days printed beside the table of a MOHU-template calendar.

The template has a "Lomtalanítás" section above the table of the regular rounds. Some
providers print the settlement's days in it ("2027. március 20."), a two-day round as
"2027. május 4-5.".
"""

from __future__ import annotations

import datetime
import logging
import re
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import parsers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

BULKY = "Lomtalanítás"

_SECTION = re.compile(r"^\s*Lomtalanítás\b(.*?)^\s*Hulladékudvar", re.DOTALL | re.M)
_DAY = re.compile(
    rf"(20\d\d)\.\s*({'|'.join(MONTHS)})\s+(\d{{1,2}})(?:\s*[-–]\s*(\d{{1,2}}))?\.",
    re.IGNORECASE,
)


def bulky_days(text: str) -> list[IcsEvent]:
    """The days in the section; a round of several days is given on its first.

    That is the day the waste must be out; the printed days are the description.
    """
    section = _SECTION.search(text)
    events = []
    for match in _DAY.finditer(section[1] if section else ""):
        year, month, first, last = match.groups()
        when = datetime.date(int(year), MONTHS[month.lower()], int(first))
        events.append(IcsEvent(when, BULKY, None, match[0] if last else None))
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
        for item in response if isinstance(response, (list, tuple)) else [response]:
            if not parsers.is_pdf(item):
                continue
            for layout in self.layout(item, source):
                days = bulky_days("\n".join(line.text for line in layout.lines))
                if not days:
                    _LOGGER.warning("No bulky waste day read in %s", item.url)
                events.extend(days)
        return events
