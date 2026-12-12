import re
import unicodedata
from html import unescape

import requests
from waste_collection_schedule import Collection  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service.ICS import ICS

TITLE = "Landkreis Erlangen-Höchstadt"
DESCRIPTION = "Source for Landkreis Erlangen-Höchstadt."
URL = "https://www.erlangen-hoechstadt.de/"
TEST_CASES = {
    "Höchstadt": {"city": "Höchstadt", "street": "Böhmerwaldstraße"},
    "Brand": {"city": "Eckental", "street": "Eckenhaid, Amselweg"},
    "Ortsteile": {"city": "Wachenroth", "street": "Ort inkl. aller Ortsteile"},
    "Hemhofen": {"city": "Hemhofen", "street": "Hemhofen"},
    "Legacy uppercase": {"city": "HEMHOFEN", "street": "HEMHOFEN"},
}

PARAM_TRANSLATIONS = {
    "de": {
        "city": "Ort",
        "street": "Straße",
    }
}

CAL_PAGE_URL = "https://www.erlangen-hoechstadt.de/Aktuelles/Abfallkalender/"
AUTOCOMPLETE_URL = "https://www.erlangen-hoechstadt.de/output/autocomplete.php"
ICS_URL = "https://www.erlangen-hoechstadt.de/output/options.php"


class Source:
    def __init__(self, city, street):
        self._city = city
        self._street = street
        self._ics = ICS()

    @staticmethod
    def _normalize(value: str) -> str:
        # The server itself only matches ASCII-transliterated names, so do the
        # same locally to make arguments independent of umlaut spelling.
        value = unicodedata.normalize("NFKD", value)
        value = "".join(char for char in value if not unicodedata.combining(char))
        return value.replace("ß", "ss").casefold().strip()

    def _get_locid(self) -> str:
        r = requests.get(CAL_PAGE_URL)
        r.raise_for_status()
        select = re.search(
            r'<select name="locid".*?</select>', r.text, re.IGNORECASE | re.DOTALL
        )
        if not select:
            raise ValueError("Could not find location dropdown on calendar page")
        options = re.findall(
            r'<option value="([^"]+)"[^>]*>([^<]+)</option>', select.group(0)
        )
        locations = {unescape(name).strip(): locid for locid, name in options}
        normalized = {self._normalize(name): locid for name, locid in locations.items()}
        locid = normalized.get(self._normalize(self._city))
        if locid is None:
            raise SourceArgumentNotFoundWithSuggestions(
                "city", self._city, sorted(locations)
            )
        return locid

    def _get_streets(self, locid: str) -> list[tuple[str, str]]:
        r = requests.get(
            AUTOCOMPLETE_URL,
            params={
                "out": "json",
                "type": "abto",
                "mode": "",
                "select": "2",
                "refid": locid,
                "term": "",
            },
            headers={"Referer": CAL_PAGE_URL},
        )
        r.raise_for_status()
        return [(item[0], item[1]) for item in r.json()]

    def _get_pois(self, streets: list[tuple[str, str]]) -> str:
        street = self._normalize(self._street)
        candidates: list[tuple[str, str]] = []
        for pois, label in streets:
            # labels look like "Street (City)"
            name = label.rsplit(" (", 1)[0] if label.endswith(")") else label
            normalized_label = self._normalize(label)
            normalized_name = self._normalize(name)
            if street in (normalized_label, normalized_name):
                return pois
            if street in normalized_label or street in normalized_name:
                candidates.append((pois, label))
        if len(candidates) == 1:
            return candidates[0][0]
        suggestions = [label for _, label in (candidates or streets)]
        raise SourceArgumentNotFoundWithSuggestions("street", self._street, suggestions)

    def fetch(self) -> list[Collection]:
        locid = self._get_locid()
        pois = self._get_pois(self._get_streets(locid))

        r = requests.get(ICS_URL, params={"ModID": "48", "call": "ical", "pois": pois})
        r.raise_for_status()
        r.encoding = "utf-8"
        dates = self._ics.convert(r.text)

        entries = []
        for d in dates:
            entries.append(Collection(d[0], d[1]))
        return entries
