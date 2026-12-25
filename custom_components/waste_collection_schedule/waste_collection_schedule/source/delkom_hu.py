"""Dél-Kom Nonprofit Kft. (Pécs, Hungary).

Dél-Kom serves about 320 settlements in Baranya, Somogy and Tolna county. The
schedule page ("Hulladékszállítási menetrendek" > "Vidék") is a WordPress
category with one post per settlement, and each post links the settlement's
annual calendar by name: "Abaliget" -> ``/letoltes/hulladeknaptar/Abaliget.pdf``.
A few posts link further calendars for outlying parts, each under its own name
("Pellérd-Szőlőhegy", "Barcs-Drávaszentes", "Görcsönydoboka"). The posts are
searched through the site's WordPress REST API and the calendar is picked by
its link text. A post may also link a change notice for the same calendar
("Kisdobsza – november 1-jétől", ``/letoltes/hulladeknaptar-nov1/``): it is
fetched with the annual calendar, and the parser applies it from its date on.

The file name carries no year: the provider replaces the file in place for the
new year, and the year is read from the PDF heading. ``KEEP_CURRENT_YEAR``
keeps the last days of the old year once the new file has replaced it.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Pécs is not in that category: its calendar is linked from its own page and is
a street table. Where the mixed waste day depends on the street, entering the
``street`` (as printed in the calendar's street list) adds the mixed waste
dates; in Pécs it also adds the recyclables dates for many streets (garden
waste is not read there). In Bonyhád, Dombóvár, Komló, Sásd, Siklós and
Szigetvár only the mixed waste dates are returned, and in Szentlőrinc little
else (what its November change notice prints). Known gap: some Komló dates in
late October are missing (the PDF cuts that cell off).

Not supported: Barcs, Bóly and Villány (rows per district that
cannot be read reliably). Harkány and Mohács return only what their calendar
prints for the whole town.
"""

from __future__ import annotations

import html
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality, street
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_POSTS_URL = "https://delkom.hu/wp-json/wp/v2/posts"
# The "Vidék Település" category (https://delkom.hu/category/videk_telepules/).
_SETTLEMENTS_CATEGORY = 6
# Pécs has no post among them: its calendar (a street table) has its own page.
_PECS_PAGE = "https://delkom.hu/pecs-hulladeknaptar/"
# <a href='https://delkom.hu/letoltes/hulladeknaptar/Abaliget.pdf'>Abaliget</a>
_CALENDAR_LINK = re.compile(
    r"<a\b[^>]*?href=[\"']([^\"']*/letoltes/hulladeknaptar[^/\"']*/[^/\"']+\.pdf)"
    r"[\"'][^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
# "Kisdobsza – november 1-jétől": a change notice for the calendar "Kisdobsza".
_NOTICE = re.compile(r"^(.+?)\s+[–—-]\s+\S")


def _is_pecs(municipality: str) -> bool:
    return lookups.normalize_loose(municipality) == lookups.normalize_loose("Pécs")


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The annual calendar named like the settlement, then its change notices."""
    if _is_pecs(params["municipality"]):
        # <a href=".../Pecs.pdf">2026. évi hulladéknaptár letöltése</a>
        urls = [
            urljoin(str(response.url), href)
            for href, _label in _CALENDAR_LINK.findall(response.text)
        ]
        if not urls:
            raise ValueError(f"no waste calendar linked on {response.url}")
        return list(dict.fromkeys(urls))
    calendars: dict[str, list[str]] = {}
    notices: dict[str, list[str]] = {}
    for post in response.json():
        for href, label in _CALENDAR_LINK.findall(post["content"]["rendered"]):
            name = html.unescape(re.sub(r"<[^>]+>", "", label))
            name = re.sub(r"\s+", " ", name).strip()
            url = urljoin(str(response.url), href)
            notice = _NOTICE.match(name)
            if notice:
                urls = notices.setdefault(lookups.normalize_loose(notice[1]), [])
                if url not in urls:
                    urls.append(url)
            elif name:
                calendars.setdefault(name, [url])
    if not calendars:
        raise SourceArgumentNotFound("municipality", params.get("municipality"))
    for name, urls in calendars.items():
        urls.extend(notices.get(lookups.normalize_loose(name), []))
    return lookups.resolve(
        calendars,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


@final
class Source(BaseSource):
    TITLE = "Dél-Kom Nonprofit Kft."
    DESCRIPTION = (
        "Source for Dél-Kom Nonprofit Kft. (Pécs) waste calendars: settlements "
        "in Baranya, Somogy and Tolna county, Hungary."
    )
    URL = "https://delkom.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    KEEP_CURRENT_YEAR = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Erdősmecske": {"municipality": "erdosmecske"},
        "Pellérd-Szőlőhegy": {"municipality": "Pellérd-Szőlőhegy"},
        "Kisdobsza (change notice)": {"municipality": "Kisdobsza"},
        "Abaliget": {"municipality": "Abaliget"},
        "Pécs street": {"municipality": "Pécs", "street": "Kiskerti dűlő"},
        "Pécs street with recyclables": {
            "municipality": "Pécs",
            "street": "Abaligeti út",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Sásd (street table)": {"municipality": "Sásd"},
        "Pécs unknown street": {"municipality": "Pécs", "street": "Nincsilyen utca"},
        "Villány (district rows)": {"municipality": "Villány"},
        "Unknown settlement": {"municipality": "Hatvan"},
    }

    PARAMS = (municipality(), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as named on its calendar link under "
            "https://delkom.hu/category/videk_telepules/ (accents optional, e.g. "
            "'Abaliget'; outlying parts have their own name, e.g. "
            "'Pellérd-Szőlőhegy'). For Bonyhád, Dombóvár, Komló, Pécs, Sásd, Siklós, "
            "Szentlőrinc and Szigetvár also enter 'Street' as printed in the calendar's street "
            "list; this gives the mixed waste dates and, for many Pécs streets, "
            "the recyclables dates. Not supported: Barcs, "
            "Bóly and Villány (their days differ by district)."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            lambda municipality, **_: (
                _PECS_PAGE if _is_pecs(municipality) else _POSTS_URL
            ),
            params=lambda municipality, **_: (
                {}
                if _is_pecs(municipality)
                else {
                    "categories": _SETTLEMENTS_CATEGORY,
                    "search": municipality,
                    "per_page": 100,
                    "_fields": "title,content",
                }
            ),
            pick=_calendars,
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    # The outlying parts with only the weekly mixed-waste round print ~45 words.
    parse = grid.GridCalendarParser(district=None, street="street", min_words=30)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
