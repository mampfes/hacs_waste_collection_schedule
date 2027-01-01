"""The "tømmekalender" page Norwegian municipalities publish (Sandnes, Stavanger).

A property's calendar (``.../tommekalender/show?id=...&gnumber=...``) lists one
``tr.waste-calendar__item`` per collection day, the date without a year
("02.10 - fredag") and every fraction collected that day as an icon whose
``title`` names it. Each row's enclosing ``tbody[data-month]`` provides the
calendar month and year (for example, ``10-2026``).

:class:`TommekalenderParser` yields one ``(date, fraction)`` row per icon.

A property without a calendar, for example one served by underground containers,
gets a page that says so instead of listing rows, and the parser raises an error
that repeats it.

:class:`TommekalenderRetriever` finds the page from a street address, through the
search the municipality's own page uses.
"""

import datetime
import re
from typing import TYPE_CHECKING, Any

from bs4 import BeautifulSoup

from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentException,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_DAY_MONTH = re.compile(r"\d{1,2}\.\d{1,2}")
# "This address is connected to an underground waste container and therefore
# needs no collection calendar."
_UNDERGROUND_CONTAINER = "tilknyttet nedgravd avfallscontainer"
# "Found no collection calendar for this address" (Stavanger), "the system found
# no collections for the selected address" (Sandnes).
_NO_CALENDAR = re.compile(r"fant ingen tømm", re.IGNORECASE)
_CALENDAR_ROW = "waste-calendar__item"

# A block of flats is registered once per flat, and some of them may have no
# calendar. Bounds the search in a building where none of them has one.
_MAX_UNITS = 60
# How an address shared by several properties is told apart: "Solheim (218/10)".
_PROPERTY_SUFFIX = re.compile(r"\s*\((\d+/\d+)\)$")


def _address_key(address: str) -> str:
    """Ignore case and spaces: the register has both "26A" and "53 B"."""
    return re.sub(r"\s+", "", address).casefold()


def _search_terms(address: str) -> list[str]:
    """What to search for, in order; the search only finds literal matches.

    The address as typed, then without a postcode and house letter, whose
    spelling varies, then the street alone to have something to suggest.
    """
    number = re.sub(r"(\d)\s*[^\W\d_]$", r"\1", address.partition(",")[0].strip())
    street = re.sub(r"\s+\d+$", "", number)
    return list(dict.fromkeys((address, number, street)))


def _property(hit: dict) -> str:
    return f"{hit['gNr']}/{hit['bNr']}"


class TommekalenderRetriever(RetrieverFunc):
    """Fetch the calendar page of the property at the ``address`` param.

    The address is looked up in the municipality's own search on every fetch. Of
    the flats registered at it, the first that has a calendar is used: those that
    have one share it. An address that is not found, or that several properties
    share, raises an error with suggestions.

    Args:
        calendar_url: the page that shows one property's calendar.
        search_url: the address search behind the municipality's own page.
        municipality_number: the official number, e.g. ``"1103"``.
        property_params: the params that identify a property on this site. They
            predate ``address`` and are used when it is not set, so existing
            configurations keep working.
    """

    def __init__(
        self,
        *,
        calendar_url: str,
        search_url: str,
        municipality_number: str,
        property_params: tuple[str, ...],
        timeout: int = 30,
    ):
        self.calendar_url = calendar_url
        self.search_url = search_url
        self.municipality_number = municipality_number
        self.property_params = property_params
        self.timeout = timeout

    def __call__(self, source: "BaseSource") -> Any:
        for unit in self._units(source):
            response = source.session.get(
                self.calendar_url,
                params={**unit, "municipality": self.municipality_number},
                timeout=self.timeout,
            )
            response.raise_for_status()
            if (
                _CALENDAR_ROW in response.text
                or _UNDERGROUND_CONTAINER in response.text
            ):
                break
        return response

    def _units(self, source: "BaseSource") -> list[dict]:
        """The query of each calendar page that may be the right one."""
        address = source.params.get("address")
        if address:
            return [
                {
                    "id": hit["id"],
                    "gnumber": hit["gNr"],
                    "bnumber": hit["bNr"],
                    "snumber": hit["sNr"],
                }
                for hit in self._find(source, address)[:_MAX_UNITS]
            ]
        if any(source.params.get(name) in (None, "") for name in self.property_params):
            raise SourceArgumentRequired("address", "enter a street and house number.")
        return [{name: source.params[name] for name in self.property_params}]

    def _search(self, source: "BaseSource", term: str) -> list[dict]:
        response = source.session.get(
            self.search_url,
            params={"address": term, "municipalityId": self.municipality_number},
            timeout=self.timeout,
        )
        response.raise_for_status()
        hits = response.json()
        # Sandnes wraps the list, Stavanger does not.
        return (hits.get("Result") if isinstance(hits, dict) else hits) or []

    def _find(self, source: "BaseSource", value: str) -> list[dict]:
        """All units registered at the address, on one property."""
        suffix = _PROPERTY_SUFFIX.search(value)
        address = value[: suffix.start()] if suffix else value
        # An address can itself contain a comma, so the whole of it goes first.
        keys = [_address_key(address), _address_key(address.partition(",")[0])]

        suggestions: list[str] = []
        for term in _search_terms(address):
            hits = self._search(source, term)
            suggestions = suggestions or [hit["adresse"] for hit in hits]
            for key in keys:
                units = [hit for hit in hits if _address_key(hit["adresse"]) == key]
                if suffix:
                    units = [hit for hit in units if _property(hit) == suffix[1]]
                if not units:
                    continue
                if len({_property(hit) for hit in units}) > 1:
                    raise SourceArgAmbiguousWithSuggestions(
                        "address",
                        value,
                        sorted(
                            {f"{hit['adresse']} ({_property(hit)})" for hit in units}
                        ),
                    )
                return units
        if not suggestions:
            raise SourceArgumentNotFound("address", value)
        raise SourceArgumentNotFoundWithSuggestions(
            "address", value, list(dict.fromkeys(suggestions))
        )


class TommekalenderParser(Parser["list[tuple[datetime.date, str]]"]):
    """``(date, fraction)`` rows, one per fraction icon."""

    def __call__(
        self, response: Any, source: "BaseSource | None" = None
    ) -> "list[tuple[datetime.date, str]]":
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        rows: list[tuple[datetime.date, str]] = []
        for item in soup.select("tr.waste-calendar__item"):
            cell = item.select_one("td")
            match = _DAY_MONTH.search(cell.get_text()) if cell is not None else None
            if match is None:
                continue  # the header row
            month_group = item.find_parent("tbody", attrs={"data-month": True})
            if month_group is None:
                raise ValueError("Collection row has no data-month metadata")
            raw_month = month_group.get("data-month")
            if not isinstance(raw_month, str):
                raise ValueError("Collection row has invalid data-month metadata")
            month, year = (int(part) for part in raw_month.split("-"))
            day = datetime.datetime.strptime(
                f"{match.group(0)}.{year}", "%d.%m.%Y"
            ).date()
            if day.month != month:
                raise ValueError("Collection date does not match data-month metadata")
            for icon in item.select("img[title]"):
                rows.append((day, str(icon["title"]).strip()))
        if not rows:
            text = soup.get_text()
            if _UNDERGROUND_CONTAINER in text:
                raise SourceArgumentException(
                    "address",
                    "The municipality publishes no collection calendar for this "
                    "address because it uses underground waste containers.",
                )
            if _NO_CALENDAR.search(text):
                raise SourceArgumentException(
                    "address",
                    "The municipality publishes no collection calendar for this "
                    "address.",
                )
        return rows
