"""Bulky waste days that a Hungarian provider publishes apart from its calendars.

**NHSZ Szolnok** has a page per settlement, linked from the settlement's menu
(``/<settlement>/hulladekgazdalkodas/lomtalanitas/``). Where the day is common,
it stands under "LOMTALANÍTÁS IDŐPONTJA"::

    Tavaszi lomtalanítás: 2026. április 18. (szombat)
    Őszi lomtalanítás: 2026. október 17. (szombat)

A page without that block (collection on request), and one whose two days are
close to each other (parts of the settlement, which the page does not name),
give nothing.

**SZOVA**'s bulky waste page links a PDF of Szombathely's streets by day
("Közterületi lomtalanítás helyszínei"): a day with its weekday, and the streets
after it separated by ";" or ",". Only a street listed under one day has one;
where the entry names house numbers ("Bartók Béla körút 33. 38. és 40.
társasházak") the ``house_number`` must be one of them. The streets with
collection points or collection on request have no day.

**MOHU BUDAPEST** has a page a year about its settlements around Budapest,
linked from the home page. A day for a whole settlement reads "Pusztazámor
Község területén a soron következő évi rendes („kipakolós”) lomtalanítás
időpontja: 2026. május 20. (szerda)". A day for a part of one is not used.

All of them only add to the calendars: a page or list that cannot be read is
logged and left out.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuBulkyDays import BULKY
from waste_collection_schedule.service.HuWasteCalendar import MONTHS
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
# "2026. április 18.", "2026.09.19.", "2026.06.05".
_DATE = (
    r"(20\d\d)\s*\.\s*(?:(\d\d)\s*\.\s*(\d\d)(?!\d)"
    rf"|((?i:{'|'.join(MONTHS)}))\s+(\d{{1,2}})(?!\d))\.?"
)
_DAY = re.compile(rf"{_DATE}(?:\s*\(?\s*((?i:{'|'.join(_WEEKDAYS)}))\b\s*\)?)?")


def _day(match: re.Match[str]) -> datetime.date:
    """The date of a ``_DAY`` match; a printed weekday must fit it."""
    year, number, day, name, named_day, weekday = match.groups()
    when = datetime.date(
        int(year),
        int(number or MONTHS[name.lower()]),
        int(day or named_day),
    )
    if weekday and _WEEKDAYS.index(weekday.lower()) != when.weekday():
        raise ValueError(f"{when} is printed as {weekday}")
    return when


def _event(when: datetime.date) -> IcsEvent:
    return IcsEvent(when, BULKY, None, None)


def _links(response: Any) -> list[tuple[str, str]]:
    """(absolute address, text) of the page's links."""
    return [
        (urljoin(str(response.url), str(a["href"])), a.get_text(" ", strip=True))
        for a in parsers.HtmlParser("a[href]")(response)
    ]


def _the_link(response: Any, pattern: str, what: str) -> str | None:
    """The one address of the page that matches, ``None`` without exactly one."""
    if response is None:  # the page did not answer
        return None
    try:
        found = {
            url
            for url, _text in _links(response)
            if re.search(pattern, url, re.IGNORECASE)
        }
    except Exception as error:  # an odd page must not lose the calendars
        _LOGGER.warning("No %s read on %s: %s", what, response.url, error)
        return None
    if len(found) != 1:
        _LOGGER.warning("No single %s linked on %s", what, response.url)
        return None
    return found.pop()


def _asked(response: Any) -> str:
    # The address asked for too, so that a redirected page is still told apart.
    asked = getattr(getattr(response, "request", None), "url", None)
    return f"{asked or ''} {response.url}"


class WithBulkyPages(Parser["list[IcsEvent]"]):
    """The calendars read by ``parser``, and the days of the responses among them.

    ``is_bulky`` tells the other responses from the calendars by their address,
    ``days`` reads one of them with the source's parameters.
    """

    def __init__(
        self,
        parser: Parser[list[IcsEvent]],
        is_bulky: Callable[[str], bool],
        days: Callable[..., list[IcsEvent]],
    ) -> None:
        self.parser = parser
        self.is_bulky = is_bulky
        self.days = days

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        others = [item for item in responses if self.is_bulky(_asked(item))]
        events = list(
            self.parser([item for item in responses if item not in others], source)
        )
        if not events:
            return events  # a bulky waste day alone is no schedule
        params = source.params if source is not None else {}
        for item in others:
            try:
                events.extend(self.days(item, **params))
            except Exception as error:  # a broken document raises any of many
                _LOGGER.warning("No bulky waste day read in %s: %s", item.url, error)
        return events


# --- NHSZ Szolnok ----------------------------------------------------------

_NHSZ_PAGE = r"/hulladekgazdalkodas/lomtalanitas/?$"
_NHSZ_BLOCK = re.compile(
    r"LOMTALANÍTÁS\s+IDŐPONTJA:?(.*?)Tájékoztatjuk", re.IGNORECASE | re.DOTALL
)
_NHSZ_ITEM = re.compile(
    rf"\s*(?:(?:Tavaszi|Őszi)\s+lomtalanítás\s*:\s*)?{_DAY.pattern}\s*", re.IGNORECASE
)
# Two days closer than this are rounds of parts of the settlement, not named.
_NHSZ_APART = datetime.timedelta(days=60)


def nhsz_page_link(response: Any, municipality: Any) -> list[str]:
    """The bulky waste page in the settlement's menu (none for Szolnok)."""
    if lookups.normalize_loose(municipality or "") == "szolnok":
        return []
    url = _the_link(response, _NHSZ_PAGE, "bulky waste page")
    return [url] if url else []


def is_nhsz_page(url: str) -> bool:
    return "/lomtalanitas" in url


def nhsz_days(response: Any, **params: Any) -> list[IcsEvent]:
    """The common days of a settlement's page."""
    text = " ".join(
        parsers.HtmlParser("div.entry-content")(response)[0].get_text(" ").split()
    )
    block = _NHSZ_BLOCK.search(text)
    if not block:
        return []
    # "Lomtalanítás – Zagyvarékas": a page that names a settlement must be ours.
    title = parsers.HtmlParser("h1.entry-title")(response)[0].get_text(" ", strip=True)
    named = re.split(r"\s[–-]\s", title)[1:]
    town = lookups.normalize_loose(params.get("municipality") or "")
    if named and lookups.normalize_loose(named[-1]) != town:
        raise ValueError(f"the page is {title!r}")
    printed, days, end = block[1].strip(), [], 0
    while end < len(printed):
        item = _NHSZ_ITEM.match(printed, end)
        if not item:
            raise ValueError(f"unreadable days: {printed!r}")
        days.append(_day(_DAY.search(item[0])))  # type: ignore[arg-type]
        end = item.end()
    if not 1 <= len(days) <= 2 or (
        len(days) == 2 and abs(days[1] - days[0]) < _NHSZ_APART
    ):
        return []
    return [_event(day) for day in days]


# --- SZOVA ------------------------------------------------------------------

_SZOVA_PAGE = r"/Szolgaltatasaink/Lomtalanitas\d*\.html$"
_SZOVA_LIST = r"lomtalanit[^/]*\.pdf$"
_SZOVA_BLOCK = re.compile(
    r"Közterületi\s+lomtalanítás\s+helyszínei(.*?)Gyűjtőpontos\s+lomtalanítás",
    re.DOTALL,
)
_SZOVA_NUMBERS = re.compile(
    r"(?P<street>.+?)\s+(?P<numbers>(?:\d+\.\s*(?:és\s+)?)+)társasházak"
)


def _wants_szova(*_keys: Any, **params: Any) -> bool:
    town = lookups.normalize_loose(params.get("municipality") or "")
    return town == "szombathely" and bool(params.get("street"))


def _szova_page_link(response: Any, *_keys: Any, **_params: Any) -> str | None:
    """The bulky waste page in the home page's menu."""
    return _the_link(response, _SZOVA_PAGE, "bulky waste page")


def _szova_list_link(response: Any, *_keys: Any, **_params: Any) -> str | None:
    return _the_link(response, _SZOVA_LIST, "list of bulky waste days")


# Szombathely's list, fetched through the bulky waste page; it only adds.
SZOVA_LIST = retrievers.FanOutRetriever(
    prepare=retrievers.Chain(
        retrievers.Lookup(
            "https://szova.hu/",
            when=_wants_szova,
            optional=True,
            pick=_szova_page_link,
        ),
        retrievers.Lookup(
            lambda url, **_: url,
            when=lambda url, **_: bool(url),
            optional=True,
            pick=_szova_list_link,
        ),
    ),
    targets=lambda source, found: [found[1]] if found[1] else [],
    fetch=retrievers.Request(lambda url, *_, **__: url, optional=True),
)


def is_szova_list(url: str) -> bool:
    return re.search(r"lomtalanit[^/ ]*\.pdf", url, re.IGNORECASE) is not None


def _street_key(name: object) -> str:
    name = re.sub(r"(?<!\w)u\.(?!\w)", "utca", str(name))
    name = re.sub(r"(?<!\w)krt\.(?!\w)", "körút", name)
    return lookups.normalize_loose(name)


def szova_rows(text: str) -> list[tuple[datetime.date, str, set[str] | None]]:
    """(day, street, house numbers) of the streets with a day."""
    block = _SZOVA_BLOCK.search(text)
    if not block:
        raise ValueError("no list of the streets by day")
    body = " ".join(block[1].split())
    days = list(_DAY.finditer(body))
    if not days or body[: days[0].start()].strip():
        raise ValueError("the list does not start with a day")
    rows: list[tuple[datetime.date, str, set[str] | None]] = []
    for match, following in zip(days, [*days[1:], None], strict=True):
        if not match[6]:
            raise ValueError(f"no weekday after {match[0]!r}")
        when = _day(match)
        names = body[match.end() : following.start() if following else len(body)]
        for entry in filter(None, (part.strip() for part in re.split("[;,]", names))):
            numbered = _SZOVA_NUMBERS.fullmatch(entry)
            if numbered:
                numbers = set(re.findall(r"\d+", numbered["numbers"]))
                rows.append((when, numbered["street"], numbers))
            elif "társasház" in entry or re.search(r"\d\.?$", entry):
                raise ValueError(f"unreadable entry: {entry!r}")
            else:
                rows.append((when, entry, None))
    return rows


def szova_day(text: str, street: object, house_number: object = None) -> list[IcsEvent]:
    """The day of the street, empty unless the list tells it for certain."""
    wanted = _street_key(street)
    number = re.sub(r"[\s.]+$", "", str(house_number or "")).strip()
    rows = [row for row in szova_rows(text) if _street_key(row[1]) == wanted]
    days = {day for day, _street, numbers in rows if not numbers or number in numbers}
    return [_event(days.pop())] if len(days) == 1 else []


def szova_days(response: Any, **params: Any) -> list[IcsEvent]:
    return szova_day(
        parsers.PdfTextParser()(response),
        params.get("street"),
        params.get("house_number"),
    )


# --- MOHU BUDAPEST, the settlements around Budapest -------------------------

_MOHU_PAGE = re.compile(r"lakossagi-lomtalanitas-(20\d\d)-agglomeracio")


def _mohu_page_link(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The pages of this year and later linked on the home page, else the latest."""
    if response is None:
        return []
    try:
        found = {
            url: int(match[1])
            for url, _text in _links(response)
            if (match := _MOHU_PAGE.search(url))
        }
    except Exception as error:  # an odd page must not lose the calendars
        _LOGGER.warning("No bulky waste page read on %s: %s", response.url, error)
        return []
    if not found:
        _LOGGER.warning("No bulky waste page linked on %s", response.url)
        return []
    first = min(datetime.date.today().year, max(found.values()))
    return [url for url, year in found.items() if year >= first]


# The page, fetched beside the calendars; it only adds to them.
MOHU_PAGE = retrievers.FanOutRetriever(
    prepare=retrievers.Lookup(
        "https://mohubudapest.hu/", optional=True, pick=_mohu_page_link
    ),
    targets=lambda source, links: links,
    fetch=retrievers.Request(lambda url, *_, **__: url, optional=True),
)


def is_mohu_page(url: str) -> bool:
    return _MOHU_PAGE.search(url) is not None


def mohu_day(text: str, settlement: str, year: int) -> list[IcsEvent]:
    """The day of the whole settlement in the page of ``year``."""
    pattern = (
        rf"(?<![\w-]){re.escape(settlement)}\s+(?:Község|Nagyközség|Város)\s+"
        r"területén\s+a\s+soron\s+következő\s+(?:évi\s+)?(?:rendes\s+)?"
        r"\(\s*„\s*kipakolós\s*”\s*\)\s*lomtalanítás\s+időpontja\s*:\s*"
        rf"{_DAY.pattern}"
    )
    days = set()
    for match in re.finditer(pattern, " ".join(text.split())):
        days.add(_day(_DAY.search(match[0])))  # type: ignore[arg-type]
    if any(day.year != year for day in days):
        raise ValueError(f"a day of another year in the page of {year}")
    return [_event(days.pop())] if len(days) == 1 else []


def mohu_days(names: dict[str, str]) -> Callable[..., list[IcsEvent]]:
    """``days`` for :class:`WithBulkyPages`; ``names`` are the settlements."""

    def days(response: Any, **params: Any) -> list[IcsEvent]:
        settlement = lookups.resolve(
            {name: name for name in names},
            params.get("municipality"),
            argument="municipality",
            normalize=lookups.normalize_loose,
        )
        url = _MOHU_PAGE.search(_asked(response))
        if not url:
            return []
        page = parsers.HtmlParser("body")(response)[0].get_text(" ")
        return mohu_day(page, settlement, int(url[1]))

    return days
