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
"Szőlőskislak"), or for a ``street`` that the districts' street list, a PDF
beside the list (Balatonkeresztúr, -boglár, -fenyves, -lelle), puts in one of the
rows for certain.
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
from waste_collection_schedule.service.HuBulkyStreets import spelled_out
from waste_collection_schedule.service.HuCalendarGrid import (
    _bare_name,
    _entry,
    _lookup_street,
)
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

# "Balatonboglár lomtalanítás körzetek és térkép - 2026", and its download.
_ZONES_TITLE = re.compile(r"(.+?)\s+lomtalanítás\s+körzetek\D*(20\d\d)", re.IGNORECASE)
_ZONES_URL = re.compile(r"-lomtalanitas-korzetek")
# "12. Ady Endre u. II.", a row of the table of the streets and their districts.
_ZONE = r"(?:I{1,3}|K|Ny)\."
_ZONE_ROW = re.compile(
    rf"(?<![\w.-])(\d{{1,3}})\.\s+(.+?)\s+({_ZONE}(?:\s*-\s*{_ZONE})?)"
    r"(?=\s+\d{1,3}\.\s|\s+Lomtalanítási|\s*$)"
)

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


def street_zone(text: str, street: str) -> str | None:
    """The district of a street by a town's table ("II", "K", "Ny").

    None where the table does not tell it for certain. Raises ValueError for a
    table of which not every numbered row is read.
    """
    found = _ZONE_ROW.findall(" ".join(text.split()))
    numbers = sorted(int(number) for number, _name, _zone in found)
    if not found or numbers != list(range(1, len(found) + 1)):
        raise ValueError("rows of the district table are missing")
    zones = list(dict.fromkeys(zone for _number, _name, zone in found))
    entries = []
    for _number, name, zone in found:
        name = spelled_out(name, street)
        # (Both districts: a part of the street is in each.)
        entry = _entry(name, frozenset({zones.index(zone)}))
        if entry is None:
            raise ValueError(f"unreadable street: {name!r}")
        entries.append(entry)
    _listed, _name, entry, _needs = _lookup_street(
        entries, _bare_name(entries, street), None
    )
    if entry is None or len(entry.days) != 1:
        return None
    zone = zones[next(iter(entry.days))]
    return zone.rstrip(".") if zone.count(".") == 1 else None


def _in_zone(words: list[str], zone: str) -> bool:
    """Whether a row of the day list is the one of a district."""
    if zone in ("K", "Ny"):  # "Nagyároktól Keletre", "... Nyugatra"
        return ("keletre" if zone == "K" else "nyugatra") in words
    return zone.lower() in words and bool({"es", "as"} & set(words))


def bulky_day(
    text: str, municipality: str, district: str = "", zone: str | None = None
) -> IcsEvent | None:
    """The day at this address, None when the list does not tell it for certain.

    Raises ValueError for a list that is not understood.
    """
    wanted = _words(municipality)
    rows = [row for row in _rows(text) if row[0][: len(wanted)] == wanted]
    if not wanted or not rows:
        return None
    if len(rows) > 1 or rows[0][0] != wanted:
        # By district: every part of the entered one must be in some row.
        found: list[tuple[list[str], datetime.date, str]] = []
        for part in map(_words, district.split(",")):
            named = [row for row in rows if part and set(part) <= set(row[0])]
            if part == wanted or not named:
                found = []
                break
            found += named
        # The district of the street, by the town's table.
        own = [row for row in rows if zone and _in_zone(row[0], zone)]
        if len(own) == 1:
            if found and {row[1] for row in found} != {own[0][1]}:
                return None  # the street and the district disagree
            found = own
        if not found:
            return None
        rows = found
    if len({(day, note) for _name, day, note in rows}) != 1:
        return None
    _name, day, note = rows[0]
    return IcsEvent(day, BULKY, None, note)


def list_links(response: Any, *_keys: Any, **params: Any) -> dict[str, int]:
    """The lists of this year and later (else the latest), and the year of each.

    The year is told by the title; a town's district table does not print its own.
    """
    if response is None:  # the page did not answer
        return {}
    found: dict[str, int] = {}
    zones: dict[str, int] = {}
    wanted = _words(str(params.get("municipality") or ""))
    for title in parsers.HtmlParser(".package-title a")(response):
        said = title.get_text(" ", strip=True)
        year = _LINK_TITLE.search(said)
        # The district table of the household's town, asked for with a street.
        table = _ZONES_TITLE.match(said)
        if table and not (params.get("street") and _words(table[1]) == wanted):
            table = None
        if not year and not table:
            continue
        for parent in title.parents:
            links = parent.select("[data-downloadurl]")
            if not links:
                continue
            if len(links) == 1:  # more belong to other documents
                # The "refresh" token is not needed to download.
                url = re.sub(r"&refresh=[^&]*", "", str(links[0]["data-downloadurl"]))
                if table:
                    if _ZONES_URL.search(url):
                        zones[urljoin(_PAGE, url)] = int(table[2])
                elif year and "lomtalanit" in url:  # not a calendar
                    found[urljoin(_PAGE, url)] = int(year[1])
            break
    if not found:
        _LOGGER.warning("No bulky waste day list linked on %s", _PAGE)
        return {}
    first = min(datetime.date.today().year, max(found.values()))
    lists = {url: year for url, year in found.items() if year >= first}
    # (A table of another year than the days' may have other districts.)
    return lists | {u: year for u, year in zones.items() if year in lists.values()}


_DOWNLOAD = retrievers.Request(lambda url, *_, **__: url, optional=True)


def _download(source: BaseSource, target: tuple[str, int], _links: Any) -> Any:
    """One document, with the year its title on the page says."""
    url, year = target
    response = _DOWNLOAD(source, url)
    if response is not None:
        response.bulky_year = year
    return response


# The list, fetched beside the calendars; it only adds to them.
LIST = retrievers.FanOutRetriever(
    prepare=retrievers.Lookup(_PAGE, pick=list_links, optional=True),
    targets=lambda source, links: list(links.items()),
    fetch=_download,
)


def _address(response: Any) -> str:
    asked = getattr(getattr(response, "request", None), "url", None)
    return f"{asked} {response.url}"


def _is_list(response: Any) -> bool:
    return "lomtalanit" in _address(response)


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
        street = str(params.get("street") or "")
        tables = [x for x in lists if _ZONES_URL.search(_address(x))]
        # The districts can change from year to year, so each list has its own table.
        zones: dict[int | None, set[str | None]] = {}
        for item in tables:
            try:
                zone = street_zone(self.text(item, source), street)
                zones.setdefault(item.bulky_year, set()).add(zone)
            except Exception as error:  # a broken PDF raises any of many
                _LOGGER.warning("The table %s could not be read: %s", item.url, error)
        for item in lists:
            if item in tables:
                continue
            named = zones.get(getattr(item, "bulky_year", None), set())
            try:
                day = bulky_day(
                    self.text(item, source),
                    str(params.get("municipality") or ""),
                    str(params.get("district") or ""),
                    next(iter(named)) if len(named) == 1 else None,
                )
            except Exception as error:  # a broken PDF raises any of many
                _LOGGER.warning("No bulky waste day read in %s: %s", item.url, error)
                continue
            if day:
                events.append(day)
        return events
