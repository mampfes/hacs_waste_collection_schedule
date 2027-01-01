"""The calendar lists of ZALAISPA and of the providers that merged into it.

ZALAISPA's collection schedule page lists every settlement in one table: a cell
names the calendar ("Alsóújlak hulladékszállítási naptár 2026"), another links
its PDF. ZKN merged into ZALAISPA in 2026: its calendars of 2027 are only here,
those of 2026 only on zkn.hu, so :class:`MergedCalendarsRetriever` reads both.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.service import HuCalendarGrid as grid

_LOGGER = logging.getLogger(__name__)

CALENDARS_URL = (
    "https://www.zalaispa.hu/informaciok/telepulesi-hulladekok-szallitasi-rendje"
)
# "Alsóújlak hulladékszállítási naptár 2026"
_CALENDAR_NAME = re.compile(
    r"^(.+?)\s+hulladékszállítási\s+naptár\s+(20\d\d)\b", re.IGNORECASE
)
# Calendars without a month table: a street plan, only usable with a street.
_STREET_PLANS = {"zalaegerszeg"}

# {settlement name: {year: PDF URL}}
Calendars = Mapping[str, Mapping[int, str]]


def require_street(params: Mapping[str, Any]) -> None:
    """Ask for the street where the calendar gives the days by street only."""
    wanted = params.get("municipality")
    if lookups.normalize_loose(wanted) in _STREET_PLANS and not params.get("street"):
        raise SourceArgumentException(
            "street",
            f"The calendar of {wanted} gives the collection days street by "
            "street: enter your street as printed in its street list.",
        )


def listed_calendars(response: Any) -> Calendars:
    """The calendar PDFs of ZALAISPA's page: one table row per settlement and year."""
    found: dict[str, dict[int, str]] = {}
    for row in parsers.HtmlParser("table tr")(response):
        anchors = row.select("a[href]")
        name = next(
            (
                match
                for anchor in anchors
                if (match := _CALENDAR_NAME.search(anchor.get_text(" ", strip=True)))
            ),
            None,
        )
        pdf = next(
            (
                str(anchor["href"])
                for anchor in anchors
                if str(anchor["href"]).lower().split("?")[0].endswith(".pdf")
            ),
            None,
        )
        if name and pdf:
            url = urljoin(str(response.url), pdf)
            found.setdefault(name[1].strip(), {}).setdefault(int(name[2]), url)
    if not found:
        raise ValueError(f"no waste calendar linked on {response.url}")
    return found


class MergedCalendarsRetriever(retrievers.RetrieverFunc):
    """The settlement's calendar PDFs listed by several sites.

    ``sites`` are ``(index URL, reader)`` pairs, the reader returning the
    page's :data:`Calendars`; the first site listing a year wins. A site that
    cannot be reached or lists nothing, and a PDF that cannot be fetched, are
    left out as long as something else answers. Past years' calendars count only
    when every site was read: after a failure they would replace the dates
    already known with outdated ones.
    """

    def __init__(self, *sites: tuple[str, Callable[[Any], Calendars]]):
        self.sites = sites

    def __call__(self, source: Any) -> list[Any]:
        require_street(source.params)
        names: dict[str, str] = {}
        found: dict[str, dict[int, str]] = {}
        failure: Exception | None = None
        for index, read in self.sites:
            try:
                page = source.session.get(index, timeout=30)
                page.raise_for_status()
                listed = read(page)
            except Exception as error:
                _LOGGER.warning("No calendar list from %s: %s", index, error)
                failure = error
                continue
            for name, years in listed.items():
                known = names.setdefault(lookups.normalize_loose(name), name)
                for year, url in years.items():
                    found.setdefault(known, {}).setdefault(year, url)
        if failure:
            this_year = datetime.date.today().year
            found = {
                name: {year: url for year, url in years.items() if year >= this_year}
                for name, years in found.items()
            }
        try:
            urls = grid.current_calendars(found, source.params.get("municipality"))
        except (SourceArgumentException, ValueError):
            # The settlement may be on the list that could not be read.
            if failure:
                raise failure from None
            raise
        responses = []
        for url in urls:
            try:
                response = source.session.get(url, timeout=30)
                response.raise_for_status()
                if not response.content.startswith(b"%PDF"):
                    raise ValueError(f"{url} is not a PDF")
            except Exception as error:
                _LOGGER.warning("The calendar %s could not be fetched: %s", url, error)
                failure = error
                continue
            responses.append(response)
        if not responses and failure:
            raise failure
        return responses
