import unicodedata
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.retrievers import RetrieverFunc

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource


def _normalize(value: str) -> str:
    """Normalize a string for accent- and case-insensitive matching.

    The website's own autocomplete compares against ASCII-transliterated
    names (queries with umlauts yield no results there), so accents are
    stripped the same way here to make source arguments independent of
    umlaut spelling.
    """
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    return value.casefold().strip()


class ErlangenHoechstadtRetriever(RetrieverFunc):
    """Retrieve the Erlangen-Höchstadt collection calendar."""

    def __init__(self, base_url: str, *, refid_page_url: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._refid_page_url = refid_page_url

    def __call__(self, source: "BaseSource") -> Any:
        city = source.params["city"]
        street = source.params["street"]
        refid = self._resolve_city(source, city)
        pois = self._get_streets(source, refid)
        poi_id = self._resolve_street(street, city, pois)

        response = source.session.get(
            urljoin(self._base_url, "/output/options.php"),
            params={"ModID": 48, "call": "ical", "pois": poi_id},
            timeout=30,
        )
        response.raise_for_status()
        return response

    def _resolve_city(self, source: "BaseSource", city: str) -> str:
        response = source.session.get(self._refid_page_url, timeout=30)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        select = soup.find("select", attrs={"name": "locid"})
        options = []
        if select is not None:
            options = [
                (str(option.get("value") or "").strip(), option.get_text(strip=True))
                for option in select.find_all("option")
            ]
        options = [(value, label) for value, label in options if value and label]
        names = [label for _, label in options]

        exact = [
            (value, label)
            for value, label in options
            if _normalize(label) == _normalize(city)
        ]
        if len(exact) == 1:
            return exact[0][0]
        if len(exact) > 1:
            raise SourceArgAmbiguousWithSuggestions(
                "city", city, [label for _, label in exact]
            )

        matches = [
            (value, label)
            for value, label in options
            if _normalize(city) in _normalize(label)
        ]
        if len(matches) == 1:
            return matches[0][0]
        if len(matches) > 1:
            raise SourceArgAmbiguousWithSuggestions(
                "city", city, [label for _, label in matches]
            )
        raise SourceArgumentNotFoundWithSuggestions("city", city, names)

    def _get_streets(self, source: "BaseSource", refid: str) -> list[tuple[str, str]]:
        response = source.session.get(
            urljoin(self._base_url, "/output/autocomplete.php"),
            params={
                "out": "json",
                "type": "abto",
                "select": 2,
                "term": "",
                "refid": refid,
            },
            headers={"Referer": self._refid_page_url},
            timeout=30,
        )
        response.raise_for_status()
        return [(str(poi_id), str(label)) for poi_id, label in response.json()]

    def _resolve_street(
        self, street: str, city: str, pois: list[tuple[str, str]]
    ) -> str:
        def normalized(label: str) -> str:
            value = label.strip()
            head, sep, tail = value.rpartition(" (")
            if sep and tail.endswith(")") and _normalize(tail[:-1]) == _normalize(city):
                value = head.strip()
            return value

        # The full label (with the "(city)" suffix) is what the suggestions
        # show and what 2.x accepted, so it takes precedence over the
        # suffix-less form.
        exact = [
            (poi_id, label)
            for poi_id, label in pois
            if _normalize(label) == _normalize(street)
        ] or [
            (poi_id, label)
            for poi_id, label in pois
            if _normalize(normalized(label)) == _normalize(street)
        ]
        if len(exact) == 1:
            return exact[0][0]
        if len(exact) > 1:
            raise SourceArgAmbiguousWithSuggestions(
                "street", street, [label for _, label in exact]
            )

        matches = [
            (poi_id, label)
            for poi_id, label in pois
            if _normalize(street) in _normalize(normalized(label))
        ]
        if len(matches) == 1:
            return matches[0][0]
        if len(matches) > 1:
            raise SourceArgAmbiguousWithSuggestions(
                "street", street, [label for _, label in matches]
            )
        raise SourceArgumentNotFoundWithSuggestions(
            "street", street, [label for _, label in pois]
        )
