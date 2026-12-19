"""SAT Servizi Ambientali Territoriali (province of Savona, Italy).

The collection calendar on satservizi.org reads dated rules from a public
WordPress endpoint::

    GET /wp-json/infofactory/v1/connections?location_id=<municipality>

Each rule says which waste type is put out in which collection area
(``type_id``, e.g. ``"UD"`` or ``"UD centro storico"``) on which days,
between ``day_from`` and ``day_to``. The dates are the put-out days shown
by the SAT calendar. ``day_type`` says how ``days`` is read:

- ``DOW``: ISO weekdays, ``"1"`` (Monday) to ``"7"`` (Sunday).
- ``DOM``: days of the month, ``"1"`` to ``"31"``.
- ``WOM``: ``"<week>-<weekday>"`` pairs, e.g. ``"1-2"`` and ``"3-2"`` for
  the first and third Tuesday of the month.

``ROW`` also occurs (Calizzano's winter paper round). The SAT website's own
calendar script does not implement it, and the printed Calizzano calendar
lists fortnightly Thursdays that do not match a week-of-month reading, so
``ROW`` rules are skipped with a warning rather than turned into dates we
cannot verify. Unknown ``day_type`` values are skipped the same way.

A municipality with several collection areas needs the user to pick one:
the preprocessor raises the usual argument errors, listing the areas the
API publishes, instead of mixing every area's rounds together. A
municipality SAT has not published a calendar for answers with an empty
list (or a 404, which the source's ``ArgumentGuard`` turns into the same
argument error).
"""

import datetime
import logging
import unicodedata
from typing import TYPE_CHECKING, Any

from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.preprocessors import Preprocessor

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

API_URL = "https://www.satservizi.org/wp-json/infofactory/v1/connections"


def _repair(text: str) -> str:
    """Undo UTF-8-decoded-as-Latin-1 mojibake in an area name, for display.

    At least one published area (Sassello) arrives as
    ``"UD raccolta di prossimitÃ\\xa0"``. The repaired spelling is what a
    user would type, and matching below accepts either form.
    """
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def _normalise(text: Any) -> str:
    """A comparison key: repaired, accent-free, case- and spacing-insensitive."""
    repaired = _repair(str(text or ""))
    decomposed = unicodedata.normalize("NFKD", repaired)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(plain.casefold().split())


def _rule_dates(rule: dict[str, Any]) -> list[datetime.date]:
    """The put-out dates one rule produces, from today to its ``day_to``."""
    try:
        start = max(
            datetime.date.fromisoformat(str(rule["day_from"])),
            datetime.date.today(),
        )
        end = datetime.date.fromisoformat(str(rule["day_to"]))
        days = [str(day).strip() for day in rule["days"]]
    except (KeyError, TypeError, ValueError):
        _LOGGER.warning("Skipping malformed SAT rule: %r", rule)
        return []
    if end < start:
        return []

    day_type = str(rule.get("day_type") or "").strip().upper()
    if day_type in ("DOW", "DOM"):
        wanted = {int(day) for day in days if day.isdigit()}

        def matches(day: datetime.date) -> bool:
            return (day.isoweekday() if day_type == "DOW" else day.day) in wanted

    elif day_type == "WOM":
        pairs = set()
        for entry in days:
            week, _, weekday = entry.partition("-")
            if week.isdigit() and weekday.isdigit():
                pairs.add((int(week), int(weekday)))

        def matches(day: datetime.date) -> bool:
            return ((day.day - 1) // 7 + 1, day.isoweekday()) in pairs

    else:
        _LOGGER.warning(
            "Skipping SAT rule with unsupported day_type %r: %r", day_type, rule
        )
        return []

    dates = []
    day = start
    while day <= end:
        if matches(day):
            dates.append(day)
        day += datetime.timedelta(days=1)
    return dates


class ConnectionsPreprocessor(
    Preprocessor[list[dict[str, Any]], "tuple[datetime.date, str]"]
):
    """Expand SAT connection rules into ``(date, waste label)`` rows.

    Args:
        municipality: config param naming the municipality, blamed when SAT
            publishes no calendar for it.
        area: config param naming the collection area (the API's
            ``type_id``). Required in effect when the municipality has
            several areas; the published areas are offered as suggestions.
    """

    def __init__(self, municipality: str = "municipality", area: str = "area"):
        self._municipality = municipality
        self._area = area

    def __call__(
        self,
        records: list[dict[str, Any]],
        source: "BaseSource | None" = None,
    ) -> list[tuple[datetime.date, str]]:
        params = source.params if source is not None else {}
        municipality = params.get(self._municipality)
        if not records:
            raise SourceArgumentNotFound(
                self._municipality,
                municipality,
                "SAT has not published a collection calendar for this "
                "municipality yet, or the name does not match the one on "
                "satservizi.org.",
            )

        areas = sorted({_repair(str(rule.get("type_id") or "")) for rule in records})
        wanted = params.get(self._area)
        selected: str | None
        if wanted in (None, ""):
            if len(areas) > 1:
                raise SourceArgumentRequiredWithSuggestions(
                    self._area,
                    "this municipality has several collection areas",
                    areas,
                )
            selected = areas[0] if areas else ""
        else:
            selected = next(
                (area for area in areas if _normalise(area) == _normalise(wanted)),
                None,
            )
            if selected is None:
                raise SourceArgumentNotFoundWithSuggestions(self._area, wanted, areas)

        rows = {
            (day, " ".join(str(rule.get("garbage") or "").split()))
            for rule in records
            if _repair(str(rule.get("type_id") or "")) == selected
            for day in _rule_dates(rule)
        }
        return sorted(rows)
