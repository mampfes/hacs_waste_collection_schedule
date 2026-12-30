"""AMA Roma (Rome, Italy) collection calendar.

The calendar page on amaroma.it (``/it/servizi/calendario-svuotamento-
contenitori``) reads a public endpoint::

    GET /api/v0/differenziata?via=<street>&civico=<house number>

No account or key is needed. The answer groups the address's rounds by
collection system (``PAP`` door-to-door, ``RACC_STRAD_NEW`` street bins,
and dual variants). Each row is one weekly round: waste fraction
(``DESCR_FRAZIONE``), ISO weekday (``GIORNO_RACCOLTA``, ``"1"`` Monday to
``"7"`` Sunday), the put-out deadline for door-to-door rounds
(``CALENDAR_ESP`` / ``ORARIO_FINE_ESP``) and the emptying window
(``ORA_INIZIO`` / ``ORA_FINE``, ``HHMMSS``).

AMA publishes only the weekly rhythm, read live per address: if AMA moves
a street's days, the next fetch sees it. Public holidays and strikes are
not included, because AMA does not publish them in this calendar.
``PRIMA_DATA_SERV`` does not help either: it is the fraction's next weekday
counted from the day of the request, and it names 25 December as well.
"""

import logging
from typing import TYPE_CHECKING, Any

from waste_collection_schedule import recurrence
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.preprocessors import Preprocessor
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

API_URL = "https://www.amaroma.it/api/v0/differenziata"

# Collection-system sections of the response, in display order.
SECTIONS = ("PAP", "DUALE_PAP", "PAP_DUALE_STRAD", "RACC_STRAD", "RACC_STRAD_NEW")

# Weeks of concrete dates expanded from the weekly rhythm per fetch.
WEEKS = 26


def _hhmm(value: Any) -> str | None:
    text = str(value or "").strip()
    if len(text) >= 4 and text[:4].isdigit():
        return f"{text[:2]}:{text[2:4]}"
    return None


def _description(row: dict[str, Any]) -> str | None:
    """Put-out deadline (door-to-door) or emptying window (street bins)."""
    calendar_esp = str(row.get("CALENDAR_ESP") or "").strip()
    if calendar_esp:
        return f"Esporre {calendar_esp.lower()}"
    expose_by = str(row.get("ORARIO_FINE_ESP") or "").strip()
    if expose_by:
        return f"Esporre entro le ore {expose_by}"  # codespell:ignore ore
    start, end = _hhmm(row.get("ORA_INIZIO")), _hhmm(row.get("ORA_FINE"))
    if start and end:
        return f"Svuotamento dalle {start} alle {end}"
    return None


class DifferenziataPreprocessor(Preprocessor[dict[str, Any], IcsEvent]):
    """Expand AMA's weekly rounds into dated events.

    Args:
        street: config param naming the street, blamed when AMA has no
            calendar for the address.
    """

    def __init__(self, street: str = "street"):
        self._street = street

    def __call__(
        self,
        payload: dict[str, Any],
        source: "BaseSource | None" = None,
    ) -> list[IcsEvent]:
        params = source.params if source is not None else {}
        results = payload.get("result") or []
        result = results[0] if results else {}
        rows = [
            row
            for section in SECTIONS
            for row in (result.get(section) or [])
            if isinstance(row, dict)
        ]
        if not rows:
            messages = {
                str(entry.get("MESSAGE")).strip()
                for entry in (result.get("RESPONSE") or [])
                if isinstance(entry, dict)
                and entry.get("MESSAGE")
                and entry.get("ESITO") != "OK"
            }
            hint = "; ".join(sorted(messages)) or (
                "AMA has no collection calendar for this address. Check "
                "the street name and house number as written on amaroma.it."
            )
            raise SourceArgumentNotFound(self._street, params.get(self._street), hint)

        events: set[IcsEvent] = set()
        for row in rows:
            label = " ".join(str(row.get("DESCR_FRAZIONE") or "").split())
            weekday = str(row.get("GIORNO_RACCOLTA") or "").strip()
            if not label or not weekday.isdigit() or not 1 <= int(weekday) <= 7:
                _LOGGER.warning("Skipping malformed AMA round: %r", row)
                continue
            description = _description(row)
            start = recurrence.next_weekday(int(weekday) - 1)
            for day in recurrence.recurring(start, recurrence.WEEKLY, WEEKS):
                events.add(IcsEvent(day, label, description=description))
        return sorted(events, key=lambda event: (event.date, event.title))
