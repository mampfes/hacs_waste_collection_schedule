"""Shared retriever for the GeMoS WasteBox "TourSchedule" frontend (DE).

Several German waste authorities run the same vendor application, each on its
own host, ``https://<provider>.wastebox.gemos-management.de``. The frontend
offers an ICS export whose URL carries internal ids::

    .../Raw/Name/<year>/List/<address>/<waste types>[/<categories>]/Print/ics/...

Every one of those ids is reassigned when the authority publishes a new tour
plan, usually once a year. A copied link therefore stops working at the turn of
the year, even with the year replaced: the feed answers HTTP 200 with a single
"new collection dates are available" entry. So this module resolves the names
to ids again for every year it fetches:

1. ``Name/<year>/`` lists the first address level in a ``<select>``.
2. ``Name/<year>/?selectedNodeID=<id>`` adds the next level, until the page
   carries the export link: that node is the address. Depending on the provider
   the levels are town, town and street, or street and house number.
3. That page also lists the waste types as checkboxes and, per waste type, an
   optional ``<select>`` of categories (collection rhythm, tour, bin size).
   A waste type with such a select is left out of the export unless at least
   one of its categories is named in the URL.

A year without a plan answers the same page with no address to choose from.
"""

import datetime
import logging
import re
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

from bs4 import BeautifulSoup, Tag

from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.lookups import normalize_loose, normalize_text
from waste_collection_schedule.response_shape import ResponseShapeError
from waste_collection_schedule.retrievers import (
    Request,
    YearlyRetriever,
    detached_source,
)

_LOGGER = logging.getLogger(__name__)

# The address levels a deployment can ask for, widest first.
ADDRESS_FIELDS = ("city", "street", "house_number")

# The single entry the export answers with for ids of a superseded tour plan.
_OUTDATED_NOTICE = "Es sind neue Abfuhrtermine"


def _frontend(provider: str) -> str:
    return (
        f"https://{provider}.wastebox.gemos-management.de"
        "/Gemos/WasteBox/Frontend/TourSchedule"
    )


_PAGE = Request(
    lambda year, node, provider, **_: f"{_frontend(provider)}/Name/{year}/",
    params=lambda year, node, **_: {"selectedNodeID": node} if node else None,
)
_ICS = Request(
    lambda year, path, provider, **_: (
        f"{_frontend(provider)}/Raw/Name/{year}/List/{path}"
        "/Print/ics/Default/Abfuhrtermine.ics"
    )
)

Options = list[tuple[str, str]]


class Level(NamedTuple):
    """One address ``<select>``: the parameter it asks for and its options."""

    field: str
    options: Options


class Page(NamedTuple):
    node: str | None
    levels: list[Level]
    waste_types: list[str]
    categories: dict[str, Options]


def _options(select: Tag) -> Options:
    return [
        (str(option["value"]), option.get_text(strip=True))
        for option in select.find_all("option")
        if option.get("value")
    ]


def _field(label: str, index: int) -> str:
    """The parameter a level asks for. Some deployments print no label."""
    text = label.casefold()
    if "hausnummer" in text:
        return "house_number"
    if "strasse" in text:  # casefold() spells "Straße" with "ss"
        return "street"
    if text:
        return "city"
    return ADDRESS_FIELDS[min(index, len(ADDRESS_FIELDS) - 1)]


def read_page(html: str, year: int) -> Page:
    """What one ``Name/<year>/`` page offers."""
    soup = BeautifulSoup(html, "html.parser")

    levels = []
    for index, select in enumerate(soup.select("div.AddressSelectionControl select")):
        label = select.find_previous_sibling("label")
        text = label.get_text(strip=True) if label else ""
        levels.append(Level(_field(text, index), _options(select)))

    link = re.search(rf"Raw/Name/{year}/[Ll]ist/(\d+)/", html)

    return Page(
        node=link.group(1) if link else None,
        levels=levels,
        waste_types=[
            str(box["value"]) for box in soup.select("input[id^=wtsl][wastetype]")
        ],
        categories={
            str(select["wastetype"]): _options(select)
            for select in soup.select("select[wastetype]")
        },
    )


def _without_suffix(name: str) -> str:
    """The loose form of a name without its trailing "(...)"."""
    return normalize_loose(re.sub(r"\s*\([^()]*\)\s*$", "", name))


def _compact(name: str) -> str:
    return re.sub(r"\s+", "", normalize_text(name))


def match(options: Options, value: str, field: str) -> str:
    """The id of the option named ``value``, or raise with the valid names.

    Exact names win. Otherwise case, accents and punctuation are ignored, and
    then a trailing "(...)" (a postcode or a municipality) on either side, but
    never on both: "Buchholz (Beelitz)" is not "Buchholz (Niemegk)". House
    numbers only ignore spaces, so "1a" finds "1 A".
    """
    # (how to read the configured value, how to read a listed name)
    passes = (
        [(_compact, _compact)]
        if field == "house_number"
        else [
            (normalize_text, normalize_text),
            (normalize_loose, normalize_loose),
            # The list adds a suffix to the configured name, or dropped it.
            (normalize_loose, _without_suffix),
            (_without_suffix, normalize_loose),
        ]
    )
    for value_key, option_key in passes:
        wanted = value_key(value)
        hits = [(id_, name) for id_, name in options if option_key(name) == wanted]
        if len(hits) == 1:
            return hits[0][0]
        if hits:
            raise SourceArgAmbiguousWithSuggestions(
                field, value, [name for _, name in hits]
            )
    raise SourceArgumentNotFoundWithSuggestions(
        field, value, [name for _, name in options]
    )


def resolve_address(source: Any, year: int) -> Page:
    """Walk the address levels of one year's plan down to the address page."""
    page = read_page(_PAGE(source, year, None).text, year)
    index = 0
    while page.node is None:
        if index >= len(page.levels) or not page.levels[index].options:
            raise ResponseShapeError(
                "GemosWasteBox",
                f"no address to choose from for {year}; "
                "the provider may not have published a plan for that year",
            )
        level = page.levels[index]
        value = source.params.get(level.field)
        if value is None or str(value).strip() == "":
            raise SourceArgumentRequiredWithSuggestions(
                level.field,
                "the provider asks for it at this address",
                [name for _, name in level.options],
            )
        node = match(level.options, str(value), level.field)
        page = read_page(_PAGE(source, year, node).text, year)
        index += 1
    return page


def select_categories(page: Page, rhythm: str | None) -> list[str]:
    """The category ids to export: all of them, or those named by ``rhythm``.

    ``rhythm`` is a comma-separated list of category names. It narrows only the
    waste types that offer one of them. The names on offer change between tour
    plans (a tour select can exist in one year and not in the next), so a name
    that matches nothing is logged, not an error: the calendar then shows more
    dates rather than none.
    """
    wanted = {
        normalize_loose(name): name.strip()
        for name in (rhythm or "").split(",")
        if name.strip()
    }
    chosen: list[str] = []
    found: set[str] = set()
    for waste_type, options in page.categories.items():
        if waste_type not in page.waste_types:
            continue
        hits = [(id_, name) for id_, name in options if normalize_loose(name) in wanted]
        found.update(normalize_loose(name) for _, name in hits)
        chosen.extend(id_ for id_, _ in hits or options)

    unknown = [name for key, name in wanted.items() if key not in found]
    if unknown and page.categories:
        names = [name for options in page.categories.values() for _, name in options]
        _LOGGER.warning(
            "GemosWasteBox: rhythm %s is not offered at this address; offered: %s",
            ", ".join(unknown),
            ", ".join(dict.fromkeys(names)),
        )
    return chosen


def export_path(page: Page, rhythm: str | None) -> str:
    """The id part of the export URL for one address page."""
    parts: list[str] = [str(page.node), ",".join(page.waste_types)]
    categories = select_categories(page, rhythm)
    if categories:
        parts.append(",".join(categories))
    return "/".join(parts)


def _calendar(source: Any, year: int, context: Any) -> Any:
    page = resolve_address(source, year)
    if not page.waste_types:
        raise ResponseShapeError("GemosWasteBox", "no waste types on the address page")
    response = _ICS(source, year, export_path(page, source.params.get("rhythm")))
    if _OUTDATED_NOTICE in response.text:
        raise ResponseShapeError(
            "GemosWasteBox", f"the {year} export rejected ids that were just looked up"
        )
    return response


def retriever() -> YearlyRetriever:
    """One ICS response per year; next year is added in December."""
    return YearlyRetriever(fetch=_calendar)


def address_choices(field: str, selections: Mapping[str, Any]) -> Sequence[str]:
    """The names for one address level, given the levels already chosen.

    Empty for a level this provider or address does not ask for. Names rather
    than ids, because the ids change with every tour plan.
    """
    if not selections.get("provider"):
        return []
    source = detached_source(selections)
    try:
        resolve_address(source, datetime.datetime.now().year)
    except SourceArgumentRequiredWithSuggestions as required:
        if required.argument == field:
            return list(required.suggestions)
    return []
