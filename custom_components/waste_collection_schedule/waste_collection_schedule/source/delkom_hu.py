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

The file name carries no year, and the year is read from the PDF heading. Next
year's calendar is linked beside the current one, in a folder of its year and with
the year in the link text ("Abaliget – 2027", ``/letoltes/hulladeknaptar/2027/``).
Once that year has begun, only the calendars of the year folders are read: the old
one may name other districts (Bóly). Before 2027 the provider replaced the file in
place. ``KEEP_CURRENT_YEAR`` keeps the last days of the old year.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Pécs is not in that category: its calendar is linked from its own page and is
a street table.

Some calendars print their days street by street; entering the ``street`` (as
printed in the calendar's street list) reads them. Without it, Bonyhád,
Dombóvár, Komló and Pécs give an error asking for the street, Sásd returns
recyclables and garden waste, Siklós mixed waste only, Szigetvár recyclables
only (2027: with garden waste), and Villány mixed and garden waste without
recyclables. With a street, most streets of those towns (Pécs: mixed and, for
many, recyclables; no garden waste) get the missing types; where a street's
printed days are not clear, some or all types stay missing. Known gap: some
Komló dates in late October 2026 are missing (the PDF cuts that cell off).

The 2027 calendars of Barcs, Siklós, Szalánta and Szentlőrinc print two weekdays
for the whole town: mixed waste is collected on both (see ``_TWICE_A_WEEK``).
Sásd prints its mixed rounds by district and Orfű its year-round zone "I/A",
both with the streets: they need ``street``.

A part of a town with a mixed-waste line of its own (Kisújbánya in Hosszúhetény,
Dióspuszta in Somogyapáti) is chosen with ``district``; without it the town's day
is given. Bóly has one recyclables row per district and needs ``district`` too,
with the full printed name ("Páros csütörtök" in 2027).
In Barcs, streets that are split by house numbers or spelled differently in the
calendar's lists ("Gábor A. u." and "Gábor Áron u.") get only some types or
none.

Known gaps of the 2027 calendars: no mixed waste for Orfű's zones "I/B", "II" and
"III", whose off-season rounds depend on the kind of property; no recyclables for
Komló's blocks of flats (a weekly round) or for streets listed both with them and
with the houses. Barcs-Drávaszentes, Barcs-Somogytarnóca and Szigetvár,
Zsibót-Becefa have no 2027 calendar of their own.

Harkány prints its mixed-waste dates by season, all for the whole town. Mohács
returns only what its calendar prints for the whole town, and the bulky waste days
of the ``street``.

The bulky waste days printed beside the table are read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`. The towns that
print them by street (Barcs, Komló, Pécs, Siklós, ...) need the ``street`` for them.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import html
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality, street
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

# Weekdays (Monday is 0) of the 2027 calendars that print one pair for the whole
# town. Each is twice a week: the provider's 2026 calendars of Barcs, Siklós and
# Szentlőrinc list every street under such a pair, with both days dated, and
# Szalánta's line says "hétfő és csütörtök". Used only while the calendar prints
# exactly these weekdays.
_TWICE_A_WEEK = {
    town: {town: days}
    for town, days in (
        ("Barcs", {0, 3}),
        ("Siklós", {1, 4}),
        ("Szalánta", {0, 3}),
        ("Szentlőrinc", {1, 4}),
    )
}

_POSTS_URL = "https://delkom.hu/wp-json/wp/v2/posts"
# The "Vidék Település" category (https://delkom.hu/category/videk_telepules/).
_SETTLEMENTS_CATEGORY = 6
# Pécs has no post among them: its calendar (a street table) has its own page.
_PECS_PAGE = "https://delkom.hu/pecs-hulladeknaptar/"
# <a href='https://delkom.hu/letoltes/hulladeknaptar/Abaliget.pdf'>Abaliget</a>
_CALENDAR_LINK = re.compile(
    r"<a\b[^>]*?href=[\"']([^\"']*/letoltes/hulladeknaptar[^/\"']*/"
    r"(?:20\d\d/)?[^/\"']+\.pdf)"
    r"[\"'][^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
# "Abaliget – 2027": the calendar "Abaliget" of that year.
_NAMED_YEAR = re.compile(r"\s+[–—-]\s+20\d\d$")
# "Kisdobsza – november 1-jétől": a change notice for the calendar "Kisdobsza".
_NOTICE = re.compile(r"^(.+?)\s+[–—-]\s+\S")
# "/letoltes/hulladeknaptar/2027/Abaliget.pdf"
_YEAR_FOLDER = re.compile(r"/(20\d\d)/[^/]+$")


def _current(urls: list[str]) -> list[str]:
    """Without the calendars that one of this year's folder replaces."""
    this_year = datetime.date.today().year
    years = {url: int(m[1]) for url in urls if (m := _YEAR_FOLDER.search(url))}
    if this_year not in years.values():
        return urls
    return [url for url in urls if years.get(url, 0) >= this_year]


def _is_pecs(municipality: str) -> bool:
    return lookups.normalize_loose(municipality) == lookups.normalize_loose("Pécs")


def _calendars(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The annual calendars named like the settlement, then its change notices."""
    if _is_pecs(params["municipality"]):
        # <a href=".../Pecs.pdf">2026. évi hulladéknaptár letöltése</a>
        urls = [
            urljoin(str(response.url), href)
            for href, _label in _CALENDAR_LINK.findall(response.text)
        ]
        if not urls:
            raise ValueError(f"no waste calendar linked on {response.url}")
        return _current(list(dict.fromkeys(urls)))
    calendars: dict[str, list[str]] = {}
    # The years may punctuate a name differently ("Szigetvár,Zsibót-Becefa" and
    # "Szigetvár, Zsibót-Becefa – 2027"): the first spelling stands for both.
    printed: dict[str, str] = {}
    notices: dict[str, list[str]] = {}
    for post in response.json():
        for href, label in _CALENDAR_LINK.findall(post["content"]["rendered"]):
            name = html.unescape(re.sub(r"<[^>]+>", "", label))
            name = _NAMED_YEAR.sub("", re.sub(r"\s+", " ", name).strip())
            url = urljoin(str(response.url), href)
            notice = _NOTICE.match(name)
            if notice:
                urls = notices.setdefault(lookups.normalize_loose(notice[1]), [])
                if url not in urls:
                    urls.append(url)
            elif name:
                name = printed.setdefault(lookups.normalize_loose(name), name)
                urls = calendars.setdefault(name, [])
                if url not in urls:
                    urls.append(url)
    if not calendars:
        raise SourceArgumentNotFound("municipality", params.get("municipality"))
    current = {
        name: _current(urls) + notices.get(lookups.normalize_loose(name), [])
        for name, urls in calendars.items()
    }
    return lookups.resolve(
        current,
        params.get("municipality"),
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


@final
class Source(BaseSource):
    TITLE = "Dél-Kom Dél-Dunántúli Nonprofit Kft."
    DESCRIPTION = (
        "Source for Dél-Kom Dél-Dunántúli Nonprofit Kft. (Pécs) waste calendars: "
        "settlements in Baranya, Somogy and Tolna county, Hungary."
    )
    URL = "https://delkom.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    KEEP_CURRENT_YEAR = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Erdősmecske": {"municipality": "erdosmecske"},
        "Pellérd-Szőlőhegy": {"municipality": "Pellérd-Szőlőhegy"},
        "Kisdobsza (change notice)": {"municipality": "Kisdobsza"},
        "Abaliget": {"municipality": "Abaliget"},
        "Pécs street": {"municipality": "Pécs", "street": "Kiskerti dűlő"},
        "Harkány street": {"municipality": "Harkány", "street": "Ady Endre u."},
        "Pécs street with recyclables": {
            "municipality": "Pécs",
            "street": "Abaligeti út",
        },
        "Villány street": {"municipality": "Villány", "street": "Ady Endre fasor"},
        "Harkány": {"municipality": "Harkány"},
        "Szentlőrinc (twice a week)": {"municipality": "Szentlőrinc"},
        "Sásd street": {"municipality": "Sásd", "street": "Arad u."},
        "Hosszúhetény part": {
            "municipality": "Hosszúhetény",
            "district": "Kisújbánya",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Bóly without district": {"municipality": "Bóly"},
        "Pécs unknown street": {"municipality": "Pécs", "street": "Nincsilyen utca"},
        "Unknown settlement": {"municipality": "Hatvan"},
    }

    PARAMS = (municipality(), district(optional=True), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as named on its calendar link under "
            "https://delkom.hu/category/videk_telepules/ (accents optional, e.g. "
            "'Abaliget'; outlying parts have their own name, e.g. "
            "'Pellérd-Szőlőhegy'). For Barcs, Bonyhád, Dombóvár, Komló, Orfű, Pécs, "
            "Sásd, Siklós, Szentlőrinc, Szigetvár and Villány also enter 'Street' as "
            "printed in the calendar's street list; most streets then get the dates "
            "that are otherwise missing (in Pécs garden waste is not returned; in Orfű "
            "only the streets of zone I/A get mixed waste). For Bóly enter 'District' "
            "with the full name, e.g. 'Páros csütörtök'. In Kisújbánya (municipality "
            "'Hosszúhetény') and Dióspuszta (municipality 'Somogyapáti') enter that "
            "name as 'District' for their own mixed-waste day. Leave 'District' empty "
            "elsewhere. Some Barcs streets (split by house numbers or "
            "spelled two ways in the calendar) get only some waste types or none.\n\n"
            "The bulky waste days printed in the calendar are returned too. Where they "
            "differ by street (all the towns above except Bóly and Orfű, and Harkány, "
            "Hosszúhetény, Kozármisleny, Mágocs, Mohács and Pécsvárad), enter 'Street'; "
            "a street with two different days gets none." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a naptárának linkjén szerepel a "
            "https://delkom.hu/category/videk_telepules/ oldalon (az ékezetek "
            "elhagyhatók), például „Abaliget”. A külső településrészeknek saját nevük "
            "van, például „Pellérd-Szőlőhegy”. Barcson, Bonyhádon, Dombóváron, "
            "Komlón, Orfűn, Pécsen, Sásdon, Siklóson, Szentlőrincen, Szigetváron és "
            "Villányban az „Utca” mezőt is töltsd ki, úgy, ahogy a naptár "
            "utcajegyzékében áll: a legtöbb utcánál így jelennek meg az egyébként "
            "hiányzó dátumok (Pécsen a zöldhulladéké így sem; Orfűn vegyes hulladék "
            "csak az I/A övezet utcáiban van). Bólyban a „Körzet” mezőbe a teljes "
            "nevet írd be, például „Páros csütörtök”. Kisújbányán (település: "
            "„Hosszúhetény”) és Dióspusztán (település: „Somogyapáti”) ezt a nevet írd "
            "a „Körzet” mezőbe a saját vegyeshulladék-naphoz. Máshol a „Körzet” mezőt "
            "hagyd üresen. Néhány barcsi utcánál, amelyet a naptár házszám szerint megoszt "
            "vagy kétféleképpen ír, csak egyes hulladékfajtáknak van dátuma, vagy "
            "egyiknek sincs.\n\n"
            "A naptárba nyomtatott lomtalanítási napokat is megkapod. Ahol ezek utcánként "
            "eltérnek (a fenti városok Bóly és Orfű kivételével, valamint Harkány, "
            "Hosszúhetény, Kozármisleny, Mágocs, Mohács és Pécsvárad), az „Utca” mezőt "
            "is töltsd ki; ha egy utcának két különböző napja van, nem kap dátumot."
            + PROVIDER_FINDER["hu"]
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
    parse = bulky.WithBulkyDays(
        grid.GridCalendarParser(
            street="street", min_words=30, mixed_days=_TWICE_A_WEEK, named_parts=True
        )
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
