"""The SIDEC (Luxembourg) collection calendar.

The calendar on the SIDEC homepage reads one JSON file and names it in its
``data-collectes-src`` attribute, e.g. ``/collectes/2026.json``: ``{"year":
2026, "communes": {"Mersch": {"menager": ["2026-01-05", ...], "bio": [...],
...}}}``. The file can cover more than the year in its name: in January 2027 the
calendar still reads ``2026.json``, which holds the 2027 dates too. Each commune
maps every waste stream to its ISO dates, so :class:`SidecParser` only has to
pick the configured commune out of it. The commune names double as the list of
valid values.
"""

import datetime
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from requests import Response

from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import Lookup, Request

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

PAGE_URL = "https://sidec.lu/"

#: the previous website's commune values carried an id, ``"Mersch (2611)"``;
#: the name alone identifies the commune now, so old configurations keep working
_LEGACY_ID = re.compile(r"\s*\(\d+\)\s*$")


def _commune_name(commune: str | None) -> str:
    return _LEGACY_ID.sub("", commune or "").strip()


def _calendar_url(response: Response, **_: Any) -> str:
    calendar = BeautifulSoup(response.text, "html.parser").select_one(
        "[data-collectes-src]"
    )
    if calendar is None:
        raise ValueError(f"no collection calendar found on {PAGE_URL}")
    return urljoin(PAGE_URL, str(calendar["data-collectes-src"]))


class SidecParser(Parser["list[tuple[datetime.date, str]]"]):
    """``(date, stream)`` rows of the configured commune.

    A commune missing from the calendar is a configuration error and lists the
    valid communes.
    """

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        commune = (source.params.get("commune") if source else None) or ""
        name = _commune_name(commune)
        communes = response.json().get("communes", {})
        if name not in communes:
            raise SourceArgumentNotFoundWithSuggestions(
                "commune", commune, sorted(communes)
            )
        rows = [
            (datetime.date.fromisoformat(value), stream)
            for stream, dates in communes[name].items()
            if isinstance(dates, list)  # not e.g. "fournisseur": "mixte"
            for value in dates
        ]
        this_year = datetime.date.today().year
        if rows and max(rows)[0].year < this_year:
            raise ValueError(f"{response.url} has no {this_year} dates yet")
        return rows


#: the JSON file the homepage's calendar currently reads
retriever = Request(
    lambda calendar_url, **_: calendar_url,
    before=(Lookup(PAGE_URL, pick=_calendar_url),),
)
