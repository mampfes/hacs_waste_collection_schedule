"""Idealservice "Rifiuto Zero" public portal calendar.

The portal at serviziambientali.idealservice.it shows, per municipality,
a dated collection calendar split by zone (tab) and user type
(``domestica`` / ``non-domestica``). It is a React Router app; the
calendar route's data endpoint answers one week at a time::

    GET /comuni/<slug>/calendario.data?settimana=<monday>&tipologiaUtenza=<type>

The body is React Router's turbo-stream encoding (a flat JSON array
with index references), decoded here. Each week carries the zone tabs
with seven dated days and the waste codes collected on each, so public
holidays are already reflected in the published dates. The endpoint is
undocumented; it is the same one the public calendar page reads, and
needs no account.

Not every municipality on the portal has a real calendar: some answer
``noActiveCalendars``, some only a placeholder tab named "Base" (a
demonstrative rotation, empty from January), and some only street
sweeping (``spazzamento``). Those are reported as argument errors
instead of returning invented or empty collections. The verified
municipalities are listed in ``doc/regions/idealservice_it.yaml``.
"""

import datetime
import logging
import re
import unicodedata
from typing import TYPE_CHECKING, Any

from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.preprocessors import Preprocessor
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://serviziambientali.idealservice.it"

# Weeks fetched per update: the portal answers one week per request.
WEEKS = 8

_PLACEHOLDER_TABS = {"base"}
_SWEEPING = "spazzamento"


def slugify(name: str) -> str:
    """Portal slug for a municipality name ("Arco" -> "arco")."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def week_starts(today: datetime.date | None = None) -> list[str]:
    """Mondays of the current and following weeks, ISO format."""
    today = today or datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    return [
        (monday + datetime.timedelta(weeks=offset)).isoformat()
        for offset in range(WEEKS)
    ]


def _decode_turbo_stream(payload: Any) -> Any:
    """Resolve React Router turbo-stream index references."""
    if not isinstance(payload, list) or not payload:
        return payload
    memo: dict[int, Any] = {}

    def resolve(index: int) -> Any:
        if index in memo:
            return memo[index]
        if index < 0 or index >= len(payload):
            return None
        value = payload[index]
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            memo[index] = out
            for key, ref in value.items():
                name = payload[int(key[1:])] if key.startswith("_") else key
                out[name] = resolve(ref) if isinstance(ref, int) else ref
            return out
        if isinstance(value, list):
            out_list: list[Any] = []
            memo[index] = out_list
            out_list.extend(
                resolve(ref) if isinstance(ref, int) else ref for ref in value
            )
            return out_list
        memo[index] = value
        return value

    return resolve(0)


def _calendar_data(payload: Any) -> dict[str, Any] | None:
    decoded = _decode_turbo_stream(payload)
    if not isinstance(decoded, dict):
        return None
    route = decoded.get("routes/portale-pubblico/calendario") or {}
    data = route.get("data") if isinstance(route, dict) else None
    return data if isinstance(data, dict) else None


class CalendarioParser(Parser[list[Any]]):
    """One weekly payload as a single record (turbo-stream array)."""

    def __call__(self, response, source: "BaseSource | None" = None) -> list[Any]:
        if response.status_code != 200:
            return [None]
        try:
            return [response.json()]
        except ValueError:
            return [None]


class CalendarioPreprocessor(Preprocessor[list[Any], IcsEvent]):
    """Turn weekly portal payloads into dated events for one zone.

    Args:
        municipality: config param naming the municipality slug, blamed
            when the portal has no real calendar for it.
        area: config param naming the zone tab. Required in effect
            when the municipality publishes several zones; the
            published zones are offered as suggestions.
    """

    def __init__(self, municipality: str = "municipality", area: str = "area"):
        self._municipality = municipality
        self._area = area

    def __call__(
        self,
        records: list[Any],
        source: "BaseSource | None" = None,
    ) -> list[IcsEvent]:
        params = source.params if source is not None else {}
        municipality = params.get(self._municipality)
        wanted = " ".join(str(params.get(self._area) or "").split())

        weeks = [data for payload in records if (data := _calendar_data(payload))]
        if not weeks or all(week.get("noActiveCalendars") for week in weeks):
            raise SourceArgumentNotFound(
                self._municipality,
                municipality,
                "Idealservice has no active collection calendar for this "
                "municipality on serviziambientali.idealservice.it, or "
                "the name does not match the one on the portal.",
            )

        tabs: dict[str, list[dict[str, Any]]] = {}
        for week in weeks:
            for calendar in week.get("calendari") or []:
                if calendar.get("name") == _SWEEPING:
                    continue
                for tab in calendar.get("tabs") or []:
                    name = " ".join(str(tab.get("name") or "").split())
                    if name.lower() in _PLACEHOLDER_TABS:
                        continue
                    tabs.setdefault(name, []).extend(tab.get("data") or [])
        if not tabs:
            raise SourceArgumentNotFound(
                self._municipality,
                municipality,
                "Idealservice publishes only a placeholder or street-"
                "sweeping calendar for this municipality, no dated "
                "collection calendar yet.",
            )

        if wanted:
            match = next(
                (name for name in tabs if name.lower() == wanted.lower()), None
            )
            if match is None:
                raise SourceArgumentNotFoundWithSuggestions(
                    self._area, wanted, sorted(tabs)
                )
            selected = [match]
        elif len(tabs) == 1:
            selected = list(tabs)
        else:
            raise SourceArgumentNotFoundWithSuggestions(
                self._area, wanted, sorted(tabs)
            )

        events: set[IcsEvent] = set()
        for name in selected:
            for day in tabs[name]:
                raw_date = str(day.get("date") or "")[:10]
                try:
                    date = datetime.date.fromisoformat(raw_date)
                except ValueError:
                    _LOGGER.warning("Skipping malformed Idealservice day: %r", day)
                    continue
                for waste in day.get("wastes") or []:
                    events.add(IcsEvent(date, str(waste)))
        return sorted(events, key=lambda event: (event.date, event.title))
