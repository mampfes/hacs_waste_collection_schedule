"""Read SMND street-based waste collection rules from PDF text."""

from __future__ import annotations

import datetime
import re
import unicodedata
from typing import Any

from waste_collection_schedule import recurrence
from waste_collection_schedule.preprocessors import Schedule

DAYS = (
    "Lundi",
    "Mardi",
    "Mercredi",
    "Jeudi",
    "Vendredi",
    "Samedi",
    "Dimanche",
)

DAY_PATTERN = "|".join(DAYS)

ROW_PATTERN = re.compile(
    rf"^(?P<street>.+?)\s+"
    rf"(?P<general>{DAY_PATTERN})\s+"
    rf"(?P<recycling>{DAY_PATTERN})\s+"
    rf"s\.\s*(?P<parity>paire|impaire)\s*$",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    """Normalize street names, accents and capitalization."""

    text = unicodedata.normalize("NFKD", text.casefold())

    text = "".join(char for char in text if not unicodedata.combining(char))

    match = re.match(r"^(.+?)\s*\((.+?)\)$", text)

    if match:
        name, street_type = match.groups()
        text = f"{street_type} {name}"

    return " ".join(text.split())


def extract_schedules(
    text: str,
    street: str,
    start: datetime.date | None = None,
) -> list[Schedule]:
    """Extract collection schedules for one street."""

    start = start or datetime.date.today()
    wanted = normalize(street)

    for line in text.splitlines():
        match = ROW_PATTERN.match(line.strip())

        if not match:
            continue

        street_name = normalize(match.group("street"))

        if wanted != street_name:
            continue

        general_day = recurrence.weekday(match.group("general"))

        recycling_day = recurrence.weekday(match.group("recycling"))

        if general_day is None or recycling_day is None:
            raise ValueError("Invalid collection weekday")

        parity = "even" if match.group("parity").lower() == "paire" else "odd"

        return [
            Schedule(
                key="Ordures ménagères",
                start=recurrence.next_weekday(
                    general_day,
                    on_or_after=start,
                ),
                count=60,
            ),
            Schedule(
                key="Bac jaune",
                start=recurrence.next_weekday(
                    recycling_day,
                    on_or_after=start,
                ),
                count=60,
                iso_week_parity=parity,
            ),
        ]

    raise ValueError(f"Street '{street}' not found in SMND PDF")


def street_schedules(
    text: str,
    source: Any = None,
) -> list[Schedule]:
    """Read street parameter from the configured source."""

    if source is None:
        raise ValueError("Source is required")

    street = source.params["street"]

    return extract_schedules(
        text=text,
        street=street,
    )
