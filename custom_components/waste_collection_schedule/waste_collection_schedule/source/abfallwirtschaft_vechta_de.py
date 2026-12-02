"""AWB Abfallwirtschaft Vechta, Germany.

Demonstrates: a per-street calendar assembled from *two* independent paper-
collector feeds ("pamo" and "siemer"), served by the site's Joomla
``com_abfuhrkalender`` component. The street is looked up once per feed
(``task=proxy.strassen``, keyed by a fixed city id) and the calendar is then
read with ``task=proxy.ics``. That is ``IcsSessionRetriever`` with one step and
two ``variants``; near year-end the provider also publishes the first weeks of
the following year, which the retriever's lookahead picks up best-effort. A
street without a contractor for one of the feeds (its id is 0) skips that feed.
The two feeds repeat every shared collection, so the labels are tidied and
de-duplicated in ``IcsFeedsParser`` before the records reach
``ICSTransformer``: a stripped per-district digit does not change the record's
canonical waste type, only its now-superseded display text.

The old ``/CALENDER/inc.*.php`` endpoints answer 403 since the site moved to
Joomla (#8247).
"""

import re
from typing import Any, ClassVar, final

from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import city, street
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service.ICS import IcsFeedsParser, IcsSessionRetriever
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.abfallwirtschaft-vechta.de"
_API_URL = f"{_BASE_URL}/index.php"

# Ids of the county's ten municipalities in the calendar's city select.
_CITY_IDS = {
    "Bakum": 1,
    "Damme": 2,
    "Dinklage": 3,
    "Goldenstedt": 4,
    "Holdorf": 5,
    "Lohne": 6,
    "Neuenkirchen-Vörden": 7,
    "Steinfeld": 8,
    "Vechta": 9,
    "Visbek": 10,
}

# "Name (Ortsteil)" picks one of several same-named streets in a city.
_WITH_DISTRICT = re.compile(r"^(?P<name>.*?)\s*\((?P<district>[^()]*)\)$")

_TITLE_STRIP = ("Abfuhrtermin", "Erinnerung", "für")
_DIGITS_RE = re.compile(r"[0-9]")


def _clean_bin_type(title: str) -> str:
    """Strip the fixed wording and the per-district digit off a summary."""
    for phrase in _TITLE_STRIP:
        title = title.replace(phrase, "")
    title = _DIGITS_RE.sub("", title).strip().replace("  ", " ")
    return title


def _city_id(stadt: str) -> int:
    """The city's id; a prefix naming exactly one city is accepted too.

    The old city search matched on a prefix, so configurations written against
    it may hold one.
    """
    wanted = stadt.strip().lower()
    for name, city_id in _CITY_IDS.items():
        if name.lower() == wanted:
            return city_id
    prefixed = [
        cid for name, cid in _CITY_IDS.items() if name.lower().startswith(wanted)
    ]
    if wanted and len(prefixed) == 1:
        return prefixed[0]
    raise SourceArgumentNotFoundWithSuggestions("stadt", stadt, list(_CITY_IDS))


def _split_district(strasse: str) -> tuple[str, str | None]:
    match = _WITH_DISTRICT.match(strasse.strip())
    if match:
        return match.group("name").strip(), match.group("district").strip()
    return strasse.strip(), None


def _street_query(stadt: str, strasse: str, **_: Any) -> dict:
    return {
        "option": "com_abfuhrkalender",
        "task": "proxy.strassen",
        "format": "json",
        "stadt": _city_id(stadt),
        "q": _split_district(strasse)[0],
    }


def _label(entry: dict) -> str:
    district = entry.get("ortsteil")
    return f"{entry['name']} ({district})" if district else entry["name"]


def _pick_street(response, context) -> dict:
    """Pick the configured street out of the (prefix) search results.

    A street whose own name ends in brackets is matched as written first; only
    then is a trailing "(Ortsteil)" read as the district. The search is a
    prefix match on the name, so the query for the bracket-less part already
    returns such a street.
    """
    strasse = context["strasse"]
    found = response.json()["data"]
    if not found:
        raise SourceArgumentNotFound("strasse", strasse)

    exact = [s for s in found if s["name"].lower() == strasse.strip().lower()]
    if exact:
        return {"street_entry": exact[0]}

    name, district = _split_district(strasse)
    matches = [s for s in found if s["name"].lower() == name.lower()]
    if district is not None:
        matches = [
            s for s in matches if (s.get("ortsteil") or "").lower() == district.lower()
        ]
    elif not matches and len(found) == 1:
        # The old street search also accepted a prefix of a single street.
        matches = found
    if not matches:
        raise SourceArgumentNotFoundWithSuggestions(
            "strasse", strasse, [_label(s) for s in found]
        )
    # Same-named streets without a district given: the first one, as before.
    return {"street_entry": matches[0]}


def _feed_urls(street_entry: dict, variant: str, **_: Any) -> Any:
    """No feed for a contractor the street has no district for (its id is 0).

    ``Any``: ``feed_url`` documents a list of URLs, but its type only names str.
    """
    return [_API_URL] if street_entry.get(variant) else []


def _feed_params(street_entry: dict, year: int, variant: str, **_: Any) -> dict:
    return {
        "option": "com_abfuhrkalender",
        "task": "proxy.ics",
        "strasse": street_entry["id"],
        "jahr": year,
        "papier": variant,
    }


@final
class Source(BaseSource):
    TITLE = "AWB Abfallwirtschaft Vechta"
    DESCRIPTION = "Source for AWB Abfallwirtschaft Vechta."
    URL = f"{_BASE_URL}/"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Vechta, An der Hasenweide": {
            "stadt": "Vechta",
            "strasse": "An der Hasenweide",
        },
        "Bakum, Up'n Sande": {"stadt": "Bakum", "strasse": "Up'n Sande"},
        "Neuenkirchen-Vörden, Braunschweiger Straße": {
            "stadt": "Neuenkirchen-Vörden",
            "strasse": "Braunschweiger Straße",
        },
        "Goldenstedt, An der Ellenbäke": {
            "stadt": "Goldenstedt",
            "strasse": "An der Ellenbäke",
        },
        "Vechta, Füchtel (Oythe)": {"stadt": "Vechta", "strasse": "Füchtel (Oythe)"},
    }

    HOWTO: ClassVar[dict] = {
        "en": (
            "Use the city and street as offered by the calendar on "
            "https://www.abfallwirtschaft-vechta.de/. If a city has the same "
            "street name in several districts (Ortsteile), add the district in "
            "brackets, e.g. `Füchtel (Oythe)`."
        ),
        "de": (
            "Verwenden Sie Stadt und Straße so, wie sie der Abfuhrkalender auf "
            "https://www.abfallwirtschaft-vechta.de/ anbietet. Gibt es einen "
            "Straßennamen in mehreren Ortsteilen, hängen Sie den Ortsteil in "
            "Klammern an, z. B. `Füchtel (Oythe)`."
        ),
    }

    PARAMS = (
        city(field="stadt"),
        street(field="strasse"),
    )

    retrieve = IcsSessionRetriever(
        variants=("pamo", "siemer"),
        steps=[{"url": _API_URL, "params": _street_query, "extract": _pick_street}],
        feed_url=_feed_urls,
        feed_params=_feed_params,
        encoding="utf-8",
    )

    parse = IcsFeedsParser(parsers.IcsParser(), clean=_clean_bin_type, dedupe=True)

    transform = ICSTransformer(
        type_value_map={
            "Restabfall": wt.GENERAL_WASTE,
            "Glass": wt.GLASS,
            "Glas": wt.GLASS,
            "Bioabfall": wt.ORGANIC,
            "Altpapier": wt.PAPER,
            "Altpapier Siemer": wt.PAPER,
            "Altpapier Pamo": wt.PAPER,
            "Gelbe Tonne": wt.RECYCLABLES,
            # One clothing round, three spellings across two districts. The two
            # Langförden variants were RECYCLABLES (defensible: Altkleider is a
            # subset of Wertstoffe) while Vörden's spelling was in no map at all
            # and came out as preserved:Altkleider Vö. All three are TEXTILES
            # now (#7097).
            "Altkleider": wt.TEXTILES,
            "Altkleider (Außer Langförden)": wt.TEXTILES,
            "Altkleider Vö": wt.TEXTILES,
            "Mobile Schadstoff.": wt.HAZARDOUS,
        }
    )
