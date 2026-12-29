"""MTKSZ Marcali és Térsége Közszolgáltató Nonprofit Kft. (Marcali, Hungary).

The menu links one page per year (``/gyujtesi-naptarak-2026/``). The page holds
no links: a document library block (FileBird) carries the request for its list
of files as JSON, which is posted to the site's REST API as it stands::

    <div class="njt-fbdl" data-json='{"request":{"pagination":{...},
         "selectedFolder":["y5lYlLQaw8pkqdwSuHNJEw=="]},...}'>

    POST /wp-json/filebird/v1/get-attachments
    {"files":[{"title":"Csákány","url":"https://mtksz.hu/.../Csakany.pdf"},...]}

A file's title is its settlement. Every year from the current one on is read,
so next year's calendars are used as soon as their page is linked.

The PDFs are read by
:class:`~waste_collection_schedule.service.HuDayGrid.MtkszCalendarParser`. Paper
is collected apart from plastic, metal and drink cartons, the latter being
"recyclables". The two Christmas tree days are garden waste with a note; outside
Marcali the trees are taken to a collection point. Marcali has four mixed waste
rounds and needs the ``district``.
"""

from __future__ import annotations

import datetime
import json
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.service import HuDayGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://mtksz.hu/"
_FILES_URL = "https://mtksz.hu/wp-json/filebird/v1/get-attachments"
_YEAR_PAGE = re.compile(r"/gyujtesi-naptar(?:ak)?-(20\d\d)/?$")


def _year_pages(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The calendar pages in the menu from this year on (else the newest)."""
    pages: dict[int, str] = {}
    for anchor in parsers.HtmlParser("a[href]")(response):
        if match := _YEAR_PAGE.search(str(anchor["href"])):
            url = urljoin(str(response.url), str(anchor["href"]))
            pages.setdefault(int(match[1]), url)
    if not pages:
        raise ValueError(f"no calendar page linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(pages) if year >= this_year] or [max(pages)]
    return [pages[year] for year in years]


def _file_request(response: Any, *_keys: Any, **_params: Any) -> dict[str, Any]:
    """The request of the page's document library, for all files at once."""
    for block in parsers.HtmlParser("[data-json]")(response):
        request = json.loads(str(block["data-json"])).get("request")
        if request and request.get("selectedFolder"):
            return {**request, "pagination": {"current": 1, "limit": 200}}
    raise ValueError(f"no document library on {response.url}")


def _calendar(
    response: Any, page: str, pages: list[str], request: dict[str, Any], **params: Any
) -> str | None:
    """The settlement's PDF; ``None`` for a year that is not published yet."""
    files = {
        str(item["title"]).strip(): str(item["url"])
        for item in response.json()["files"]
        if item.get("type") == "pdf"
    }
    if not files and len(pages) > 1:
        return None
    return lookups.resolve(
        files,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


@final
class Source(BaseSource):
    TITLE = "MTKSZ Marcali és Térsége Közszolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for MTKSZ Marcali és Térsége Közszolgáltató Nonprofit Kft. waste "
        "calendars: Marcali and the settlements around it, Hungary."
    )
    URL = "https://mtksz.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.PAPER,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Kéthely": {"municipality": "Kéthely"},
        "Zalakomár": {"municipality": "zalakomar"},
        "Marcali, blocks of flats": {"municipality": "Marcali", "district": "T"},
        "Marcali, district 3": {"municipality": "Marcali", "district": "3"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Budapest"},
        "Marcali without district": {"municipality": "Marcali"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        places={
            "Marcali": {
                "district": {
                    "en": (
                        "The sign gives the mixed waste day: 'T' block of flats (Monday and "
                        "Friday), '1' Tuesday, '2' Wednesday, '3' Thursday."
                    ),
                    "hu": (
                        "A jel a vegyes hulladék napját adja meg: „T” társasház (hétfő és "
                        "péntek), „1” kedd, „2” szerda, „3” csütörtök."
                    ),
                }
            },
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'Gyűjtési naptárak' on "
            "https://mtksz.hu (accents optional, e.g. 'Kéthely'). Leave 'District' "
            "empty except in Marcali: there enter the mark of your mixed waste days, "
            "'T' (blocks of flats, Monday and Friday), '1' (Tuesday), '2' "
            "(Wednesday) or '3' (Thursday)."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://mtksz.hu oldalon a „Gyűjtési "
            "naptárak” alatt szerepel (az ékezetek elhagyhatók), például „Kéthely”. "
            "A „Körzet” mezőt csak Marcaliban töltsd ki, a vegyes hulladék napjának "
            "jelével: „T” (társasház, hétfő és péntek), „1” (kedd), „2” (szerda) "
            "vagy „3” (csütörtök)."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_year_pages),
        targets=lambda source, pages: pages,
        fetch=retrievers.Request(
            lambda page, pages, request, pdf, **_: pdf,
            before=(
                retrievers.Lookup(lambda page, pages, **_: page, pick=_file_request),
                retrievers.Lookup(
                    _FILES_URL,
                    method="POST",
                    json=lambda page, pages, request, **_: request,
                    pick=_calendar,
                ),
            ),
            when=lambda page, pages, request, pdf, **_: pdf is not None,
        ),
    )
    parse = grid.MtkszCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.PAPER: wt.PAPER,
            grid.GREEN: wt.GARDEN_WASTE,
            grid.BULKY: wt.BULKY_WASTE,
        }
    )
