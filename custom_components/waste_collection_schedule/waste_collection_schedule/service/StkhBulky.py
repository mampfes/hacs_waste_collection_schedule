"""The bulky waste notices of STKH Sopron és Térsége Nonprofit Kft. (Hungary).

A settlement's page links a "Lomtalanítási Tájékoztató – <settlement>, 2026" PDF
beside its calendars. It prints the day and the form of the collection in one
place, in carelessly varying punctuation::

    2026. július 27. - hétfő – közterületi (házhoz menő)
    2026. május 27. (szerda) – gyűjtőpontos
    2026. május 28. csütörtök (közterületi házhoz menő)

A day is given only where that place holds one date (or one range of days) and
nothing else. Where it differs by district or street the notice gives several, or
says so, and no day is given for the settlement. Then the district lists linked
beside it ("Sárvár körzetbeosztás 09.05.") are read for the entered ``street``:
Celldömölk, Csepreg, Kőszeg, Répcelak, Sárvár. A day is given where the street is
listed whole under one day only, and the lists name the very days of the notice.
Other documents beside it ("Fertőd – Tőzeggyármajor") are not read.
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
from waste_collection_schedule.service.HuBulkyStreets import listed_days
from waste_collection_schedule.service.HuCalendarGrid import (
    _Entry,
    _list_entries,
)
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


def district_links(response: Any, notices: list[str]) -> list[str]:
    """The district lists of the years of the notices."""
    years = {m[1] for url in notices if (m := _FILE_YEAR.search(url))}
    found = [str(a["href"]) for a in parsers.HtmlParser("a[href]")(response)]
    return list(
        dict.fromkeys(
            url
            for url in found
            if "omtalan" in url
            and "korzetbeosztas" in url
            and (year := _FILE_YEAR.search(url))
            and year[1] in years
        )
    )


def links(response: Any, *keys: Any, **params: Any) -> list[str]:
    """The calendars on a settlement's page, and its bulky waste notices."""
    notices = notice_links(response)
    if params.get("street"):  # the district lists say which streets have which day
        notices += district_links(response, notices)
    return stkh.calendar_links(response, *keys, **params) + notices


def is_notice(url: str) -> bool:
    return "omtalan" in url


def _is_notice_response(response: Any) -> bool:
    # The address asked for, so that a redirected notice is not read as a calendar.
    asked = getattr(getattr(response, "request", None), "url", None)
    return is_notice(str(asked or "")) or is_notice(str(response.url))


_FILE_YEAR = re.compile(r"-(20\d\d)\.pdf$", re.IGNORECASE)
_MONTH = "|".join(_MONTHS)
# "2026. október 2., 3.; november 7.": a month and the days after it.
_MONTH_OR_DAY = re.compile(rf"({_MONTH})|(?<!\d)(\d{{1,2}})(?!\d)", re.IGNORECASE)


def announced_days(text: str) -> set[datetime.date]:
    """Every day a notice's date section names."""
    found = _SECTION.search(" ".join(text.split()))
    year = re.search(r"(?<!\d)20\d\d(?!\d)", found[1]) if found else None
    if not found or not year:
        return set()
    days, month = set(), None
    for name, day in _MONTH_OR_DAY.findall(found[1].replace(year[0], " ")):
        if name:
            month = _MONTHS[name.lower()]
        elif month:
            days.add(datetime.date(int(year[0]), month, int(day)))
    return days


Blocks = list[tuple[frozenset[datetime.date], list[_Entry]]]

# A list of one day: "SÁRVÁR KÖRZETBEOSZTÁS / 2026. SZEPTEMBER 5."
_ONE_DAY = re.compile(
    rf"KÖRZETBEOSZTÁS\s+(20\d\d)\.\s*({_MONTH})\s+(\d\d?)\.", re.IGNORECASE
)
_TITLE_LINE = re.compile(rf"KÖRZETBEOSZTÁS|20\d\d\.\s*(?:{_MONTH})", re.IGNORECASE)
# A column's day: "1-es körzet 2026.10.03".
_LEGEND = re.compile(r"(\d)-(?:es|as|os) körzet\s+(20\d\d)\.(\d\d)\.(\d\d)")
_COLUMN = re.compile(r"(\d)\.\s*KÖRZET")
# A day heading its streets: "Október 2.", "május 11:", "időpontja: 2026.07.27."
_HEAD = re.compile(
    rf"(?:időpontja:\s*20\d\d\.(?P<m>\d\d)\.(?P<d>\d\d)\.?"
    rf"|(?<!\w)(?P<month>{_MONTH})\s+(?P<day>\d\d?)\s*[.:])",
    re.IGNORECASE,
)


def _entries(items: list[str]) -> list[_Entry]:
    found: list[_Entry] = []
    for item in items:
        if not item.strip(" .,"):
            continue
        # A warning after the remark: "... (Celli városrész) Választó a ...!!!".
        item = re.sub(r"(?<=\))[^()]*!+$", "", item)
        item = item.replace("+", "\n")  # "Petőfi Sándor u +LAKÓTELEP"
        entries = _list_entries([item], frozenset(), separator="\n")
        if entries is None:
            raise ValueError(f"unreadable street: {item!r}")
        found.extend(entries)
    return found


def _by_columns(lines: list[Any], legend: dict[int, datetime.date]) -> Blocks:
    """The streets under "1.KÖRZET", "2.KÖRZET"..., each by the nearest head."""
    heads = {int(m[1]): line.x for line in lines if (m := _COLUMN.fullmatch(line.text))}
    if sorted(heads) != sorted(legend):
        raise ValueError("the columns and their days do not match")
    top = min(line.y for line in lines if _COLUMN.fullmatch(line.text))
    # (The legend stands right of the last column.)
    edge = max(heads.values()) + (max(heads.values()) - min(heads.values())) / 4
    columns: dict[int, list[str]] = {number: [] for number in heads}
    for line in lines:
        if line.y < top - 2 and line.x < edge:
            number = min(heads, key=lambda n: abs(heads[n] - line.x))
            columns[number].append(line.text)
    return [(frozenset({legend[n]}), _entries(columns[n])) for n in sorted(columns)]


def _by_heads(text: str, year: int) -> Blocks:
    """The streets after each day that heads them."""
    text = re.split(r"A lom hulladékokat|A változtatás jogát", text)[0]
    # "Tó köz (Avar utcáról nyílik)": where it is, not a part of it.
    text = re.sub(r"\([^()]*nyílik[^()]*\)", "", text)
    # "Kőszegfalva (Erdészház u., Vasút u.)": the streets of a part of the town.
    text = re.sub(r"[^\W\d]+falva\s*\(([^()]*,[^()]*)\)", r"\1", text)
    heads = list(_HEAD.finditer(text))
    blocks: Blocks = []
    for index, head in enumerate(heads):
        until = heads[index + 1].start() if index + 1 < len(heads) else len(text)
        body = re.sub(r"(?m)^.*\d\.\s*körzet.*$", "", text[head.end() : until])
        month = int(head["m"]) if head["m"] else _MONTHS[head["month"].lower()]
        day = datetime.date(year, month, int(head["d"] or head["day"]))
        if head["m"]:  # a street per line
            items = body.split("\n")
        else:  # a comma separated paragraph
            # "Széchenyi és Bartók Béla köz": two lanes.
            body = re.sub(r"(\w+)\s+és\s+([^,]+?\s+köz)\b", r"\1 köz, \2", body)
            body = re.sub(r"\butcák\b|\bvalamint\b|\s+és\s+", ",", body)
            items = [" ".join(body.split())]
        entries: list[_Entry] = []
        for item in items:
            if not item.strip(" .,"):
                continue
            found = _list_entries([item], frozenset())
            if found is None:
                raise ValueError(f"unreadable streets: {item!r}")
            entries.extend(found)
        blocks.append((frozenset({day}), entries))
    return blocks


def district_blocks(text: str, lines: list[Any], year: int) -> Blocks:
    """One district list as (day, streets) pairs; ``year`` is its notice's."""
    flat = " ".join(text.split())
    legend = {
        int(m[1]): datetime.date(int(m[2]), int(m[3]), int(m[4]))
        for m in _LEGEND.finditer(flat)
    }
    if legend:
        return _by_columns(lines, legend)
    printed = re.search(r"(20\d\d)\.\s*évi|LOMTALANÍTÁS\s+(20\d\d)", flat)
    if printed and int(printed[1] or printed[2]) != year:
        raise ValueError("a district list of another year")
    if one := _ONE_DAY.search(flat):
        day = datetime.date(int(one[1]), _MONTHS[one[2].lower()], int(one[3]))
        streets = [x.text for x in lines if not _TITLE_LINE.search(x.text)]
        return [(frozenset({day}), _entries(streets))]
    return _by_heads(text, year)


def street_day(
    blocks: Blocks, days: set[datetime.date], street: str
) -> IcsEvent | None:
    """The street's day, where the lists name the very days of the notice."""
    if not days or {day for found, _streets in blocks for day in found} != days:
        return None
    found = listed_days(blocks, street)
    if found is None or len(found) != 1:
        return None
    return IcsEvent(next(iter(found)), BULKY, None, None)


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
        self.layout = parsers.PdfWordLayoutParser()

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
        lists = [item for item in notices if "korzetbeosztas" in str(item.url)]
        announced: set[datetime.date] = set()
        for item in notices:
            if item in lists:
                continue
            try:
                text = self.text(item, source)
                day = bulky_day(text)
                if day is None:
                    announced |= announced_days(text)
            except Exception as error:  # a broken PDF raises any of many
                _LOGGER.warning("No bulky waste day read in %s: %s", item.url, error)
                continue
            if day:
                days.setdefault(day.date.year, set()).add(day)
        params = source.params if source is not None else {}
        street = str(params.get("street") or "")
        for year in sorted({day.year for day in announced}) if street else ():
            if year in days:
                continue
            wanted = {day for day in announced if day.year == year}
            try:
                blocks = [
                    block
                    for item in lists
                    if str(item.url).lower().endswith(f"-{year}.pdf")
                    for block in district_blocks(
                        self.text(item, source),
                        self.layout(item, source)[0].lines,
                        year,
                    )
                ]
                day = street_day(blocks, wanted, street)
            except Exception as error:
                _LOGGER.warning("No district of %s read: %s", year, error)
                continue
            if day:
                days[year] = {day}
        for year, found in sorted(days.items()):
            if len({event.date for event in found}) > 1:
                _LOGGER.warning("The bulky waste notices of %s disagree", year)
                continue
            events.append(sorted(found, key=str)[0])
        return events
