"""Gödi Hulladékgazdálkodási Nonprofit Kft. (Göd, Hungary).

The page "Nyomtatvány" links the calendars of all years
(``Hulladeknaptar_2026.pdf``) and the list of the streets' collection days
(``Szallitasi-napok-utca-szerint_2024.10.15.pdf``, still the current one in
December 2026). The calendars from the current year on are read, so next year's
is used as soon as it is linked; that of 2026 appeared on 12 January 2026. Of
several calendars for one year the last uploaded one is used.

The site answers some connections with a bot check ("One moment, please...")
instead of the page; the PDFs are not affected. The page is asked for again a
few times, and an error says so if the check stays.

Both PDFs are read by
:class:`~waste_collection_schedule.service.GodCalendar.GodCalendarParser`.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select, dropdown
from waste_collection_schedule.field_terms import GREEN_BIN_VOLUME
from waste_collection_schedule.service import GodCalendar as god
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_CALENDAR = re.compile(r"naptar[^/]*?(20\d\d)[^/]*\.pdf$", re.IGNORECASE)
_UPLOADED = re.compile(r"/uploads/(\d{4}/\d{2})/")


def _is_bot_check(response: Any) -> bool:
    return "request is being verified" in response.text


def _uploaded(url: str) -> str:
    """The upload month in a link ("2026/01"), empty if it has none."""
    match = _UPLOADED.search(url)
    return match[1] if match else ""


def _documents(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The street list, then the calendars from this year on (else the newest)."""
    if _is_bot_check(response):
        raise ValueError(
            f"{response.url} answered with a bot check instead of the page; "
            "this depends on the connection and may pass by itself"
        )
    by_year: dict[int, str] = {}
    lists: list[str] = []
    for anchor in parsers.HtmlParser("a[href]")(response):
        url = urljoin(str(response.url), str(anchor["href"]))
        if god.STREET_LIST in url.lower():
            lists.append(url)
        elif match := _CALENDAR.search(url):
            year = int(match[1])
            by_year[year] = max(by_year.get(year, url), url, key=_uploaded)
    if not lists or not by_year:
        raise ValueError(f"no calendar or street list linked on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    return [lists[0], *(by_year[year] for year in years)]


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
        cascading_select(
            ("street", field_terms.STREET),
        ),
        dropdown(
            "green_bin_volume",
            list(god.BINS),
            label=GREEN_BIN_VOLUME,
            default=god.BINS[0],
        ),
    )
    get_choices = SuggestedChoices()

    STEP_HINTS = StepHints(
        street={
            "en": (
                "Choose your street. If a part of it (some house numbers or one "
                "side) has an entry of its own and you live there, choose that one."
            ),
            "hu": (
                "Válaszd ki az utcádat. Ha az utca egy része (bizonyos házszámok "
                "vagy az egyik oldala) külön szerepel, és te ott laksz, azt "
                "válaszd."
            ),
        },
        confirm={
            "en": (
                "Also choose the volume of your garden waste bin: the 240 litre one "
                "is emptied less often."
            ),
            "hu": (
                "Válaszd ki a zöldhulladékos kukád méretét is, mert a 240 litereset "
                "ritkábban ürítik."
            ),
        },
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
            "https://godihulladek.hu/nyomtatvany/",
            pick=_documents,
            # The bot check page reloads itself after a few seconds.
            retry_if=_is_bot_check,
            retries=3,
            retry_delay=6,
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
