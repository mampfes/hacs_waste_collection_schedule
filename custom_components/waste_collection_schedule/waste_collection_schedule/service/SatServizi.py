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
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

API_URL = "https://www.satservizi.org/wp-json/infofactory/v1/connections"

# SAT publishes one calendar year at a time and the next year's rules can
# appear late. Warn this far ahead of a waste type's last published rule
# so an expiring calendar is visible in the log (and, when it empties,
# in the repair issue) instead of silently running out.
EXPIRY_WARNING_DAYS = 30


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


def _warn_expiring(rules: list[dict[str, Any]], today: datetime.date) -> None:
    """Warn about waste types whose published rules run out soon.

    A type is expiring when its latest ``day_to`` across all its rules
    (seasonal sub-rules included) is within ``EXPIRY_WARNING_DAYS`` and
    no successor rule extends it. That covers both the whole calendar
    expiring at year end and a single type disappearing while the rest
    were already renewed. Types that ended long ago are not reported:
    they are history, not news.
    """
    latest: dict[str, datetime.date] = {}
    for rule in rules:
        try:
            end = datetime.date.fromisoformat(str(rule["day_to"]))
        except (KeyError, TypeError, ValueError):
            continue
        label = " ".join(str(rule.get("garbage") or "").split())
        if label and end > latest.get(label, datetime.date.min):
            latest[label] = end
    horizon = today + datetime.timedelta(days=EXPIRY_WARNING_DAYS)
    expiring = sorted(
        (end, label)
        for label, end in latest.items()
        if today - datetime.timedelta(days=EXPIRY_WARNING_DAYS) <= end <= horizon
    )
    if expiring:
        _LOGGER.warning(
            "SAT rules expire soon with no successor published yet: %s. "
            "SAT may not have published the next calendar yet; collections "
            "for these types will stop appearing after those dates.",
            ", ".join(
                f"{label} (last rule {end.isoformat()})" for end, label in expiring
            ),
        )


def _description(rule: dict[str, Any]) -> str | None:
    """Put-out window and SAT notes for the calendar event description.

    ``time_from``/``time_to`` are the put-out window (e.g. 20:00-24:00);
    an all-day 00:00-24:00 window carries no information and is omitted.
    ``notes`` is free text SAT publishes with the rule.
    """
    parts = []
    start = str(rule.get("time_from") or "")[:5]
    end = str(rule.get("time_to") or "")[:5]
    if start and end and (start, end) != ("00:00", "24:00"):
        parts.append(f"Esporre dalle {start} alle {end}")
    notes = " ".join(str(rule.get("notes") or "").split())
    if notes:
        parts.append(_repair(notes))
    return ". ".join(parts) or None


class ConnectionsPreprocessor(Preprocessor[list[dict[str, Any]], IcsEvent]):
    """Expand SAT connection rules into calendar events.

    Each event carries the waste label as title and the put-out window
    plus any SAT notes as description, which ``ICSTransformer`` carries
    onto the collection.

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
    ) -> list[IcsEvent]:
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

        selected_rules = [
            rule
            for rule in records
            if _repair(str(rule.get("type_id") or "")) == selected
        ]
        _warn_expiring(selected_rules, datetime.date.today())
        rows = {
            IcsEvent(
                day,
                " ".join(str(rule.get("garbage") or "").split()),
                description=_description(rule),
            )
            for rule in selected_rules
            for day in _rule_dates(rule)
        }
        return sorted(rows)
