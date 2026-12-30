"""Chartres Métropole waste collection source.

The provider publishes one page per commune under
https://www.chartres-metropole.fr/collectes-par-commune/<slug>-collecte. Its
printed PDF calendars are image-only (no text layer), so the schedule is derived
from the machine-readable rules in the "Jours de collecte" section:

* ordinary household waste (``Ordures ménagères``) - one or two weekdays per
  week, optionally split into a ``secteur bacs`` and a ``secteur sacs``;
* packaging (``Emballages ménagers et papiers``) - one weekday, either every
  week or only on even/odd ISO weeks (``semaine paire`` / ``semaine impaire``);
* garden waste (``Déchets végétaux``) - one weekday, April to the end of
  November (or the months listed on the page), weekly or every other week
  (``une semaine sur deux``);
* bulky waste (``Encombrants``) - either the "Nth weekday of even months" rule
  or the explicit dates listed on the page.

During the 2027 transition the page carries two adjacent schedules, introduced
by headings such as ``Consignes de collecte applicables JUSQU'AU 4 janvier
2027`` and ``Consignes de collecte applicables À PARTIR DU 4 janvier 2027``.
Each paragraph is projected only inside its section's date window. Later the
page will keep only the new instructions (heading or not), which is handled by
treating an unsectioned page as valid from today.

The holiday rule also changes on 4 January 2027: before that date regular
collections falling on or after a public holiday in the same week are postponed
by one day. From that date collections are maintained without a shift, except
when the week contains 1 January or 1 May. Bulky waste is not shifted.
"""

import re
import unicodedata
from datetime import date, timedelta
from functools import cache
from typing import Any, ClassVar, final

import holidays
from waste_collection_schedule import parsers, recurrence, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, municipality
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.preprocessors import (
    Compose,
    HolidayShift,
    RecurrenceExpander,
    RequireRecords,
    Schedule,
)
from waste_collection_schedule.regions import region
from waste_collection_schedule.transformers import ICSTransformer

BASE_URL = "https://www.chartres-metropole.fr"
PAGE_TEMPLATE = BASE_URL + "/collectes-par-commune/{slug}-collecte"

# Number of weeks of recurring collections to project.
HORIZON_WEEKS = 26

GENERAL_KEY = "Ordures ménagères"
PACKAGING_KEY = "Emballages ménagers et papiers"
GARDEN_KEY = "Déchets végétaux"
BULKY_KEY = "Encombrants"

# Commune name (as shown by the provider) -> page slug in the annuaire.
COMMUNES: dict[str, str] = {
    "Allones": "allones",
    "Amilly": "amilly",
    "Bailleau-L’Évêque": "bailleau-leveque",
    "Barjouville": "barjouville",
    "Berchères-les-Pierres": "bercheres-les-pierres",
    "Berchères-Saint-Germain": "bercheres-saint-germain",
    "Boisville-la-Saint-Père": "boisville-la-saint-pere",
    "Boncé": "bonce",
    "Bouglainval": "bouglainval",
    "Briconville": "briconville",
    "Challet": "challet",
    "Champhol": "champhol",
    "Champseru": "champseru",
    "Chartainvilliers": "chartainvilliers",
    "Chartres": "chartres",
    "Chartres - Plateau de Rechèvres": "chartres-plateau-de-rechevres",
    "Chartres hypercentre et basse-ville": "chartres-hypercentre-et-basse-ville",
    "Chauffours": "chauffours",
    "Cintray": "cintray",
    "Clévilliers": "clevilliers",
    "Coltainville": "coltainville",
    "Corancez": "corancez",
    "Dammarie et Bois-de-Mivoye": "dammarie-et-bois-de-mivoye",
    "Dangers": "dangers",
    "Denonville": "denonville",
    "Ermenonville-la-Grande": "ermenonville-la-grande",
    "Fontenay-sur-Eure": "fontenay-sur-eure",
    "Francourville": "francourville",
    "Fresnay-le-Comte": "fresnay-le-comte",
    "Fresnay-le-Gilmert": "fresnay-le-gilmert",
    "Gasville-Oisème": "gasville-oiseme",
    "Gellainville": "gellainville",
    "Houville-la-Branche": "houville-la-branche",
    "Houx": "houx",
    "Jouy": "jouy",
    "La Bourdinière-Saint-Loup": "la-bourdiniere-saint-loup",
    "Le Coudray": "le-coudray",
    "Lèves": "leves",  # codespell:ignore leves
    "Lucé": "luce",
    "Luisant": "luisant",
    "Maintenon": "maintenon",
    "Mainvilliers": "mainvilliers",
    "Meslay-le-Grenet": "meslay-le-grenet",
    "Meslay-le-Vidame": "meslay-le-vidame",
    "Mignières": "mignieres",
    "Mittainvilliers-Vérigny": "mittainvilliers-verigny",
    "Moinville-la-Jeulin": "moinville-la-jeulin",
    "Morancez": "morancez",
    "Nogent-le-Phaye": "nogent-le-phaye",
    "Nogent-sur-Eure": "nogent-sur-eure",
    "Oinville-sous-Auneau": "oinville-sous-auneau",
    "Ollé": "olle",
    "Poisvilliers": "poisvilliers",
    "Prunay-le-Gillon": "prunay-le-gillon",
    "Roinville-sous-Auneau": "roinville-sous-auneau",
    "Saint-Aubin-des-Bois": "saint-aubin-des-bois",
    "Saint-Georges-sur-Eure": "saint-georges-sur-eure",
    "Saint-Léger-des-Aubées": "saint-leger-des-aubees",
    "Saint-Prest": "saint-prest",
    "Sandarville": "sandarville",
    "Santeuil": "santeuil",
    "Sours": "sours",
    "Theuville": "theuville",
    "Thivars": "thivars",
    "Umpeau": "umpeau",
    "Ver-lès-Chartres": "ver-les-chartres",
    "Vitray-en-Beauce": "vitray-en-beauce",
    "Voise": "voise",
}

_TYPE_MAP = {
    GENERAL_KEY: wt.GENERAL_WASTE,
    f"{GENERAL_KEY} (bacs)": wt.GENERAL_WASTE,
    f"{GENERAL_KEY} (sacs)": wt.GENERAL_WASTE,
    PACKAGING_KEY: wt.RECYCLABLES,
    GARDEN_KEY: wt.GARDEN_WASTE,
    BULKY_KEY: wt.BULKY_WASTE,
}

_SECTEUR_ALIASES = {"bacs": "bacs", "bac": "bacs", "sacs": "sacs", "sac": "sacs"}

# Months in which garden waste is collected ("d'avril à fin novembre").
_GARDEN_START_MONTH = 4
_GARDEN_END_MONTH = 11

_ENCOMBRANTS_RULE_RE = re.compile(
    r"(\d+)(?:er|eme|e)?\s+"
    r"(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)"
    r"\s+des\s+mois\s+pairs"
)

_EXPLICIT_DATE_RE = re.compile(
    rf"(\d{{1,2}})(?:er|eme|e)?\s+({'|'.join(recurrence.MONTHS)})"
)

# The provider ends its old holiday-shift rule on 4 January 2027. Before that
# date any public holiday in the week shifts regular collections; afterwards
# only 1 January and 1 May do.
HOLIDAY_SHIFT_END = date(2027, 1, 4)
_REPORTED_HOLIDAYS = frozenset({(1, 1), (5, 1)})

_SECTION_HEADING_RE = re.compile(r"\b(\d{1,2})(?:er|eme|e)?\s+([a-z]+)\s+(\d{4})\b")


def _normalize(value: str) -> str:
    """Lowercase, strip accents and turn separators into single spaces."""
    value = "".join(
        c
        for c in unicodedata.normalize("NFD", value.lower())
        if unicodedata.category(c) != "Mn"
    )
    for separator in ("’", "'", "-", "–"):
        value = value.replace(separator, " ")
    return re.sub(r"\s+", " ", value).strip()


_SLUG_BY_COMMUNE = {_normalize(name): slug for name, slug in COMMUNES.items()}


def _weekdays(normalized_body: str) -> list[int]:
    """The weekdays named in a French "mardi et vendredi" style field."""
    result: list[int] = []
    for token in re.split(r"\s+|,|;|\bet\b", normalized_body):
        weekday = recurrence.weekday(token.strip())
        if weekday is not None and weekday not in result:
            result.append(weekday)
    return result


def _encombrants_rule(normalized_text: str) -> tuple[int, int] | None:
    """Parse e.g. '2eme jeudi des mois pairs' into (2, Thursday)."""
    match = _ENCOMBRANTS_RULE_RE.search(normalized_text)
    if not match:
        return None
    return int(match.group(1)), recurrence.WEEKDAYS[match.group(2)]


def _infer_year(month: int, day: int, today: date) -> int:
    for year in (today.year, today.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if candidate >= today - timedelta(days=31):
            return year
    return today.year + 1


def _explicit_dates(normalized_body: str, today: date) -> list[date]:
    """Parse a list like 'mardi 27 janvier et jeudi 9 juillet 2026'."""
    year_match = re.search(r"\b(20\d{2})\b", normalized_body)
    year = int(year_match.group(1)) if year_match else None
    result = []
    for match in _EXPLICIT_DATE_RE.finditer(normalized_body):
        day = int(match.group(1))
        month = recurrence.MONTHS[match.group(2)]
        chosen_year = year if year else _infer_year(month, day, today)
        try:
            result.append(date(chosen_year, month, day))
        except ValueError:
            continue
    return result


def _parse_period_heading(normalized: str) -> tuple[str | None, date | None]:
    """Parse 'consignes ... jusqu'au <date>' / 'à partir du <date>'."""
    match = _SECTION_HEADING_RE.search(normalized)
    if match is None:
        return None, None
    month = recurrence.MONTHS.get(match.group(2))
    if month is None:
        return None, None
    try:
        boundary = date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        return None, None
    if "jusqu au" in normalized or "jusqu a" in normalized:
        return "until", boundary
    if "a partir du" in normalized or "a partir de" in normalized:
        return "from", boundary
    return None, None


def _sections(
    tag: Any,
) -> list[tuple[date | None, date | None, list[Any]]]:
    """Group a description block's paragraphs by their validity section."""
    if getattr(tag, "name", None) == "p":
        paragraphs = [tag]
    else:
        paragraphs = tag.find_all("p", recursive=False) or tag.find_all("p")

    sections: list[tuple[date | None, date | None, list[Any]]] = []
    current_start: date | None = None
    current_end: date | None = None
    current_paragraphs: list[Any] = []

    for paragraph in paragraphs:
        text = paragraph.get_text(" ", strip=True).replace("\xa0", " ")
        normalized = _normalize(text)
        if "consignes de collecte applicables" in normalized:
            kind, boundary = _parse_period_heading(normalized)
            if kind == "until" and boundary is not None:
                # "Jusqu'au 4 janvier" ends the previous schedule the day before.
                current_end = boundary - timedelta(days=1)
            elif kind == "from" and boundary is not None:
                if current_paragraphs:
                    if current_end is None:
                        current_end = boundary - timedelta(days=1)
                    sections.append((current_start, current_end, current_paragraphs))
                current_start = boundary
                current_end = None
                current_paragraphs = []
            continue
        current_paragraphs.append(paragraph)

    if current_paragraphs:
        sections.append((current_start, current_end, current_paragraphs))
    return sections


def _paragraph_parts(tag: Any) -> tuple[str, str]:
    """Split a paragraph into its waste-type label and instruction body."""
    text = tag.get_text("\n", strip=True).replace("\xa0", " ")
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return "", ""
    first = lines[0]
    if ":" in first:
        label, _, body = first.partition(":")
        # The new format has no colon after the waste label; the only colon is
        # in "Sortie des déchets : ...". Don't mistake it for the old separator.
        if "sortie des dechets" not in _normalize(label):
            rest = [body.strip(), *lines[1:]]
            return label.strip(), " ".join(part for part in rest if part).strip()
    if len(lines) > 1:
        return first, " ".join(lines[1:])
    # A single-line paragraph without the old label colon: keep the whole text
    # as both label and body so prefix matching still works.
    return first, first


def _garden_months(normalized_body: str) -> list[int]:
    """Months named in a garden-waste instruction, or April-November by default."""
    if "avril a fin novembre" in normalized_body:
        return list(range(_GARDEN_START_MONTH, _GARDEN_END_MONTH + 1))
    months: list[int] = []
    for token in re.split(r"[\s,;|/]+|\bet\b", normalized_body):
        month = recurrence.MONTHS.get(token.strip())
        if month is not None and month not in months:
            months.append(month)
    if not months and "avril" in normalized_body and "novembre" in normalized_body:
        return list(range(_GARDEN_START_MONTH, _GARDEN_END_MONTH + 1))
    return sorted(months)


def _month_runs(months: list[int]) -> list[list[int]]:
    """Group month numbers into contiguous runs (to skip July/August, etc.)."""
    runs: list[list[int]] = []
    for month in sorted(set(months)):
        if runs and month == runs[-1][-1] + 1:
            runs[-1].append(month)
        else:
            runs.append([month])
    return runs


def _describe_paragraph(
    tag: Any,
    source: Any,
    section_start: date | None,
    section_end: date | None,
) -> Any:
    """Yield one Schedule per collection rule found in a description paragraph."""
    label, body = _paragraph_parts(tag)
    if not label:
        return
    normalized_label = _normalize(label)
    normalized_body = _normalize(body)
    normalized = _normalize(f"{label} {body}")
    today = date.today()
    horizon = today + timedelta(weeks=HORIZON_WEEKS)
    lower = max(today, section_start) if section_start is not None else today
    upper = min(horizon, section_end) if section_end is not None else horizon
    if lower > upper:
        return
    secteur = source.params.get("secteur") if source is not None else None
    if secteur:
        # The config flow offers the canonical values; normalise defensively.
        secteur = _normalize(secteur)
        secteur = _SECTEUR_ALIASES.get(secteur, secteur)

    if normalized.startswith("ordures menageres"):
        if "depot en conteneur" in normalized:
            return
        if "secteur bacs" in normalized_label:
            if secteur not in (None, "bacs"):
                return
            key = f"{GENERAL_KEY} (bacs)"
        elif "secteur sacs" in normalized_label:
            if secteur not in (None, "sacs"):
                return
            key = f"{GENERAL_KEY} (sacs)"
        else:
            key = GENERAL_KEY
        for weekday in _weekdays(normalized_body):
            start = recurrence.next_weekday(weekday, on_or_after=lower)
            if start > upper:
                continue
            yield Schedule(
                key,
                start,
                count=HORIZON_WEEKS,
                not_before=lower,
                until=upper,
            )

    elif normalized.startswith("emballages menagers et papiers"):
        parity: str | None = None
        if "semaine impaire" in normalized:
            parity = "odd"
        elif "semaine paire" in normalized:
            parity = "even"
        for weekday in _weekdays(normalized_body):
            start = recurrence.next_weekday(weekday, on_or_after=lower)
            if start > upper:
                continue
            yield Schedule(
                PACKAGING_KEY,
                start,
                count=HORIZON_WEEKS,
                not_before=lower,
                until=upper,
                iso_week_parity=parity,
            )

    elif normalized.startswith("dechets vegetaux"):
        if "point d apport" in normalized:
            return
        weekdays = _weekdays(normalized_body)
        if not weekdays:
            return
        months = _garden_months(normalized_body)
        if not months:
            return
        step = (
            recurrence.FORTNIGHTLY
            if "semaine sur deux" in normalized_body
            else recurrence.WEEKLY
        )
        runs = _month_runs(months)
        first_month = min(months)
        for year in range(lower.year, upper.year + 1):
            for run in runs:
                segment_start = date(year, run[0], 1)
                if run[-1] == 12:
                    segment_end = date(year, 12, 31)
                else:
                    segment_end = date(year, run[-1] + 1, 1) - timedelta(days=1)
                not_before = max(lower, segment_start)
                until = min(upper, segment_end)
                if not_before > until:
                    continue
                for weekday in weekdays:
                    # Pin the fortnightly phase to the first collection weekday
                    # of the season's first month.
                    anchor = recurrence.next_weekday(
                        weekday, on_or_after=date(year, first_month, 1)
                    )
                    yield Schedule(
                        GARDEN_KEY,
                        anchor,
                        step=step,
                        not_before=not_before,
                        until=until,
                    )

    elif normalized.startswith("encombrants"):
        extra: set[date] = set()
        rule = _encombrants_rule(normalized)
        if rule is not None:
            occurrence, weekday = rule
            for candidate in recurrence.monthly_nth_weekdays(
                weekday, occurrence, 13, on_or_after=lower
            ):
                if candidate.month % 2 == 0 and candidate <= upper:
                    extra.add(candidate)
        for candidate in _explicit_dates(normalized_body, today):
            if lower <= candidate <= upper:
                extra.add(candidate)
        if extra:
            # An explicit date list with no cadence of its own.
            yield Schedule(
                BULKY_KEY,
                lower,
                count=0,
                extra=tuple(sorted(extra)),
            )


def _describe(tag: Any, source: Any = None) -> Any:
    """Yield one Schedule per collection rule found in a description block."""
    if getattr(tag, "name", None) == "p":
        yield from _describe_paragraph(tag, source, None, None)
        return
    for section_start, section_end, paragraphs in _sections(tag):
        for paragraph in paragraphs:
            yield from _describe_paragraph(
                paragraph, source, section_start, section_end
            )


@cache
def _france_holidays() -> Any:
    # The holidays calendar expands lazily to any year that is looked up.
    return holidays.France()


def _adjust(collection_date: date, key: str, source: Any = None) -> date | None:
    """Postpone a regular collection that follows a holiday in the same week.

    From 4 January 2027 the provider keeps collections unchanged on holidays,
    except for those in a week containing 1 January or 1 May.
    """
    if key == BULKY_KEY:
        return collection_date
    fr_holidays = _france_holidays()
    monday = collection_date - timedelta(days=collection_date.weekday())
    old_rule = collection_date < HOLIDAY_SHIFT_END
    for offset in range(7):
        candidate = monday + timedelta(days=offset)
        if candidate > collection_date:
            break
        if candidate not in fr_holidays:
            continue
        if old_rule or (candidate.month, candidate.day) in _REPORTED_HOLIDAYS:
            return collection_date + timedelta(days=1)
    return collection_date


def _page_url(commune: str) -> str:
    slug = _SLUG_BY_COMMUNE.get(_normalize(commune))
    if slug is None:
        raise SourceArgumentNotFoundWithSuggestions("commune", commune, list(COMMUNES))
    return PAGE_TEMPLATE.format(slug=slug)


@final
class Source(BaseSource):
    TITLE = "Chartres Métropole"
    DESCRIPTION = "Source for Chartres Métropole, France."
    URL = "https://www.chartres-metropole.fr/dechets/collectes"
    COUNTRY = "fr"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@kamaradclimber"]
    RAISE_ON_EMPTY = True
    # The bin and bag rounds are the same General Waste stream and can run on
    # the same weekday, so they collapse to identical entries once canonicalised.
    IGNORE_DUPLICATES_DEFAULT = True

    TEST_CASES: ClassVar[dict] = {
        "Lèves": {"commune": "Lèves"},
        "Lèves - secteur sacs": {"commune": "Lèves", "secteur": "sacs"},
        "Allones": {"commune": "Allones"},
        "Barjouville": {"commune": "Barjouville"},
        "Chartres": {"commune": "Chartres"},
        "Chartres hypercentre et basse-ville": {
            "commune": "Chartres hypercentre et basse-ville"
        },
        "Champhol": {"commune": "Champhol"},
        "Champseru": {"commune": "Champseru"},
        "La Bourdinière-Saint-Loup": {"commune": "La Bourdinière-Saint-Loup"},
        "Maintenon": {"commune": "Maintenon"},
        "Mainvilliers": {"commune": "Mainvilliers"},
        "Thivars": {"commune": "Thivars"},
    }

    # One structure, many communes: each is a Region (the same pipeline applied
    # to a different `commune`), surfaced as its own README / sources.json entry.
    REGIONS = tuple(region(name, commune=name) for name in COMMUNES)

    PARAMS = (
        municipality(field="commune"),
        dropdown("secteur", ["bacs", "sacs"], label="Collection sector", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Visit https://www.chartres-metropole.fr/dechets/collectes, find your "
            "commune and use the name as displayed there. Set 'secteur' only if "
            "you know you are on the bin ('bacs') or bag ('sacs') round; leave it "
            "empty to receive both."
        ),
        "fr": (
            "Rendez-vous sur https://www.chartres-metropole.fr/dechets/collectes, "
            "recherchez votre commune et utilisez le nom affiché. Renseignez "
            "'secteur' uniquement si vous savez relever du secteur bacs ou sacs ; "
            "laissez vide pour recevoir les deux."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    retrieve = retrievers.HttpGetRetriever(
        url=lambda commune, **_: _page_url(commune),
    )
    # The whole "Jours de collecte" block is one record: _describe splits it
    # into dated sections and treats each paragraph as one waste-type rule.
    parse = parsers.HtmlParser(".fiche-description", require=[".fiche-description"])
    preprocess = Compose(
        RequireRecords(argument="commune"),
        RecurrenceExpander(_describe),
        HolidayShift(_adjust),
    )
    transform = ICSTransformer(type_value_map=_TYPE_MAP)
