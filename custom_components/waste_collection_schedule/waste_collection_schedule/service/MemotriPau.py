"""Mémotri, the address lookup of the Pau Béarn Pyrénées agglomeration.

The result page publishes no dates but the rules they follow, and this service
reads all of them from that page:

* the weekday(s) of each bin, optionally on odd or even weeks only
  ("mardi matin semaine paire");
* the public holiday rule ("La collecte est rattrapée le samedi suivant");
* the winter period, in which garden waste is only collected in the listed weeks.

HTTP uses the pipeline session. A source on this service composes::

    retrieve = CalendarRetriever()
    parse = CalendarParser()
    preprocess = CollectionDates()
    transform = ICSTransformer(type_value_map={...})
"""

import logging
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urljoin

import holidays
from bs4 import BeautifulSoup, Tag

from waste_collection_schedule import recurrence
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.preprocessors import Preprocessor
from waste_collection_schedule.retrievers import RetrieverFunc

_LOGGER = logging.getLogger(__name__)

GEOCODER_URL = "https://api-adresse.data.gouv.fr/search/"
BASE_URL = "https://memotri.agglo-pau.fr"
SEARCH_PATH = "/recherche-adresse/"
GENERAL_WASTE_LABEL = "Ordures ménagères"
RECYCLABLES_LABEL = "Emballages et papiers"
COMPOSTABLES_LABEL = "Matières compostables"

_EVERY_DAY = re.compile(r"\btous les (?:matins|après-midis?|soirs|jours)\b")
_PARITY = re.compile(r"\bsemaines? (im)?paires?\b")
_CALENDAR_YEAR = re.compile(r"\bcalendrier (20\d{2})\b")
_CATCH_UP = re.compile(r"collecte est rattrapée le (\w+) suivant")
_WINTER_PERIOD = re.compile(
    r"période hivernale débute le (\d{2}/\d{2}/\d{4}) jusqu.au (\d{2}/\d{2}/\d{4})"
)
_WINTER_WEEK = re.compile(
    r"semaine du (\d{1,2}) ?(?:er)? (\w+)(?: \d{4})? "
    r"au (\d{1,2}) ?(?:er)? (\w+) (\d{4})"
)


@dataclass(frozen=True)
class WinterPeriod:
    """The months in which garden waste is only collected in the listed weeks."""

    start: date
    # The day weekly collections resume: the page's "jusqu'au" date is a Monday,
    # and the agglomeration announces the Friday before as the last winter day.
    end: date
    weeks: tuple[tuple[date, date], ...]

    def skips(self, day: date) -> bool:
        return self.start <= day < self.end and not any(
            first <= day <= last for first, last in self.weeks
        )


@dataclass(frozen=True)
class Round:
    """The collection rule of one bin."""

    label: str
    weekdays: tuple[int, ...]
    parity: Literal["even", "odd"] | None
    # The year whose week numbers ``parity`` refers to.
    calendar_year: int
    # The weekday missed collections are caught up on, None if none is stated.
    catch_up_weekday: int | None
    winter: WinterPeriod | None

    @property
    def is_caught_up(self) -> bool:
        """Whether the catch-up rule covers this round.

        The page restricts it to household waste collected once a week or once a
        fortnight, and to recyclables collected once a fortnight.
        """
        if len(self.weekdays) != 1:
            return False
        return self.label == GENERAL_WASTE_LABEL or (
            self.label == RECYCLABLES_LABEL and self.parity is not None
        )

    def regular_dates(self, not_before: date, until: date) -> Iterator[date]:
        """The dates of this round, before any public holiday is considered."""
        for weekday in self.weekdays:
            if self.parity is None:
                start = recurrence.next_weekday(weekday, on_or_after=not_before)
                step = recurrence.WEEKLY
            else:
                # The round runs every 14 days, and the page renames its weeks
                # when a 53-week year ends: "impaire" in the 2026 calendar became
                # "paire" in the 2027 one. So the parity only fixes the phase, in
                # the year of the calendar it is printed for.
                week = 1 if self.parity == "odd" else 2
                start = date.fromisocalendar(self.calendar_year, week, weekday + 1)
                step = recurrence.FORTNIGHTLY
            for day in recurrence.recurring_within(
                start, step, not_before=not_before, until=until
            ):
                if self.winter is None or not self.winter.skips(day):
                    yield day


def _resolve_address(source: BaseSource) -> tuple[str, str]:
    """Resolve address to BAN ID (UUID) and label using French gov API."""
    params: dict[str, str | float | int] = {
        "q": source.params["address"],
        "lat": 43.294,
        "lon": -0.37,
        "type": "housenumber",
        "limit": 1,
        "autocomplete": 0,
    }
    r = source.session.get(GEOCODER_URL, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    features = data.get("features", [])
    if not features:
        raise SourceArgumentException(
            "address",
            f"No address found for '{source.params['address']}'. Make sure to include street number, street name, postal code and city.",
        )
    props = features[0]["properties"]
    ban_id = props.get("banId")
    label = props.get("label", source.params["address"])
    if not ban_id:
        raise SourceArgumentException(
            "address",
            f"Address '{label}' was found but has no BAN ID. Try a more specific address.",
        )
    return (ban_id, label)


def _get_search_form(source: BaseSource, session: Any) -> tuple[str, str]:
    """Get the address search form's target URL and CSRF token from the home page."""
    r = session.get(BASE_URL + "/", timeout=15)
    if r.status_code == 404:
        raise SourceArgumentException(
            "address",
            "The website is temporarily unavailable or blocking automated requests. Please try again later.",
        )
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    csrf_input = soup.find("input", {"name": "csrfmiddlewaretoken"})
    if not csrf_input:
        raise SourceArgumentException(
            "address",
            "Unable to retrieve CSRF token from the website. The site may be temporarily unavailable.",
        )
    form = csrf_input.find_parent("form")
    action = str(form.get("action") or "").strip() if form else ""
    return (
        urljoin(BASE_URL + "/", action or SEARCH_PATH),
        str(csrf_input.get("value") or ""),
    )


def _retrieve(source: BaseSource) -> Any:
    ban_id, label = _resolve_address(source)
    session = source.session
    search_url, csrf_token = _get_search_form(source, session)
    r = session.post(
        search_url,
        data={"csrfmiddlewaretoken": csrf_token, "select_adresse": f"{ban_id}&{label}"},
        headers={"Referer": BASE_URL + "/"},
        timeout=15,
        allow_redirects=True,
    )
    r.raise_for_status()
    return r


def _text(tag: Tag) -> str:
    return re.sub(r"\s+", " ", tag.get_text(" ")).strip()


def _weekdays(schedule: str) -> tuple[int, ...]:
    """The weekdays named in "lundi, vendredi matin", or all of "tous les matins"."""
    if _EVERY_DAY.search(schedule):
        # The collection rules exclude Sundays.
        return tuple(range(recurrence.WEEKDAYS["dimanche"]))
    named = (recurrence.weekday(word, "fr") for word in re.findall(r"\w+", schedule))
    return tuple(dict.fromkeys(day for day in named if day is not None))


def _parity(schedule: str) -> Literal["even", "odd"] | None:
    match = _PARITY.search(schedule)
    if match is None:
        return None
    return "odd" if match.group(1) else "even"


def _winter_period(page: str) -> WinterPeriod | None:
    period = _WINTER_PERIOD.search(page)
    if period is None:
        return None
    start, end = (
        datetime.strptime(value, "%d/%m/%Y").date() for value in period.groups()
    )
    weeks = []
    for match in _WINTER_WEEK.finditer(page):
        first_day, first_name, last_day, last_name, year = match.groups()
        first_month = recurrence.month(first_name, "fr")
        last_month = recurrence.month(last_name, "fr")
        if first_month is None or last_month is None:
            return None
        last = date(int(year), last_month, int(last_day))
        # Only the last day carries a year; a week can start in the previous one.
        first_year = last.year - (first_month > last_month)
        weeks.append((date(first_year, first_month, int(first_day)), last))
    return WinterPeriod(start, end, tuple(weeks)) if weeks else None


def _schedule_text(chapo: Tag) -> str:
    """The rule itself: the bare text before the first line break or note."""
    parts = []
    for child in chapo.children:
        if isinstance(child, str):
            parts.append(child)
        elif isinstance(child, Tag) and child.name in ("br", "span"):
            break
    return " ".join(" ".join(parts).split()).lower()


def _parse(r: Any) -> list[Round]:
    soup = BeautifulSoup(r.text, "html.parser")
    divs = soup.find_all("div", class_="memotri")
    if not divs:
        raise SourceArgumentException(
            "address",
            "No waste collection information found for this address. The address may not be in the Pau agglomeration service area.",
        )
    page = _text(soup)
    year = _CALENDAR_YEAR.search(page)
    calendar_year = int(year.group(1)) if year else date.today().isocalendar().year
    catch_up = _CATCH_UP.search(page)
    catch_up_weekday = recurrence.weekday(catch_up.group(1), "fr") if catch_up else None

    rounds = []
    for div in divs:
        b_tag = div.find("b")
        p_tag = div.find("p", class_="chapo")
        if not b_tag or not p_tag:
            continue
        schedule = _schedule_text(p_tag)
        weekdays = _weekdays(schedule)
        if not weekdays:
            # No bin to put out: a shared drop-off point, or home composting.
            continue
        label = b_tag.text.strip()
        winter = None
        if "période hivernale" in _text(p_tag):
            winter = _winter_period(page)
            if winter is None:
                _LOGGER.warning(
                    "%s: the winter period could not be read, "
                    "so its reduced collections are not taken into account",
                    label,
                )
        rounds.append(
            Round(
                label=label,
                weekdays=weekdays,
                parity=_parity(schedule),
                calendar_year=calendar_year,
                catch_up_weekday=catch_up_weekday,
                winter=winter,
            )
        )
    return rounds


class CalendarRetriever(RetrieverFunc):
    """Retrieve the result page of the configured address."""

    def __call__(self, source: BaseSource) -> Any:
        return _retrieve(source)


class CalendarParser(Parser[list[Round]]):
    """Read the collection rule of every bin from the result page."""

    def __call__(self, response: Any, source: BaseSource | None = None) -> list[Round]:
        return _parse(response)


class CollectionDates(Preprocessor[Iterable[Round], tuple[date, str]]):
    """Project the rounds into ``(date, label)`` rows, public holidays applied.

    Nothing is collected on a public holiday. A round the catch-up rule covers is
    collected on the next catch-up weekday instead; the others are not caught up.
    If the page states no catch-up rule, the dates are left as they are.
    """

    def __init__(self, *, weeks: int = 52):
        self.weeks = weeks

    def __call__(
        self, records: Iterable[Round], source: BaseSource | None = None
    ) -> Iterable[tuple[date, str]]:
        today = date.today()
        until = today + timedelta(weeks=self.weeks)
        # Start early: a collection missed last week may be caught up today.
        not_before = today - timedelta(weeks=1)
        closed = holidays.France(years=range(not_before.year, until.year + 1))
        for round_ in records:
            for day in round_.regular_dates(not_before, until):
                if round_.catch_up_weekday is not None and day in closed:
                    if not round_.is_caught_up:
                        continue
                    day = recurrence.next_weekday(
                        round_.catch_up_weekday, on_or_after=day + timedelta(days=1)
                    )
                if day >= today:
                    yield day, round_.label
