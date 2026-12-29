"""Dél-Kom Dél-Dunántúli Kommunális Szolgáltató Nonprofit Kft. (Pécs, Hungary).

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
a street table.

Some calendars print their days street by street; entering the ``street`` (as
printed in the calendar's street list) reads them. Without it, Barcs, Bonyhád,
Dombóvár, Komló, Pécs and Siklós give an error asking for the street, Sásd and
Szentlőrinc return recyclables and garden waste, Szigetvár recyclables only,
and Villány mixed and garden waste without recyclables. With a street, most
streets of those towns (Pécs: mixed and, for many, recyclables; no garden
waste) get the missing types; where a street's printed days are not clear, some
or all types stay missing. Known gap: some Komló dates in late October are
missing (the PDF cuts that cell off).

Bóly has one recyclables row per district and needs the ``district``
parameter, with the full printed name ("Páros péntek").
In Barcs, streets that are split by house numbers or spelled differently in the
calendar's lists ("Gábor A. u." and "Gábor Áron u.") get only some types or
none.

Harkány prints its mixed-waste dates by season, all for the whole town. Mohács
returns only what its calendar prints for the whole town.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import html
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import field_terms, lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import PagedNames, SuggestedChoices
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import ICSTransformer

_POSTS_URL = "https://delkom.hu/wp-json/wp/v2/posts"
# The "Vidék Település" category (https://delkom.hu/category/videk_telepules/).
_SETTLEMENTS_CATEGORY = 6
_SETTLEMENT_POSTS = (
    f"{_POSTS_URL}?categories={_SETTLEMENTS_CATEGORY}"
    "&per_page=100&orderby=id&_fields=title,content"
)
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

# Link: <https://delkom.hu/wp-json/...&page=2>; rel="next"
_NEXT_PAGE = re.compile(r'<([^<>]+)>;\s*rel="next"')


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


def _settlements(response: Any) -> tuple[list[str], str | None]:
    """The settlements on one page of the category, and the next page."""
    names = ["Pécs"]
    for post in response.json():
        for _href, label in _CALENDAR_LINK.findall(post["content"]["rendered"]):
            name = html.unescape(re.sub(r"<[^>]+>", "", label))
            name = re.sub(r"\s+", " ", name).strip()
            if name and not _NOTICE.match(name):
                names.append(name)
    following = _NEXT_PAGE.search(response.headers.get("link") or "")
    return names, following[1] if following else None


@final
class Source(BaseSource):
    TITLE = "Dél-Kom Dél-Dunántúli Kommunális Szolgáltató Nonprofit Kft."
    DESCRIPTION = (
        "Source for Dél-Kom Dél-Dunántúli Kommunális Szolgáltató Nonprofit Kft. (Pécs) waste calendars: settlements "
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
        "Bóly district": {"municipality": "Bóly", "district": "Páros péntek"},
        "Villány street": {"municipality": "Villány", "street": "Ady Endre fasor"},
        "Harkány": {"municipality": "Harkány"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Bóly without district": {"municipality": "Bóly"},
        "Pécs unknown street": {"municipality": "Pécs", "street": "Nincsilyen utca"},
        "Unknown settlement": {"municipality": "Hatvan"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices(
        municipality=PagedNames(
            lambda source: [_SETTLEMENT_POSTS],
            pick=_settlements,
        )
    )

    STEP_HINTS = StepHints(
        places={
            "Pécs": {
                "confirm": {
                    "en": "The garden waste dates are not shown for Pécs.",
                    "hu": "Pécsen a zöldhulladék dátumai nem jelennek meg.",
                }
            },
            "Barcs": {
                "confirm": {
                    "en": (
                        "For a few streets of Barcs only some waste types have dates, "
                        "because the calendar splits them or spells them in two ways."
                    ),
                    "hu": (
                        "Néhány barcsi utcánál csak egyes hulladékfajták dátumai jelennek "
                        "meg, mert a naptár megosztja vagy kétféleképpen írja őket."
                    ),
                }
            },
        },
        municipality={
            "en": (
                "Choose your settlement. Outlying parts have entries of their own, "
                "e.g. 'Pellérd-Szőlőhegy'. If the collection days differ by street "
                "or district, the next step asks for yours."
            ),
            "hu": (
                "Válaszd ki a településedet. A külső településrészek külön "
                "szerepelnek, például „Pellérd-Szőlőhegy”. Ha a gyűjtési napok "
                "utcánként vagy körzetenként eltérnek, a következő lépésben azt is "
                "kiválaszthatod."
            ),
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as named on its calendar link under "
            "https://delkom.hu/category/videk_telepules/ (accents optional, e.g. "
            "'Abaliget'; outlying parts have their own name, e.g. "
            "'Pellérd-Szőlőhegy'). For Barcs, Bonyhád, Dombóvár, Komló, Pécs, Sásd, Siklós, "
            "Szentlőrinc, Szigetvár and Villány also enter 'Street' as printed in the "
            "calendar's street list; most streets then get the dates that are "
            "otherwise missing (in Pécs garden waste is not returned). For Bóly "
            "enter 'District' with the full name, e.g. 'Páros péntek'; leave it "
            "empty elsewhere. Some Barcs streets (split by house numbers or "
            "spelled two ways in the calendar) get only some waste types or none."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a naptárának linkjén szerepel a "
            "https://delkom.hu/category/videk_telepules/ oldalon (az ékezetek "
            "elhagyhatók), például „Abaliget”. A külső településrészeknek saját nevük "
            "van, például „Pellérd-Szőlőhegy”. Barcson, Bonyhádon, Dombóváron, "
            "Komlón, Pécsen, Sásdon, Siklóson, Szentlőrincen, Szigetváron és "
            "Villányban az „Utca” mezőt is töltsd ki, úgy, ahogy a naptár "
            "utcajegyzékében áll: a legtöbb utcánál így jelennek meg az egyébként "
            "hiányzó dátumok (Pécsen a zöldhulladéké így sem). Bólyban a „Körzet” "
            "mezőbe a teljes nevet írd be, például „Páros péntek”; máshol hagyd "
            "üresen. Néhány barcsi utcánál, amelyet a naptár házszám szerint megoszt "
            "vagy kétféleképpen ír, csak egyes hulladékfajtáknak van dátuma, vagy "
            "egyiknek sincs."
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
    parse = grid.GridCalendarParser(street="street", min_words=30)
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
