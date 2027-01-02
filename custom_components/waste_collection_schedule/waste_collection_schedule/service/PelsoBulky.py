"""The bulky waste day list of PELSO-KOM Nonprofit Kft. (Hungary).

https://pelsokom.hu/lomtalanitas/ offers "Lomtalanítási időpontok - 2026. év", a
PDF titled "2026. ÉVI LOMTALANÍTÁSI IDŐPONTOK" with a row per settlement::

    1. Andocs március 25.
    10. B.szemes (A település teljes területén!) május 17.
    28. Kőröshegy szállítás napja 2026.10.31
    Balatonfenyves Nagyároktól Keletre és Imremajor szeptember 13.
    Balatonfenyves Nagyároktól Nyugatra szeptember 20.

The day is the one to put the waste out. A settlement with a row per district has
a day only for a ``district`` that one row alone names ("Imremajor",
"Szőlőskislak"). The street lists of the districts beside the list are not read.
"""

from __future__ import annotations

import datetime
import logging
import re
import unicodedata
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_PAGE = "https://pelsokom.hu/lomtalanitas/"
_LINK_TITLE = re.compile(r"Lomtalanítási\s+időpontok\D*(20\d\d)", re.IGNORECASE)
_TITLE = re.compile(r"(20\d\d)\.\s*ÉVI\s+LOMTALANÍTÁSI\s+IDŐPONTOK", re.IGNORECASE)
_HEADER = re.compile(r"No\s+Település\s+Lom\s+hulladék\s+kihelyezés\s+időpontja")
# The end of a row: "március 25." or "szállítás napja 2026.10.31".
_DATE = re.compile(
    rf"(?P<name>(?i:{'|'.join(MONTHS)}))\s+(?P<day>\d{{1,2}})\."
    r"|(?P<carried>szállítás\s+napja\s+)?"
    r"(?P<year>20\d\d)\.(?P<month>\d\d)\.(?P<date>\d\d)\.?"
)
_ROW_NUMBER = re.compile(r"(?<!\S)\d{1,2}\.(?!\S)")

PUT_OUT = "Kihelyezés napja"
CARRIED = "Szállítás napja"


def _words(name: str) -> list[str]:
    """The words of a settlement's name, without accents and case."""
    name = re.sub(r"\([^)]*\)", " ", name)
    name = re.sub(r"\bB\.\s*(?=\w)", "Balaton", name)  # "B.szemes"
    letters = unicodedata.normalize("NFKD", name.casefold())
    return re.findall(
        r"\w+", "".join(c for c in letters if not unicodedata.combining(c))
    )


def _rows(text: str) -> list[tuple[list[str], datetime.date, str]]:
    """(words of the name, day, description) of each row of the list."""
    text = " ".join(text.split())
    title = _TITLE.search(text)
    if not title:
        raise ValueError("no title of the bulky waste list")
    year = int(title[1])
    text = _TITLE.sub(" ", _HEADER.sub(" ", text))
    rows = []
    end = 0
    for match in _DATE.finditer(text):
        name = _words(_ROW_NUMBER.sub(" ", text[end : match.start()]))
        end = match.end()
        if match["year"]:
            if int(match["year"]) != year:
                raise ValueError(f"{match[0]!r} in the list of {year}")
            month, day = int(match["month"]), int(match["date"])
        else:
            month, day = MONTHS[match["name"].lower()], int(match["day"])
        note = CARRIED if match["carried"] else PUT_OUT
        rows.append((name, datetime.date(year, month, day), note))
    if not rows:
        raise ValueError("no row read in the bulky waste list")
    return rows


def bulky_day(text: str, municipality: str, district: str = "") -> IcsEvent | None:
    """The day at this address, None when the list does not tell it for certain.

    Raises ValueError for a list that is not understood.
    """
    wanted = _words(municipality)
    rows = [row for row in _rows(text) if row[0][: len(wanted)] == wanted]
    if not wanted or not rows:
        return None
    if len(rows) > 1 or rows[0][0] != wanted:
        # By district: every part of the entered one must be in some row.
        found = []
        for part in map(_words, district.split(",")):
            named = [row for row in rows if part and set(part) <= set(row[0])]
            if part == wanted or not named:
                return None
            found += named
        rows = found
    if len({(day, note) for _name, day, note in rows}) != 1:
        return None
    _name, day, note = rows[0]
    return IcsEvent(day, BULKY, None, note)


def list_links(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The lists of this year and later (else the latest), told by their title."""
    if response is None:  # the page did not answer
        return []
    found: dict[str, int] = {}
    for title in parsers.HtmlParser(".package-title a")(response):
        year = _LINK_TITLE.search(title.get_text(" ", strip=True))
        if not year:
            continue
        for parent in title.parents:
            links = parent.select("[data-downloadurl]")
            if not links:
                continue
            if len(links) == 1:  # more belong to other documents
                # The "refresh" token is not needed to download.
                url = re.sub(r"&refresh=[^&]*", "", str(links[0]["data-downloadurl"]))
                if "lomtalanit" in url:  # what tells the list from a calendar
                    found[urljoin(_PAGE, url)] = int(year[1])
            break
    if not found:
        _LOGGER.warning("No bulky waste day list linked on %s", _PAGE)
        return []
    first = min(datetime.date.today().year, max(found.values()))
    return [url for url, year in found.items() if year >= first]


# The list, fetched beside the calendars; it only adds to them.
LIST = retrievers.FanOutRetriever(
    prepare=retrievers.Lookup(_PAGE, pick=list_links, optional=True),
    targets=lambda source, links: links,
    fetch=retrievers.Request(lambda url, *_, **__: url, optional=True),
)


def _is_list(response: Any) -> bool:
    asked = getattr(getattr(response, "request", None), "url", None)
    return "lomtalanit" in f"{asked} {response.url}"


class WithBulkyList(Parser["list[IcsEvent]"]):
    """The calendars read by ``parser``, and the days of the lists among them."""

    def __init__(self, parser: Parser[list[IcsEvent]]) -> None:
        self.parser = parser
        self.text = parsers.PdfTextParser()

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        lists = [item for item in response if _is_list(item)]
        events = list(
            self.parser([item for item in response if item not in lists], source)
        )
        if not events:
            return events  # the list alone is no schedule
        params = source.params if source is not None else {}
        for item in lists:
            try:
                day = bulky_day(
                    self.text(item, source),
                    str(params.get("municipality") or ""),
                    str(params.get("district") or ""),
                )
            except Exception as error:  # a broken PDF raises any of many
                _LOGGER.warning("No bulky waste day read in %s: %s", item.url, error)
                continue
            if day:
                events.append(day)
        return events
