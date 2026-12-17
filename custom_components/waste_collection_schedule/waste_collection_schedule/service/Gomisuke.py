"""Gomisuke garbage separation apps (JP, ``admin.gomisuke.jp``).

Japanese municipalities publish their collection schedules through the
"Gomisuke" (ゴミスケ) smartphone app platform of G-Place Corporation. Each
municipality gets its own app whose numeric id appears in its package name,
e.g. ``jp.gomisuke.app.Gomisuke0034`` is 武蔵村山市 (Musashimurayama City,
Tokyo). The apps share one backend and one data layout:

* ``https://admin.gomisuke.jp/app/<id>/data/list.plist`` -- a manifest of the
  data files (name, serial, size), which the app downloads on every start;
* ``files/area.plist`` -- one record per collection area (``areaID`` +
  neighbourhood name);
* ``files/type.plist`` -- one record per waste category (``typeID`` + label);
* ``files/calendar.plist`` -- one record per month (``yearMonth``) holding an
  ``areaArray`` of per-area ``dateDictionary`` dicts that map day-of-month to
  a ``typeID``.

All four are unauthenticated Apple property-list XML, so the conversation the
app has with its backend is a plain sequence of GETs. ``GomisukeRetriever``
resolves the user's area (accepting the id or the neighbourhood name from
``area.plist``) and returns the ``calendar.plist`` response;
``GomisukeCalendarParser`` reads it into ``(date, waste type label)`` rows,
joining the ``typeID`` numbers to the labels of ``type.plist``.

Categories 7 and above of ``type.plist`` are not scheduled collections (bulky
waste, drop-off points, handling rules, ...) but bookkeeping entries that
sometimes appear in calendars as informational markers; only ids that hold a
real pickup schedule are emitted.
"""

import datetime
import unicodedata
from plistlib import loads as plist_loads
from typing import TYPE_CHECKING, Any

from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import Response

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

API_BASE = "https://admin.gomisuke.jp/app"
TIMEOUT = 30

# Lowest typeID that marks a non-collection information entry in type.plist.
_INFORMATIONAL_TYPE_ID = 7


def _plist(response: Any) -> Any:
    response.raise_for_status()
    return plist_loads(response.content)


def _match_key(value: str) -> str:
    # Fold full-width characters and case, and collapse runs of spaces, so
    # differently spaced or full-width variants of an area name still match.
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _areas(session: Any, app_id: str) -> list[tuple[str, str]]:
    # (area_id, area name) as published in files/area.plist.
    response = session.get(
        f"{API_BASE}/{app_id}/data/files/area.plist", timeout=TIMEOUT
    )
    return [(str(area["areaID"]), area["name"] or "") for area in _plist(response)]


def resolve_area(session: Any, app_id: str, area: str) -> str:
    """Map the user's area (id or neighbourhood name) to the areaID."""
    target = _match_key(area)
    areas = _areas(session, app_id)

    for area_id, _name in areas:
        if _match_key(area_id) == target:
            return area_id
    for area_id, name in areas:
        if _match_key(name) == target:
            return area_id
    matches = [area_id for area_id, name in areas if target in _match_key(name)]
    if len(matches) == 1:
        return matches[0]
    raise SourceArgumentNotFoundWithSuggestions(
        "area", area, [name for _, name in areas]
    )


def fetch_area_choices(app_id: str) -> list[tuple[str, str]]:
    """(visible neighbourhood name, stored areaID) pairs from files/area.plist.

    Used by the config flow's area dropdown before any Source exists, so it
    issues its request on a throwaway browser-impersonating session (the same
    way ``retrievers.detached_source`` fills other sources' dropdowns).
    """
    from waste_collection_schedule.retrievers import detached_source

    detached = detached_source({"app_id": app_id})
    response = detached.session.get(
        f"{API_BASE}/{app_id}/data/files/area.plist", timeout=TIMEOUT
    )
    response.raise_for_status()
    return [
        (entry.get("name") or f"Area {entry['areaID']}", str(entry["areaID"]))
        for entry in _plist(response)
    ]


class GomisukeRetriever:
    """Resolve the collection area, then fetch this app's ``calendar.plist``.

    Reads ``app_id`` and ``area`` from the source params. An unknown ``area``
    raises with the areas of ``area.plist`` as suggestions, so the config flow
    can offer the spellings the provider uses.
    """

    def __call__(self, source: "BaseSource") -> Response:
        app_id = str(source.params["app_id"])
        resolve_area(source.session, app_id, str(source.params["area"]))
        return source.session.get(
            f"{API_BASE}/{app_id}/data/files/calendar.plist", timeout=TIMEOUT
        )


class GomisukeCalendarParser(Parser["list[tuple[datetime.date, str]]"]):
    """Read ``calendar.plist`` into ``(date, waste type label)`` rows.

    ``type.plist`` is fetched alongside and joined on ``typeID`` so the rows
    carry the category labels the app displays. Entries whose typeID marks an
    informational (non-collection) category are dropped, as are days the
    provider did not schedule at all.
    """

    def __call__(self, response, source=None) -> "list[tuple[datetime.date, str]]":
        app_id = str(source.params["app_id"])
        area = resolve_area(source.session, app_id, str(source.params["area"]))

        types_response = source.session.get(
            f"{API_BASE}/{app_id}/data/files/type.plist", timeout=TIMEOUT
        )
        types = {
            str(entry["typeID"]): entry["name"] for entry in _plist(types_response)
        }

        rows: list[tuple[datetime.date, str]] = []
        for month in _plist(response):
            year_month = str(month.get("yearMonth", ""))
            year, month_number = int(year_month[:4]), int(year_month[4:6])
            for month_area in month.get("areaArray", []):
                if str(month_area.get("areaID")) != area:
                    continue
                for day, type_ids in sorted(
                    (int(day), str(type_ids))
                    for day, type_ids in month_area.get("dateDictionary", {}).items()
                ):
                    # Some apps (e.g. Saitama) pack several typeIDs into one
                    # day as a comma-separated list; others carry one.
                    for type_id in type_ids.split(","):
                        type_id = type_id.strip()
                        if not type_id or int(type_id) >= _INFORMATIONAL_TYPE_ID:
                            continue
                        if type_id not in types:
                            continue
                        rows.append(
                            (datetime.date(year, month_number, day), types[type_id])
                        )
        return rows
