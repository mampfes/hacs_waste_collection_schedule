import datetime
import re
import unicodedata

import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)

TITLE = "Abfall-App (Softwareentwicklung Roth)"
DESCRIPTION = "Source for the Abfall-Apps by Softwareentwicklung Roth (Donnersbergkreis, Landkreis Kaiserslautern)."
URL = "https://abfallapp.softwareentwicklung-roth.de"
COUNTRY = "de"
SOURCE_CODEOWNERS = ["@Till890"]

EXTRA_INFO = [
    {
        "title": "Donnersbergkreis",
        "url": "https://www.donnersberg.de",
        "country": "de",
        "default_params": {"landkreis": "KIB"},
    },
    {
        "title": "Landkreis Kaiserslautern",
        "url": "https://www.kaiserslautern-kreis.de",
        "country": "de",
        "default_params": {"landkreis": "KL"},
    },
]

TEST_CASES = {
    "Donnersbergkreis, Stetten": {"landkreis": "KIB", "ort": "Stetten"},
    "Donnersbergkreis, Albisheim": {"landkreis": "KIB", "ort": "Albisheim"},
    "Donnersbergkreis, Kirchheimbolanden, Alte B 40": {
        "landkreis": "KIB",
        "ort": "Kirchheimbolanden",
        "strasse": "Alte B 40",
    },
    "Landkreis Kaiserslautern, Baalborn, Bergstraße": {
        "landkreis": "KL",
        "ort": "Baalborn",
        "strasse": "Bergstraße",
    },
}

ICON_MAP = {
    "Restabfall": Icons.GENERAL_WASTE,
    "Bioabfall": Icons.ORGANIC,
    "Papier": Icons.PAPER,
    "GelberSack": Icons.PLASTIC_PACKAGING,
    "GelbeTonne": Icons.PLASTIC_PACKAGING,
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "Use `KIB` for Donnersbergkreis or `KL` for Landkreis Kaiserslautern, and the town (Ort) exactly as listed in the Abfall-App. Towns that are split into streets in the app (e.g. Kirchheimbolanden, Rockenhausen, Eisenberg, Winnweiler) also need the street (Straße).",
    "de": "`KIB` für den Donnersbergkreis oder `KL` für den Landkreis Kaiserslautern, dazu den Ort so, wie er in der Abfall-App steht. Orte, die in der App nach Straßen aufgeteilt sind (z. B. Kirchheimbolanden, Rockenhausen, Eisenberg, Winnweiler), brauchen zusätzlich die Straße.",
}

PARAM_TRANSLATIONS = {
    "en": {"landkreis": "District", "ort": "Town", "strasse": "Street"},
    "de": {"landkreis": "Landkreis", "ort": "Ort", "strasse": "Straße"},
}

PARAM_DESCRIPTIONS = {
    "en": {
        "landkreis": "KIB (Donnersbergkreis) or KL (Landkreis Kaiserslautern)",
        "ort": "Town as listed in the Abfall-App",
        "strasse": "Only needed for towns that are split into streets",
    },
    "de": {
        "landkreis": "KIB (Donnersbergkreis) oder KL (Landkreis Kaiserslautern)",
        "ort": "Ort wie in der Abfall-App",
        "strasse": "Nur für Orte, die nach Straßen aufgeteilt sind",
    },
}

API_BASE = "https://abfallapp.softwareentwicklung-roth.de/{year}/{landkreis}/"
FIRST_API_YEAR = 2025
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "hacs_waste_collection_schedule (softwareentwicklung_roth_de)",
}
# The provider asked to query at most once a week; schedules rarely change.
REFRESH_INTERVAL = datetime.timedelta(days=7)
TIMEOUT = 30


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = value.replace("ß", "ss")
    value = re.sub(r"str(\.|asse)\b", "str", value)
    return re.sub(r"[^a-z0-9]", "", value)


def _find(entries: list[dict], argument: str, value: str) -> dict:
    wanted = _normalize(value)
    for entry in entries:
        if _normalize(entry.get("name", "")) == wanted:
            return entry
    raise SourceArgumentNotFoundWithSuggestions(
        argument, value, [e["name"] for e in entries if e.get("name")]
    )


def _href(entry: dict, link: str) -> str | None:
    return entry.get("_links", {}).get(link, {}).get("href")


class Source:
    def __init__(self, landkreis: str, ort: str, strasse: str | None = None):
        self._landkreis = landkreis.strip().upper()
        self._ort = ort
        self._strasse = strasse
        self._session = requests.Session()
        self._session.headers.update(HEADERS)
        self._cache: list[Collection] | None = None
        self._cache_time: datetime.datetime | None = None

    def _get(self, url: str):
        r = self._session.get(url, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    def _get_orte(self) -> list[dict]:
        # The year in the path changes with each app release; older paths stay
        # valid. Try the newest year first and fall back to older ones.
        last_error: Exception | None = None
        for year in range(datetime.date.today().year + 1, FIRST_API_YEAR - 1, -1):
            url = API_BASE.format(year=year, landkreis=self._landkreis)
            try:
                orte = self._get(url)
            except (requests.RequestException, ValueError) as e:
                last_error = e
                continue
            if isinstance(orte, list) and orte:
                return orte
        if isinstance(last_error, requests.HTTPError):
            raise SourceArgumentNotFound(
                "landkreis", self._landkreis, "use KIB or KL."
            ) from last_error
        raise Exception(f"No data found for landkreis {self._landkreis}")

    def _fetch(self) -> list[Collection]:
        entry = _find(self._get_orte(), "ort", self._ort)

        strassen_url = _href(entry, "strassen")
        if strassen_url:
            strassen = self._get(strassen_url)
            if not self._strasse:
                raise SourceArgumentRequiredWithSuggestions(
                    "strasse",
                    f"{entry['name']} is split into streets",
                    [s["name"] for s in strassen if s.get("name")],
                )
            entry = _find(strassen, "strasse", self._strasse)

        kalender_url = _href(entry, "muellkalender")
        if not kalender_url:
            raise Exception(f"No calendar link for {entry.get('name')}")

        namen: dict[str, str] = {}
        muellarten_url = _href(entry, "muellarten")
        if muellarten_url:
            try:
                for art in self._get(muellarten_url):
                    if art.get("muellart_id") and art.get("name_de"):
                        namen[art["muellart_id"]] = art["name_de"]
            except (requests.RequestException, ValueError):
                pass  # fall back to the raw ids

        entries = []
        for termin in self._get(kalender_url):
            try:
                date = datetime.date.fromisoformat(termin["datum"])
            except (KeyError, TypeError, ValueError):
                continue
            art_id = termin.get("muellart_id", "")
            entries.append(
                Collection(
                    date=date,
                    t=namen.get(art_id, art_id),
                    icon=ICON_MAP.get(art_id),
                )
            )
        return entries

    def fetch(self) -> list[Collection]:
        now = datetime.datetime.now()
        if (
            self._cache is not None
            and self._cache_time is not None
            and now - self._cache_time < REFRESH_INTERVAL
        ):
            return self._cache
        entries = self._fetch()
        self._cache = entries
        self._cache_time = now
        return entries
