"""Source for Gemeinde Muttenz, Switzerland."""

import html
import json
import re
from datetime import date, datetime, timedelta
from io import BytesIO
from urllib.parse import urljoin

import requests
from dateutil.rrule import FR, MO, SA, SU, TH, TU, WE, WEEKLY, rrule
from pypdf import PdfReader
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)

TITLE = "Gemeinde Muttenz"
DESCRIPTION = "Source for waste collection services in Muttenz, Switzerland."
URL = "https://www.muttenz.ch"
COUNTRY = "ch"

# Public events table (town-wide special collections, e.g. Papiersammlung,
# Gruenabfuhr, Kunststoffsammlung, ...). No login/address needed.
EVENTS_URL = "https://www.muttenz.ch/abfalldaten"

# The regular household/commercial refuse collection ("Haus- und
# Gewerbekehrichtabfuhr") is *not* published as a list of dates. It runs
# once a week, on a weekday that depends on where in Muttenz an address is
# (currently a simple north/south split around Prattelerstrasse /
# St.-Jakob-Strasse, described in the yearly "Abfallkalender" PDF).
#
# The weekly dates are projected from the weekday the user configures. That
# weekday is checked against the official "Abfallkalender" (resolved on every
# fetch() via the "Aktueller Abfallkalender" link on this stable info page)
# only if the calendar lists weekdays per zone. The 2027 calendar does not, in
# which case any weekday name is accepted and users must confirm the weekday
# for their address in the official calendar.
INFO_PAGE_URL = "https://www.muttenz.ch/_rte/regelmaessigeranlass/855"

WEEKDAY_RRULE = {
    "Montag": MO,
    "Dienstag": TU,
    "Mittwoch": WE,
    "Donnerstag": TH,
    "Freitag": FR,
    "Samstag": SA,
    "Sonntag": SU,
}
GERMAN_WEEKDAYS = list(WEEKDAY_RRULE.keys())

# TEST_CASES use weekdays that were listed in earlier calendars. fetch()
# checks the weekday against the official calendar only if that calendar lists
# weekdays per zone (the 2027 one does not).
TEST_CASES = {
    "Dienstag": {"zone": "Dienstag"},
    "Mittwoch": {"zone": "Mittwoch"},
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": (
        "The regular household/commercial refuse collection ('Haus- und "
        "Gewerbekehrichtabfuhr') runs once a week, on a fixed German "
        "weekday that depends on where in Muttenz you live. The weekly "
        "dates are projected from the weekday you enter. The source checks "
        "that weekday against the official 'Abfallkalender' only if the "
        "calendar lists weekdays per zone (the 2027 calendar does not), so "
        "please confirm the weekday for your address in the official "
        "calendar linked from https://www.muttenz.ch/abfalldaten, then "
        "enter that German weekday name (e.g. 'Dienstag' or 'Mittwoch') "
        "here."
    ),
    "de": (
        "Die reguläre Haus- und Gewerbekehrichtabfuhr erfolgt einmal pro "
        "Woche an einem fixen Wochentag, der davon abhängt, wo in Muttenz "
        "Sie wohnen. Die wöchentlichen Termine werden aus dem eingegebenen "
        "Wochentag berechnet. Der Wochentag wird nur dann mit dem "
        "offiziellen Abfallkalender abgeglichen, wenn dieser die "
        "Wochentage pro Zone auflistet (der Kalender 2027 tut das nicht). "
        "Bitte prüfen Sie den Wochentag für Ihre Adresse im offiziellen "
        "Abfallkalender, verlinkt ab https://www.muttenz.ch/abfalldaten, "
        "und geben Sie ihn (z.B. 'Dienstag' oder 'Mittwoch') hier ein."
    ),
}

PARAM_TRANSLATIONS = {
    "en": {"zone": "Collection weekday"},
    "de": {"zone": "Abfuhrtag"},
}

PARAM_DESCRIPTIONS = {
    "en": {
        "zone": (
            "The German weekday name of your regular refuse collection day "
            "(e.g. 'Dienstag' or 'Mittwoch'). Weekly dates are projected "
            "from it. It is only checked against the official calendar if "
            "the calendar lists weekdays per zone (the 2027 one does not), "
            "so confirm the weekday for your address in the official "
            "calendar."
        )
    },
    "de": {
        "zone": (
            "Der deutsche Wochentagsname Ihres regulären "
            "Kehrichtabfuhrtags (z.B. 'Dienstag' oder 'Mittwoch'). Die "
            "wöchentlichen Termine werden daraus berechnet. Er wird nur "
            "dann mit dem offiziellen Kalender abgeglichen, wenn dieser "
            "die Wochentage pro Zone auflistet (der Kalender 2027 tut das "
            "nicht). Bitte prüfen Sie den Wochentag für Ihre Adresse im "
            "offiziellen Kalender."
        )
    },
}

# Regular weekly refuse collection label.
KEHRICHT_LABEL = "Kehrichtabfuhr"

# How far into the future to generate the weekly recurring Kehrichtabfuhr.
WEEKLY_HORIZON_DAYS = 365

_ICON_KEYWORDS = {
    "kehricht": Icons.GENERAL_WASTE,
    "papier": Icons.PAPER,
    "gruen": Icons.GARDEN,
    "grün": Icons.GARDEN,
    "kunststoff": Icons.PLASTIC_PACKAGING,
    "altmetall": Icons.METAL,
    "haeckel": Icons.GARDEN,
    "häcksel": Icons.GARDEN,
    "sonderabfall": Icons.HAZARDOUS,
    "weihnachtsbaum": Icons.CHRISTMAS_TREE,
    "umwelttag": Icons.EVENT,
}

_TAG_RE = re.compile(r"<[^>]+>")
_DATE_RE = re.compile(r"\d{2}\.\d{2}\.\d{4}")
_DATA_ENTITIES_RE = re.compile(r'data-entities="([^"]*)"')

# Finds the link to the *current* year's Abfallkalender on the stable info
# page. The link either points directly to a PDF or (since Dec 2026) to a
# publication page that in turn links to the PDF via "/_doc/<id>".
_CALENDAR_LINK_RE = re.compile(
    r'href="([^"]+)"[^>]*>\s*Aktueller(?:&nbsp;|\s)+Abfallkalender',
    re.IGNORECASE,
)
_DOC_LINK_RE = re.compile(r'href="([^"]*(?:/_doc/\d+|\.pdf))"', re.IGNORECASE)

# Isolates the "Haus- und Gewerbekehricht" info block in the extracted PDF
# text, up to the start of the next bin-type paragraph.
_KEHRICHT_BLOCK_RE = re.compile(
    r"Haus-\s*und\s*Gewerbekehricht(.*?)(?:\n(?:Grünabfuhr|Altmetallabfuhr|Papier)\s)",
    re.DOTALL,
)

_WEEKDAY_ALTERNATION = "|".join(GERMAN_WEEKDAYS)
_WEEKDAY_PAIR_RE = re.compile(
    rf"({_WEEKDAY_ALTERNATION}):\s*(.+?)(?=(?:{_WEEKDAY_ALTERNATION}):|\Z)",
    re.DOTALL,
)


def _strip_tags(value: str) -> str:
    return _TAG_RE.sub("", value).strip()


def _normalize_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _icon_for(name: str) -> Icons | None:
    lname = name.lower()
    for keyword, icon in _ICON_KEYWORDS.items():
        if keyword in lname:
            return icon
    return None


def _current_kehricht_zones() -> dict[str, str] | None:
    """Try to discover this year's Kehrichtabfuhr weekday/zone split live.

    Resolves the "Aktueller Abfallkalender" link from the stable info page
    (possibly via a publication page), downloads the PDF and parses the
    weekday -> area-description pairs from the "Haus- und Gewerbekehricht"
    section. Returns None if the calendar is unavailable or no longer
    contains that section (the 2027 calendar does not), in which case the
    zone is not validated against the document.
    """
    try:
        info_response = requests.get(INFO_PAGE_URL, timeout=30)
        info_response.raise_for_status()
        link_match = _CALENDAR_LINK_RE.search(info_response.text)
        if not link_match:
            return None
        url = urljoin(INFO_PAGE_URL, html.unescape(link_match.group(1)))
        if not url.lower().endswith(".pdf"):
            page = requests.get(url, timeout=30)
            page.raise_for_status()
            doc_match = _DOC_LINK_RE.search(page.text)
            if not doc_match:
                return None
            url = urljoin(url, html.unescape(doc_match.group(1)))
        pdf_response = requests.get(url, timeout=30)
        pdf_response.raise_for_status()
        reader = PdfReader(BytesIO(pdf_response.content))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception:
        return None

    block_match = _KEHRICHT_BLOCK_RE.search(text)
    if not block_match:
        return None
    zones = {
        day: _normalize_ws(desc)
        for day, desc in _WEEKDAY_PAIR_RE.findall(block_match.group(1))
    }
    return zones or None


class Source:
    def __init__(self, zone: str):
        if not isinstance(zone, str) or not zone.strip():
            raise SourceArgumentNotFoundWithSuggestions(
                "zone", zone, suggestions=GERMAN_WEEKDAYS
            )
        # Normalise casing (e.g. "dienstag" -> "Dienstag"). The weekday is
        # validated in fetch() (weekday name always, official calendar only
        # if it lists weekdays per zone).
        self._zone = zone.strip().capitalize()

    def fetch(self) -> list[Collection]:
        entries: list[Collection] = []

        # 1. Regular weekly household/commercial refuse collection,
        # projected from the configured weekday. The weekday is checked
        # against the official Abfallkalender only if it lists weekdays per
        # zone; otherwise (e.g. the 2027 calendar, or if the document is
        # unavailable) only the weekday name itself is validated.
        current_zones = _current_kehricht_zones()
        if self._zone not in WEEKDAY_RRULE or (
            current_zones is not None and self._zone not in current_zones
        ):
            raise SourceArgumentNotFoundWithSuggestions(
                "zone",
                self._zone,
                suggestions=list(current_zones or GERMAN_WEEKDAYS),
            )

        weekday = WEEKDAY_RRULE[self._zone]
        zone_description = (current_zones or {}).get(self._zone)

        today = date.today()
        for occurrence in rrule(
            WEEKLY,
            byweekday=weekday,
            dtstart=today,
            until=today + timedelta(days=WEEKLY_HORIZON_DAYS),
        ):
            entries.append(
                Collection(
                    date=occurrence.date(),
                    t=KEHRICHT_LABEL,
                    icon=_icon_for(KEHRICHT_LABEL),
                    description=zone_description,
                )
            )

        # 2. Town-wide special collections (Papier, Grünabfuhr,
        # Kunststoffsammlung, Altmetallabfuhr, Häckseltag,
        # Sonderabfallsammlung, Weihnachtsbaumabfuhr, Umwelttag) are
        # published as an events table on the official webpage and do not
        # depend on the collection zone.
        response = requests.get(EVENTS_URL, timeout=30)
        response.raise_for_status()

        for match in _DATA_ENTITIES_RE.findall(response.text):
            try:
                data = json.loads(html.unescape(match))
            except json.JSONDecodeError:
                continue

            for item in data.get("data", []):
                if "_anlassDate" not in item or "name" not in item:
                    continue

                name = _strip_tags(item["name"])
                date_matches = _DATE_RE.findall(item.get("_anlassDate", ""))
                if not name or not date_matches:
                    continue

                try:
                    collection_date = datetime.strptime(
                        date_matches[0], "%d.%m.%Y"
                    ).date()
                except ValueError:
                    continue

                entries.append(
                    Collection(
                        date=collection_date,
                        t=name,
                        icon=_icon_for(name),
                    )
                )

        return entries
