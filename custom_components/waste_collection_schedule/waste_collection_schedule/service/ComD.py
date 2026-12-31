"""Pipeline components for the COM-D (com-d.pl) municipal schedule pages.

COM-D publishes the waste schedules of several Polish municipalities under
``https://www.com-d.pl/komunalne/harm/<municipality>/<locality>``. A locality
page lists one row per waste fraction ("Frakcja") linking to a category page,
and each category page draws a calendar whose collection days are
``td.highlighted[data-date]`` cells. A category may carry several calendars
(for example single-family and multi-family housing), each introduced by a
"Częstotliwość" (frequency) line.

Each schedule period is published under its own municipality slug, with the
period sometimes embedded in it (``sroda-slaska``, ``sroda-slaska-gmina``,
``sroda-slaska-2027r-gmina``). The index page ``/komunalne/harm`` lists the
current ones, and the next period next to the running one around a changeover.

* :class:`ComdCategoryLookup` is the ``prepare`` of a
  :class:`~waste_collection_schedule.retrievers.FanOutRetriever`: it finds the
  municipality's published slugs on the index page, reads the locality page of
  each and returns the category page URLs, blaming ``location`` (with the
  municipality's valid localities) when no published schedule has the locality.
* :class:`ComdCategoryParser` reads one category page into
  ``(date, label)`` rows for an ``ICSTransformer``, optionally keeping only the
  calendar of one dwelling type.
"""

from __future__ import annotations

import datetime
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from waste_collection_schedule import response_shape
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.parsers import Response

BASE_URL = "https://www.com-d.pl"
INDEX_URL = f"{BASE_URL}/komunalne/harm"


class ComdCategoryLookup:
    """List the category page URLs of one locality.

    Args:
        municipality: the municipality's name as it starts the COM-D slug
            (``sroda-slaska``), without the period and the ``kind``.
        kind: the slug's optional last token, ``gmina`` or ``miasto``.
        argument: the config param holding the locality slug.
    """

    def __init__(
        self, municipality: str, *, kind: str = "gmina", argument: str = "location"
    ):
        self.municipality = municipality
        self.argument = argument
        # Only numeric period tokens may differ, so that a separate schedule
        # such as "legnickie-pole-firmy-2027r-gmina" is not picked up.
        self._slug = re.compile(
            rf"/komunalne/harm/({re.escape(municipality)}(?:-\d+r?)*(?:-{re.escape(kind)})?)/?$"
        )

    def __call__(self, source: BaseSource, keys: Sequence[Any] = ()) -> list[str]:
        location = source.params[self.argument]
        slugs = self._published_slugs(source)
        urls: list[str] = []
        found = False
        for slug in slugs:
            response = source.session.get(f"{INDEX_URL}/{slug}/{location}", timeout=30)
            if response.status_code == 404:
                continue
            response.raise_for_status()
            found = True
            urls.extend(self._category_urls(source, slug, response.text))
        if not found:
            raise SourceArgumentNotFoundWithSuggestions(
                self.argument, location, self._localities(source, slugs)
            )
        if not urls:
            raise SourceArgumentNotFound(
                self.argument, location, "no schedules are published for it"
            )
        return urls

    def _published_slugs(self, source: BaseSource) -> list[str]:
        response = source.session.get(INDEX_URL, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        slugs = sorted(
            {
                match.group(1)
                for link in soup.find_all("a", href=True)
                if (match := self._slug.search(str(link["href"])))
            }
        )
        response_shape.expect(
            bool(slugs),
            source_name=response_shape.source_name(source),
            detail=f"no schedule for {self.municipality} listed on {INDEX_URL}",
            raw=response.text,
        )
        return slugs

    def _category_urls(self, source: BaseSource, slug: str, html: str) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        table = next(
            (t for t in soup.find_all("table") if t.find("th", string="Frakcja")),
            None,
        )
        response_shape.expect(
            table is not None,
            source_name=response_shape.source_name(source),
            detail="schedule table (Frakcja) not found",
            raw=html,
        )
        assert table is not None
        return sorted(
            {
                urljoin(BASE_URL, str(link["href"]))
                for link in table.select(f'a[href*="/{slug}/"]')
            }
        )

    def _localities(self, source: BaseSource, slugs: Sequence[str]) -> list[str]:
        localities: set[str] = set()
        for slug in slugs:
            response = source.session.get(f"{INDEX_URL}/{slug}", timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            localities.update(
                str(link["href"]).rsplit("/", 1)[-1]
                for link in soup.find_all("a", href=True)
                if f"{slug}/" in str(link["href"])
            )
        return sorted(localities)


class ComdCategoryParser(Parser["list[tuple[datetime.date, str]]"]):
    """Collection days of one COM-D category page, labelled with its fraction.

    The label is the fraction name the page prints under "Harmonogram
    dotyczy". Calendars are associated with the frequency line preceding them
    in document order; a line naming a dwelling type scopes the calendars
    after it to that type, any other line scopes them to every type.

    Args:
        property_types: ``{param value: text in the frequency line}`` of the
            dwelling types, e.g. ``{"single_family": "zabudowa jednorodzinna"}``.
        argument: the config param holding the dwelling type; any value not in
            ``property_types`` (``all``) keeps every calendar.
    """

    def __init__(
        self, property_types: Mapping[str, str], *, argument: str = "property_type"
    ):
        self.property_types = dict(property_types)
        self.argument = argument

    def __call__(
        self, response: Response, source: BaseSource | None = None
    ) -> list[tuple[datetime.date, str]]:
        wanted = source.params.get(self.argument) if source is not None else None
        soup = BeautifulSoup(response.text, "html.parser")
        label_tag = soup.select_one("p.text-right span.label")
        response_shape.expect(
            label_tag is not None,
            source_name=response_shape.source_name(source),
            detail="fraction label not found",
            raw=response.text,
        )
        assert label_tag is not None
        label = label_tag.get_text(strip=True)

        current: str | None = None
        available: set[str] = set()
        days: list[tuple[str | None, str]] = []
        for element in soup.select("p, td.highlighted[data-date]"):
            if element.name == "p":
                text = " ".join(element.get_text(" ", strip=True).split()).casefold()
                if not text.startswith("częstotliwość"):
                    continue
                current = next(
                    (k for k, v in self.property_types.items() if v in text), None
                )
                if current is None and "zabudowa" in text:
                    response_shape.expect(
                        False,
                        source_name=response_shape.source_name(source),
                        detail=f"unrecognized dwelling type heading: {text}",
                    )
                if current is not None:
                    available.add(current)
            else:
                days.append((current, str(element["data-date"])))

        if wanted in self.property_types:
            if available and wanted not in available:
                raise SourceArgumentNotFoundWithSuggestions(
                    self.argument, wanted, ["all", *sorted(available)]
                )
            days = [(k, d) for k, d in days if k is None or k == wanted]
        return sorted({(datetime.date.fromisoformat(day), label) for _, day in days})
