import re

import requests
from bs4 import BeautifulSoup
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service.ICS import ICS

TITLE = "Coburg Entsorgungs- und Baubetrieb CEB"
DESCRIPTION = "Source for Coburg Entsorgungs- und Baubetrieb CEB."
URL = "https://www.ceb-coburg.de/"
TEST_CASES = {
    "Kanalstraße (Seite HUK)": {"street": "Kanalstraße, Seite HUK"},
    "Plattenäcker": {"street": "Plattenäcker"},
    "Rother Weg": {"street": "Rother Weg"},
    "Rother Weg 2027": {"street": "Rother Weg 2027"},
}

ICON_MAP = {
    "Schwarz": Icons.GENERAL_WASTE,
    "Grün": Icons.PAPER,
    "Gelb": Icons.RECYCLING,
}

API_URL = "https://abfuhrkalender.ceb-coburg.de/"
# per-year pages, e.g. "Rother Weg 2026" or "Plattenäcker 2, 3 - Jahr 2027"
YEAR_SUFFIX = re.compile(r"(?:\s+-\s+Jahr)?\s+\d{4}$")


class Source:
    def __init__(self, street: str):
        self._street: str = street
        self._ics = ICS()

    def _get_supported_street_map(self) -> dict[str, str]:
        r = requests.get(API_URL, timeout=30)
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")
        streets: dict[str, str] = {}

        streets_ul = soup.select_one("ul#mntc_streets")
        if not streets_ul:
            return streets

        for a in streets_ul.select("a.street[href]"):
            name = a.get_text(strip=True)
            href = a["href"]
            if name and href:
                streets[name] = href

        return streets

    def _create_collection(self, d, text: str) -> Collection:
        s = text.lower()

        if "grün" in s:
            t = "Grün"
        elif "schwarz" in s:
            t = "Schwarz"
        elif "gelb" in s:
            t = "Gelb"
        else:
            t = text.strip()

        return Collection(
            date=d,
            t=t,
            icon=ICON_MAP.get(t),
        )

    def fetch(self) -> list[Collection]:
        street_map = self._get_supported_street_map()

        if self._street in street_map:
            street_paths = [street_map[self._street]]
        else:
            # match the base name against all per-year pages of that street
            street_paths = [
                path
                for name, path in street_map.items()
                if YEAR_SUFFIX.sub("", name) == self._street
            ]

        if not street_paths:
            raise SourceArgumentNotFoundWithSuggestions(
                "street",
                self._street,
                sorted({YEAR_SUFFIX.sub("", name) for name in street_map}),
            )

        entries: list[Collection] = []
        ics_found = False

        for street_path in street_paths:
            base_url = f"{API_URL.rstrip('/')}{street_path}"

            for param in ("getCalendarDates", "getCalendarDatesNextyear"):
                r = requests.get(base_url, params={param: 1}, timeout=30)
                r.raise_for_status()

                # per-year pages return an HTML page for the other year
                if "BEGIN:VCALENDAR" not in r.text:
                    continue
                ics_found = True

                for d, text in self._ics.convert(r.text):
                    entries.append(self._create_collection(d, text))

        if not ics_found:
            raise Exception(f"No ICS calendar returned for street '{self._street}'")

        if not entries:
            raise SourceArgumentNotFound("street", self._street)

        unique = {(e.date, e.type): e for e in entries}
        return sorted(unique.values(), key=lambda e: e.date)
