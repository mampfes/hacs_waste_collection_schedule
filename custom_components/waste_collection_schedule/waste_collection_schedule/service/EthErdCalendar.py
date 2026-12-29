"""EthErdCalendar retrieval and parsing, using the pipeline HTTP session."""

import datetime
import logging
import re
from typing import Any

from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

CITY_SLUG_MAP = {
    "érd": "erd",
    "diósd": "diosd",
    "sóskút": "soskut",
    "tárnok": "tarnok",
    "ráckeresztúr": "rackeresztur",
}
HTML_BASE_URL = "https://www.eth-erd.hu/storage/uploads/{slug}.html"
# ".../erdzoldhulladek/2026/telepveglegesfinalerd20265.js"
_YEAR_IN_URL = re.compile(r"/(20\d\d)/(telepvegleges[a-z]+)\1\d*\.js$")
_LOGGER = logging.getLogger(__name__)


def _parse_date(date_str: str) -> datetime.date | None:
    """Parse date strings in format 'YYYY-M-D' (no zero-padding)."""
    try:
        parts = date_str.split("-")
        return datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, IndexError):
        return None


class _CalendarClient:
    _session: Any

    def __init__(self, city: str, street: str = "") -> None:
        self._city = city
        self._street = street

    def retrieve(self) -> Any:
        session = self._session
        city_slug = CITY_SLUG_MAP.get(self._city.lower())
        if city_slug is None:
            raise SourceArgumentNotFoundWithSuggestions(
                "city", self._city, list(CITY_SLUG_MAP.keys())
            )
        html_url = HTML_BASE_URL.format(slug=city_slug)
        r = session.get(html_url, timeout=30)
        r.raise_for_status()
        cdn_scripts = re.findall(
            'src="(https://cdn\\.jsdelivr\\.net/gh/[^"]+telepvegleges[^"]+\\.js)"',
            r.text,
        )
        if not cdn_scripts:
            raise SourceArgumentNotFound(
                "city",
                self._city,
                "Could not find the schedule data URL on the provider page.",
            )
        telepvegleges_url = cdn_scripts[0]
        r2 = session.get(telepvegleges_url, timeout=60)
        r2.raise_for_status()
        responses = [r2]
        following = self._next_year(telepvegleges_url)
        if following is not None:
            responses.append(following)
        return responses

    def _next_year(self, url: str) -> Any:
        """The next year's data, before the provider's page links it.

        Its files are published beside the current ones some weeks earlier
        (".../2026/telepveglegesfinaltarnok2026.js",
        ".../2027/telepveglegesfinaltarnok20272.js": a corrected file gets a
        further digit). Asked for from December on, and as long as the page
        stays on a past year.
        """
        found = _YEAR_IN_URL.search(url)
        if found is None:
            return None
        year = int(found[1]) + 1
        if (datetime.date.today() + datetime.timedelta(days=31)).year < year:
            return None
        base = f"{url[: found.start()]}/{year}/{found[2]}{year}"
        for revision in ("5", "4", "3", "2", ""):
            response = self._session.get(f"{base}{revision}.js", timeout=60)
            if response.status_code == 200:
                return response
        return None

    def parse(self, responses):
        # The page's own year decides whether the street is known; the next one
        # may spell it differently.
        entries = self._entries(responses[0].text)
        for response in responses[1:]:
            try:
                entries += self._entries(response.text)
            except SourceArgumentException as error:
                _LOGGER.warning("The next year's calendar is left out: %s", error)
        return entries

    def _entries(self, js_content: str) -> list[dict]:
        available_streets = re.findall("telep === '([^']+)'", js_content)
        if not available_streets:
            raise SourceArgumentNotFound(
                "street",
                self._street,
                "No street data found in the provider schedule file.",
            )
        if not self._street:
            raise SourceArgumentNotFoundWithSuggestions(
                "street", self._street, available_streets
            )
        escaped = re.escape(self._street)
        block_match = re.search(
            f"telep === '{escaped}'(.+?)(?=telep === '|\\Z)", js_content, re.DOTALL
        )
        if block_match is None:
            raise SourceArgumentNotFoundWithSuggestions(
                "street", self._street, available_streets
            )
        block = block_match.group(1)
        assignments: dict[str, list[str]] = {}
        for date_str, css_class in re.findall(
            "'#a(\\d{4}-\\d+-\\d+)'\\)\\.addClass\\('([^']+)'\\)", block
        ):
            assignments.setdefault(date_str, []).append(css_class)
        entries: list[dict] = []
        for date_str, classes in assignments.items():
            d = _parse_date(date_str)
            if d is None:
                continue
            for css_class in classes:
                # The class names say "mixed only" and "mixed + selective", but
                # the page colours its "Szelektív" days with the first and its
                # "Kommunális" days with the second (Diósd: selective every
                # second Saturday, mixed on Fridays), as its PDFs do.
                if css_class == "csakkomm":
                    entries.append({"date": d, "type": "Selective"})
                elif css_class == "kommszel":
                    entries.append({"date": d, "type": "Communal"})
                elif re.match("week\\d+$", css_class) or css_class == "kommzold":
                    entries.append({"date": d, "type": "Green"})
                    if css_class == "kommzold":
                        entries.append({"date": d, "type": "Communal"})
                elif css_class == "uvegszin":
                    entries.append({"date": d, "type": "Glass"})
        return entries


class CalendarRetriever(RetrieverFunc):
    def __call__(self, source: BaseSource) -> Any:
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.retrieve()


class CalendarParser(Parser[list[dict[str, Any]]]):
    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        if source is None:
            raise ValueError("Calendar parser requires a source")
        client = _CalendarClient(**source.params)
        client._session = source.session
        return client.parse(response)
