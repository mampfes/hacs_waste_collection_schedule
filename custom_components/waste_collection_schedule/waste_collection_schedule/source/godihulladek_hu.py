"""Gödi Hulladékgazdálkodási Nonprofit Kft. (Göd, Hungary).

The page "Nyomtatvány" links the calendars of all years
(``Hulladeknaptar_2026.pdf``) and the list of the streets' collection days
(``Szallitasi-napok-utca-szerint_2024.10.15.pdf``, still the current one in
December 2026). The calendars from the current year on are read, so next year's
is used as soon as it is linked; that of 2026 appeared on 12 January 2026.

Both PDFs are read by
:class:`~waste_collection_schedule.service.GodCalendar.GodCalendarParser`.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, street
from waste_collection_schedule.field_terms import GREEN_BIN_VOLUME
from waste_collection_schedule.service import GodCalendar as god
from waste_collection_schedule.transformers import ICSTransformer

_CALENDAR = re.compile(r"naptar[^/]*?(20\d\d)[^/]*\.pdf$", re.IGNORECASE)


def _documents(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The street list, then the calendars from this year on (else the newest)."""
    by_year: dict[int, list[str]] = {}
    lists: list[str] = []
    for anchor in parsers.HtmlParser("a[href]")(response):
        url = urljoin(str(response.url), str(anchor["href"]))
        if god.STREET_LIST in url.lower():
            lists.append(url)
        elif (match := _CALENDAR.search(url)) and url not in by_year.setdefault(
            int(match[1]), []
        ):
            by_year[int(match[1])].append(url)
    if not lists or not by_year:
        raise ValueError(f"no calendar or street list linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    return [lists[0], *(url for year in years for url in by_year[year])]


@final
class Source(BaseSource):
    TITLE = "Gödi Hulladékgazdálkodási Nonprofit Kft."
    DESCRIPTION = (
        "Source for Gödi Hulladékgazdálkodási Nonprofit Kft. waste calendars: "
        "Göd, Hungary."
    )
    URL = "https://godihulladek.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Ady Endre utca": {"street": "Ady Endre u."},
        "Béke út, 240 litre bin": {
            "street": "BÉKE ÚT 29-TŐL és 26-TÓL",
            "green_bin_volume": "240",
        },
        # Mixed waste on Wednesday, recyclables on Monday.
        "Nevelek, street split by house number": {"street": "Füzike utca 2-52, 1-39"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown street": {"street": "Nincs ilyen utca"},
        "Split street without house numbers": {"street": "Béke út"},
    }

    PARAMS = (
        street(),
        dropdown(
            "green_bin_volume",
            list(god.BINS),
            label=GREEN_BIN_VOLUME,
            default=god.BINS[0],
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your street as in the PDF 'Hulladékszállítási napok utca szerinti "
            "besorolása' on https://godihulladek.hu/nyomtatvany/ (accents and case "
            "optional), e.g. 'Ady Endre utca'. Where the list splits a street by "
            "house number, enter the whole name of your part, e.g. 'Béke út 1-20. és "
            "2-24.'; if you enter the street alone, the error message lists the "
            "parts. Also choose the size of your garden waste bin: the 240 litre one "
            "is emptied less often."
        ),
        "hu": (
            "Az utcát úgy írd be, ahogy a https://godihulladek.hu/nyomtatvany/ "
            "oldalon a „Hulladékszállítási napok utca szerinti besorolása” PDF-ben "
            "szerepel (a kis- és nagybetű mindegy, az ékezetek elhagyhatók), például "
            "„Ady Endre utca”. Ha a lista házszám szerint megosztja az utcát, a te "
            "részed teljes nevét írd be, például „Béke út 1-20. és 2-24.”. Ha csak az "
            "utcát írod be, a hibaüzenet felsorolja a részeit. Válaszd ki a "
            "zöldhulladékos kukád méretét is: a 240 litereset ritkábban ürítik."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            "https://godihulladek.hu/nyomtatvany/", pick=_documents
        ),
        targets=lambda source, documents: documents,
        fetch=retrievers.Request(lambda document, documents, **_: document),
    )
    parse = god.GodCalendarParser()
    transform = ICSTransformer(
        type_value_map={
            god.MIXED: wt.GENERAL_WASTE,
            god.SELECTIVE: wt.RECYCLABLES,
            god.GREEN: wt.GARDEN_WASTE,
        }
    )
