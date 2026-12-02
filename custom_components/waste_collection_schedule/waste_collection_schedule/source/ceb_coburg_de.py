"""Coburg Entsorgungs- und Baubetrieb CEB (ceb-coburg.de).

Demonstrates ``IcsLookupRetriever``'s ``variants``: the street is resolved to
a path on the index page once, and the resolved path then serves *two* feeds,
this year (``getCalendarDates``) and next (``getCalendarDatesNextyear``),
which ``IcsFeedsParser`` merges and de-duplicates. The resolved key is a path
segment rather than a query argument, which is what ``feed_path`` takes a
callable for.

Most streets are now listed once per year ("Rother Weg 2026", "Rother Weg
2027", or "Plattenäcker 2, 3 - Jahr 2027"), and each of those pages serves a
single feed: the earlier year's page only ``getCalendarDates``, the later
year's only ``getCalendarDatesNextyear`` (the other flag answers with an HTML
page). A street given without the year therefore resolves to one page per
feed, so the key maps each feed to its own page and flag (#8294).

The classification mirrors the legacy source's substring match (a summary
containing "grün" is a green bin, etc.) via ``clean``, since the raw event
summaries are not exact matches for a canonical label or alias.
"""

import datetime
import re
from typing import ClassVar, final

from bs4 import BeautifulSoup
from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service.ICS import IcsFeedsParser, IcsLookupRetriever
from waste_collection_schedule.transformers import ICSTransformer

API_URL = "https://abfuhrkalender.ceb-coburg.de/"

# The legacy source classified by substring, not exact match (e.g. a summary
# reading "Restmüll (Schwarze Tonne)" matches "schwarz"); the confusingly
# named bin colour is preserved exactly as before: the green bin -> paper.
_TYPE_VALUE_MAP = {
    "schwarz": wt.GENERAL_WASTE,
    "grün": wt.PAPER,
    "gelb": wt.RECYCLABLES,
}


def _clean(label: str) -> str:
    lowered = label.lower()
    for keyword in ("grün", "schwarz", "gelb"):
        if keyword in lowered:
            return keyword
    return label


# Per-year page names: "Rother Weg 2026", "Plattenäcker 2, 3 - Jahr 2027".
_YEAR_SUFFIX = re.compile(r"(?:\s+-\s+Jahr)?\s+(20\d\d)$")
_THIS_YEAR, _NEXT_YEAR = "getCalendarDates", "getCalendarDatesNextyear"


def _street_feeds(lookup, source) -> dict[str, tuple[str, str]]:
    """Map each feed slot to the ``(page path, query flag)`` that serves it.

    An undated street serves both flags from one page. A street listed per
    year serves this year's feed from its earlier page and next year's from
    the later one. A single dated page (the street was given with its year,
    or only one year is listed) is asked twice for the one flag its year
    serves, and the parser drops the repeat.
    """
    soup = BeautifulSoup(lookup.text, "html.parser")
    street_map: dict[str, str] = {}
    streets_ul = soup.select_one("ul#mntc_streets")
    if streets_ul:
        for anchor in streets_ul.select("a.street[href]"):
            name = anchor.get_text(strip=True)
            href = anchor["href"]
            if name and href:
                street_map[name] = str(href)

    street_name = source.params["street"]
    if street_name in street_map and not _YEAR_SUFFIX.search(street_name):
        path = street_map[street_name]
        return {_THIS_YEAR: (path, _THIS_YEAR), _NEXT_YEAR: (path, _NEXT_YEAR)}

    dated: dict[int, str] = {}
    for name, path in street_map.items():
        match = _YEAR_SUFFIX.search(name)
        if match and street_name in (name, name[: match.start()]):
            dated[int(match.group(1))] = path
    if not dated:
        raise SourceArgumentNotFoundWithSuggestions(
            "street",
            street_name,
            sorted({_YEAR_SUFFIX.sub("", name) for name in street_map}),
        )

    years = sorted(dated)
    if len(years) > 1:
        return {
            _THIS_YEAR: (dated[years[0]], _THIS_YEAR),
            _NEXT_YEAR: (dated[years[1]], _NEXT_YEAR),
        }
    year = years[0]
    flag = _THIS_YEAR if year <= datetime.date.today().year else _NEXT_YEAR
    return {_THIS_YEAR: (dated[year], flag), _NEXT_YEAR: (dated[year], flag)}


@final
class Source(BaseSource):
    TITLE = "Coburg Entsorgungs- und Baubetrieb CEB"
    DESCRIPTION = "Source for Coburg Entsorgungs- und Baubetrieb CEB."
    URL = "https://www.ceb-coburg.de/"
    COUNTRY = "de"

    TEST_CASES: ClassVar[dict] = {
        "Kanalstraße (Seite HUK)": {"street": "Kanalstraße, Seite HUK"},
        "Plattenäcker": {"street": "Plattenäcker"},
        "Rother Weg": {"street": "Rother Weg"},
        "Rother Weg 2027": {"street": "Rother Weg 2027"},
        "Adolf-Waldrich-Weg": {"street": "Adolf-Waldrich-Weg"},
    }

    HOWTO: ClassVar[dict] = {
        "en": (
            "Use the street name exactly as listed on "
            "https://abfuhrkalender.ceb-coburg.de/. If the site lists your "
            "street once per year (e.g. `Rother Weg 2026` and `Rother Weg "
            "2027`), enter it without the year (`Rother Weg`) to get every "
            "year."
        ),
        "de": (
            "Geben Sie den Straßennamen genau so ein, wie er auf "
            "https://abfuhrkalender.ceb-coburg.de/ steht. Führt die Seite Ihre "
            "Straße einmal pro Jahr auf (z. B. `Rother Weg 2026` und `Rother "
            "Weg 2027`), lassen Sie die Jahreszahl weg (`Rother Weg`), um alle "
            "Jahre zu erhalten."
        ),
    }

    PARAMS = (street(),)
    RAISE_ON_EMPTY = True

    transform = ICSTransformer(type_value_map=_TYPE_VALUE_MAP, clean=_clean)

    retrieve = IcsLookupRetriever(
        base_url=API_URL.rstrip("/"),
        lookup_path="/",
        extract=_street_feeds,
        feed_path=lambda key, variant, **_: key[variant][0],
        params=lambda key, variant, **_: {key[variant][1]: 1},
        variants=(_THIS_YEAR, _NEXT_YEAR),
    )

    # The two feeds overlap around the year boundary, repeating collections.
    parse = IcsFeedsParser(parsers.IcsParser(), dedupe=True)
