"""Eko Stela waste collection schedules, Poland.

Eko Stela publishes one page per municipality with yearly PDF calendars.  The
source follows the schedules linked for the current and next calendar year,
as published on https://ekostela.pl/harmonogram-wywozu-odpadow.

The PDFs use several layouts:

* Cieszyn prints separate segregated- and mixed-waste calendars with coloured
  rejon / weekday groups (a second colour outlines the special waste dates in
  the segregated calendar).
* Hażlach prints two side-by-side month grids (bins and bags) with filled
  cells and outlined cells for additional rounds.
* Wisła prints one calendar with filled cells plus outlined cells for bulky and
  mixed-use/hotel collections.
* Istebna (and its villages Jaworzynka and Koniaków) prints colour-coded
  street groups, with an all-year mixed/segregated/bio schedule and an
  April-October mixed/bio schedule.  The 2026 Istebna PDF is pure vector
  artwork; both layouts are read from the vector grid.
* Skoczów prints a vector-only calendar with grey and red day cells.
"""

import datetime
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.regions import region
from waste_collection_schedule.service.MarkedPdfCalendar import MarkedPdfCalendarParser
from waste_collection_schedule.service.VectorPdfCalendar import VectorPdfCalendarParser
from waste_collection_schedule.transformers import JsonTransformer

_BASE_URL = "https://ekostela.pl"
_INDEX_URL = f"{_BASE_URL}/harmonogram-wywozu-odpadow"
_YEAR_RE = re.compile(r"\b(20\d{2})\b")

_MUNICIPALITIES = {
    "Cieszyn": "cieszyn",
    "Hażlach": "hazlach",
    "Wisła": "wisla",
    "Istebna": "istebna",
    "Skoczów": "skoczow",
}
_MUNICIPALITY_MAP = {name: name for name in _MUNICIPALITIES}

_MONTHS = (
    "styczeń",
    "luty",
    "marzec",
    "kwiecień",
    "maj",
    "czerwiec",
    "lipiec",
    "sierpień",
    "wrzesień",
    "październik",
    "listopad",
    "grudzień",
)
_WEEKDAYS_CIESZYN = ("Pn", "Wt", "Śr", "Cz", "Pt", "So", "N")
_WEEKDAYS_HAZLACH = ("Pn", "Wt", "Śr", "Cz", "Pt", "So", "Ni")
_WEEKDAYS_PO = ("Po", "Wt", "Śr", "Cz", "Pi", "So", "Ni")

_CIESZYN_REJONS = ("Rejon I", "Rejon II", "Rejon III", "Rejon IV")
_CIESZYN_WEEKDAYS = ("Poniedziałek", "Wtorek", "Środa", "Czwartek")
_CIESZYN_REJON_KEYS = {
    "Rejon I": "seg_rejon_i",
    "Rejon II": "seg_rejon_ii",
    "Rejon III": "seg_rejon_iii",
    "Rejon IV": "seg_rejon_iv",
}
_CIESZYN_WEEKDAY_KEYS = {
    "Poniedziałek": "mix_poniedzialek",
    "Wtorek": "mix_wtorek",
    "Środa": "mix_sroda",
    "Czwartek": "mix_czwartek",
}

_HAZLACH_AREAS = (
    "Brzezówka",
    "Hażlach cz. 1",
    "Hażlach cz. 2",
    "Kończyce Wielkie cz. 1",
    "Kończyce Wielkie cz. 2",
    "Pogwizdów cz. 1",
    "Pogwizdów cz. 2",
    "Rudnik",
    "Zamarski",
)

_WISLA_AREAS = (
    "Jawornik",
    "Centrum",
    "Centrum i Głębce",
    "Centrum i Obłaziec (1 Maja)",
    "Centrum i Obłaziec (Boczna)",
    "Czarne",
    "Głębce",
    "Malinka",
    "Malinka i Nowa Osada",
    "Nowa Osada",
)

_SKOCZOW_AREAS = (
    "Bładnice, Harbutowice",
    "Kiczyce, Pogórze",
    "Międzyświeć",
    "Ochaby Wielkie, Ochaby Małe",
    "Pierściec, Kowale",
    "Skoczów (firmy i gospodarstwa wielorodzinne)",
    "Skoczów (gospodarstwa jednorodzinne)",
    "Wiślica, Wilamowice",
)
_SKOCZOW_AREA_ALIASES = {"Ochaby": "Ochaby Wielkie, Ochaby Małe"}

# (village, parser colour key, street list printed in the PDF)
_ISTEBNA_GROUPS = (
    (
        "Istebna",
        "ist_orange",
        "Miki, Kiepki, Gazury, Szymcze, Bystre, Suszki, Las, Jasnowice",
    ),
    (
        "Istebna",
        "ist_magenta",
        (
            "Kubalonka, Wyszni Pole, Olecki, Mikszówka, Tokarzonka, "
            "Rechtorzonka, Wilcze, Polanka"
        ),
    ),
    (
        "Istebna",
        "ist_purple",
        "Pietraszonka, Stecówka, Łączyna, Skała, Mlaskawka, Zagroń, Zaolzie",
    ),
    (
        "Istebna",
        "ist_redorange",
        "Beskid, Bryje, Zadolina, Poloki, Wojtosze, Szarce, Burowie, Kohuty",
    ),
    (
        "Istebna",
        "ist_lime",
        (
            "Andziołówka, Połom, Leszczyna koło Tartaku, Tartak, Bucznik, "
            "Dzielec, Potoczki"
        ),
    ),
    (
        "Istebna",
        "ist_periwinkle",
        (
            "Gliniane, Centrum, Wojtki, Kepka, Kawule, Kulonki, Kubale, "
            "Michałki, Haratyki"
        ),
    ),
    (
        "Jaworzynka",
        "jaw_green",
        "Zapasieki Górne i Dolne, Szkawlonka, Wielki Potok, Wyrchczadeczka",
    ),
    (
        "Jaworzynka",
        "jaw_brown",
        (
            "Czadeczka Górna i Dolna, Kikula, Zakikula, Zagroń, Maciejka, "
            "Mały Potok, Krężelka, Siwoniowskie, Stefanka, Śliwkula, Sałasz"
        ),
    ),
    (
        "Jaworzynka",
        "jaw_gray",
        (
            "Małysze, Byrty, Jasie, Czepczory, Klimki, Krzyżowa, Czerchla, "
            "Stańki, Gorzołki"
        ),
    ),
    (
        "Jaworzynka",
        "jaw_purple",
        (
            "Korbasy, Łupienie, Waszuty, Klimasy, Wawrzacze, Szkawrany, "
            "Trzycatek, Małejurki, Polana, Duraje, Bestwiny, Kawuloki"
        ),
    ),
    (
        "Jaworzynka",
        "jaw_magenta",
        "Łabaje, Dragony, Biłki, Łacki, Kopanice, Słowioki, Groń, Ondrusze",
    ),
    (
        "Koniaków",
        "kon_blue",
        (
            "Cisowe, Bąbolówka, Jasiówka, Wołowa, Kościanowice Koło SKR, "
            "Koło Butanowicza w kierunku Rastoki, Brzestowe"
        ),
    ),
    (
        "Koniaków",
        "kon_red",
        ("Tyniok, Zimna Woda, Szkatułka, Sztoczek, Polana, Żurówka, Rastoka po sklep"),
    ),
    (
        "Koniaków",
        "kon_cyan",
        (
            "Matyska, Pustki, Dachtony z prawej strony drogi, Gronik, Bukowina, "
            "Centrum z prawej strony"
        ),
    ),
    (
        "Koniaków",
        "kon_dgreen",
        (
            "Pietraszyna, Gołówka, Ochodzita, Szańce, z prawej strony drogi, "
            "Legiery, Kosarzyska, Rupienka, Pańska Łąka"
        ),
    ),
    (
        "Koniaków",
        "kon_yellow",
        "Deje, Centrum, Szańce i Dachtony z lewej strony w kierunku Ochodzitej",
    ),
)
_ISTEBNA_AREA_GROUPS = {
    f"{village}: {streets}": (village, key) for village, key, streets in _ISTEBNA_GROUPS
}

_AREA_CHOICES = {
    "Cieszyn": _CIESZYN_REJONS,
    "Hażlach": _HAZLACH_AREAS,
    "Wisła": _WISLA_AREAS,
    "Istebna": tuple(_ISTEBNA_AREA_GROUPS),
    "Skoczów": _SKOCZOW_AREAS,
}

_PARSERS: dict[str, Any] = {
    "cieszyn_seg": MarkedPdfCalendarParser(
        months=_MONTHS,
        weekdays=_WEEKDAYS_CIESZYN,
        year_pattern=r"\b(20\d{2})\b",
        colors={
            "seg_rejon_i": ((0.0, 0.498, 1.0), (0.259, 0.522, 0.957)),
            "seg_rejon_ii": ((1.0, 1.0, 0.0),),
            "seg_rejon_iii": ((0.494, 0.824, 0.169),),
            "seg_rejon_iv": ((1.0, 0.0, 0.0),),
            "seg_special": ((0.404, 0.306, 0.655),),
        },
        pages=(0,),
        max_duplicate_day_repairs=5,
    ),
    "cieszyn_mix": MarkedPdfCalendarParser(
        months=_MONTHS,
        weekdays=_WEEKDAYS_CIESZYN,
        year_pattern=r"\b(20\d{2})\b",
        colors={
            "mix_poniedzialek": ((1.0, 0.0, 0.0),),
            "mix_wtorek": ((0.259, 0.522, 0.957),),
            "mix_sroda": ((1.0, 1.0, 0.0),),
            "mix_czwartek": ((0.494, 0.824, 0.169),),
        },
        pages=(0,),
        max_duplicate_day_repairs=5,
    ),
    "hazlach": MarkedPdfCalendarParser(
        months=_MONTHS,
        weekdays=_WEEKDAYS_HAZLACH,
        year_pattern=r"\b(20\d{2})\b",
        colors={
            "hazlach_mixed": ((1.0, 0.753, 0.0),),
            "hazlach_mixed_ash": (
                (0.588, 0.588, 0.588),
                (0.651, 0.651, 0.651),
                (0.749, 0.749, 0.749),
            ),
            "hazlach_mixed_bulky": ((0.31, 0.506, 0.741),),
            "hazlach_bulky": ((0.0, 0.69, 0.314),),
            "hazlach_segregated": ((1.0, 0.0, 0.0),),
        },
        outline_colors={
            "hazlach_bio": ((1.0, 0.0, 0.0),),
            "hazlach_ash": ((0.0, 0.0, 0.0),),
        },
        pages=(0,),
        grids=2,
        max_duplicate_day_repairs=5,
    ),
    "wisla": MarkedPdfCalendarParser(
        months=_MONTHS,
        weekdays=_WEEKDAYS_PO,
        year_pattern=r"\b(20\d{2})\b",
        colors={"wisla_standard": ((1.0, 1.0, 0.6),)},
        outline_colors={
            "wisla_hotel": ((0.0, 0.0, 0.0),),
            "wisla_bulky": ((1.0, 0.0, 0.0),),
        },
        pages=(0,),
    ),
    "istebna": VectorPdfCalendarParser(
        colors={
            "ist_orange": ((1.0, 0.8, 0.4),),
            "ist_magenta": ((1.0, 0.0, 1.0),),
            "ist_lime": ((0.6, 1.0, 0.4),),
            "ist_periwinkle": ((0.4, 0.4, 1.0),),
            "ist_redorange": ((1.0, 0.2, 0.0),),
            "ist_purple": ((0.4, 0.0, 0.4),),
        },
        year=r"(20\d{2})",
        pages=(0,),
        tolerance=0.05,
    ),
    "jaworzynka": VectorPdfCalendarParser(
        colors={
            "jaw_green": ((0.0, 1.0, 0.0),),
            "jaw_brown": ((0.8, 0.4, 0.0),),
            "jaw_gray": ((0.502, 0.502, 0.502),),
            "jaw_purple": (
                (0.439, 0.188, 0.627),
                (0.592, 0.361, 0.796),
            ),
            "jaw_magenta": ((1.0, 0.0, 1.0),),
        },
        year=r"(20\d{2})",
        pages=(0,),
        tolerance=0.05,
    ),
    "koniakow": VectorPdfCalendarParser(
        colors={
            "kon_blue": ((0.0, 0.125, 0.376), (0.0, 0.2, 0.6)),
            "kon_red": ((1.0, 0.0, 0.0),),
            "kon_cyan": ((0.0, 0.8, 1.0),),
            "kon_dgreen": ((0.0, 0.4, 0.0),),
            "kon_yellow": ((1.0, 1.0, 0.0),),
        },
        year=r"(20\d{2})",
        pages=(0,),
        tolerance=0.05,
    ),
    "skoczow": VectorPdfCalendarParser(
        colors={
            "skoczow_gray": ((0.702, 0.702, 0.702), (0.749, 0.749, 0.749)),
            "skoczow_red": ((1.0, 0.0, 0.0),),
        },
        year=r"(20\d{2})",
        pages=(0,),
        tolerance=0.05,
    ),
}

_TYPE_VALUE_MAP = {
    "seg_rejon_i": wt.RECYCLABLES,
    "seg_rejon_ii": wt.RECYCLABLES,
    "seg_rejon_iii": wt.RECYCLABLES,
    "seg_rejon_iv": wt.RECYCLABLES,
    "seg_special": [
        wt.BULKY_WASTE,
        wt.HAZARDOUS,
        wt.ELECTRONICS,
        wt.TEXTILES,
    ],
    "mix_poniedzialek": wt.GENERAL_WASTE,
    "mix_wtorek": wt.GENERAL_WASTE,
    "mix_sroda": wt.GENERAL_WASTE,
    "mix_czwartek": wt.GENERAL_WASTE,
    "hazlach_mixed": wt.GENERAL_WASTE,
    "hazlach_mixed_ash": wt.GENERAL_WASTE,
    "hazlach_mixed_bulky": [wt.GENERAL_WASTE, wt.BULKY_WASTE],
    "hazlach_ash": wt.OTHER,
    "hazlach_bio": wt.ORGANIC,
    "hazlach_bulky": [wt.BULKY_WASTE, wt.ELECTRONICS],
    "hazlach_segregated": wt.RECYCLABLES,
    "wisla_standard": [wt.GENERAL_WASTE, wt.RECYCLABLES],
    "wisla_hotel": [wt.GENERAL_WASTE, wt.RECYCLABLES],
    "wisla_bulky": wt.BULKY_WASTE,
    "istebna_main": [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.ORGANIC],
    "istebna_seasonal": [wt.GENERAL_WASTE, wt.ORGANIC],
    "skoczow_gray": wt.GENERAL_WASTE,
    "skoczow_red": wt.RECYCLABLES,
}

_ROUTE_TOKENS = {
    "hazlach": (
        "brzezowka",
        "hazlach-cz",
        "konczyce-wielkie",
        "pogwizdow",
        "rudnik",
        "zamarski",
    ),
    "wisla": (
        "jawornik",
        "centrum",
        "czarne",
        "glebce",
        "malinka",
        "nowa-osada",
    ),
    "istebna": ("istebna",),
    "jaworzynka": ("jaworzynka",),
    "koniakow": ("koniakow",),
    "skoczow": (
        "bladnice-harbutowice",
        "kiczyce-pogorze",
        "miedzyswiec",
        "ochaby-wielkie",
        "piersciec-kowale",
        "skoczow",
        "wislica-wilamowice",
    ),
}


def _resolve_municipality(value: object) -> str:
    if value in (None, ""):
        raise SourceArgumentRequiredWithSuggestions(
            "municipality", "select a municipality.", list(_MUNICIPALITIES)
        )
    return lookups.resolve(
        _MUNICIPALITY_MAP,
        value,
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _resolve_choice(mapping: dict[str, Any], value: object, *, argument: str) -> Any:
    return lookups.resolve(
        mapping, value, argument=argument, normalize=lookups.normalize_loose
    )


def _resolve_cieszyn_rejon(area: object) -> str:
    return _resolve_choice(_CIESZYN_REJON_KEYS, area, argument="area")


def _resolve_cieszyn_weekday(weekday: object) -> str:
    if weekday in (None, ""):
        raise SourceArgumentRequiredWithSuggestions(
            "weekday",
            "required for Cieszyn (choose the weekday group from the mixed-waste "
            "PDF street list).",
            list(_CIESZYN_WEEKDAYS),
        )
    return _resolve_choice(_CIESZYN_WEEKDAY_KEYS, weekday, argument="weekday")


def _resolve_istebna_area(area: object) -> tuple[str, str]:
    return _resolve_choice(_ISTEBNA_AREA_GROUPS, area, argument="area")


def _resolve_area(municipality: str, area: object) -> Any:
    if municipality == "Cieszyn":
        return area
    if municipality == "Hażlach":
        return _resolve_choice(
            {name: name for name in _HAZLACH_AREAS}, area, argument="area"
        )
    if municipality == "Wisła":
        return _resolve_choice(
            {name: name for name in _WISLA_AREAS}, area, argument="area"
        )
    if municipality == "Istebna":
        return _resolve_istebna_area(area)
    mapping = {name: name for name in _SKOCZOW_AREAS}
    mapping.update(_SKOCZOW_AREA_ALIASES)
    return _resolve_choice(mapping, area, argument="area")


def _page_url(*, municipality: object = None, **_: Any) -> str:
    name = _resolve_municipality(municipality)
    return f"{_INDEX_URL}/{_MUNICIPALITIES[name]}"


def _link_area(municipality: str, label: str) -> Any:
    if municipality == "Wisła":
        base = label.split(" (ulice:", 1)[0].strip()
        if base == "Centrum i Obłaziec":
            if "1 Maja" in label:
                return "Centrum i Obłaziec (1 Maja)"
            if "Boczna" in label:
                return "Centrum i Obłaziec (Boczna)"
            return None
        try:
            return _resolve_choice(
                {name: name for name in _WISLA_AREAS}, base, argument="area"
            )
        except SourceArgumentNotFoundWithSuggestions:
            return None

    area = re.split(r"\s+-\s+harmonogram\b", label, maxsplit=1, flags=re.I)[0]
    area = area.strip()
    if municipality == "Hażlach":
        try:
            return _resolve_choice(
                {name: name for name in _HAZLACH_AREAS}, area, argument="area"
            )
        except SourceArgumentNotFoundWithSuggestions:
            return None
    if municipality == "Skoczów":
        mapping = {name: name for name in _SKOCZOW_AREAS}
        mapping.update(_SKOCZOW_AREA_ALIASES)
        try:
            return _resolve_choice(mapping, area, argument="area")
        except SourceArgumentNotFoundWithSuggestions:
            return None
    if municipality == "Istebna":
        for village in ("Istebna", "Jaworzynka", "Koniaków"):
            if lookups.normalize_loose(village) == lookups.normalize_loose(area):
                return village
        return None
    return None


def _schedule_urls(
    response: Any,
    *_keys: Any,
    municipality: object = None,
    area: object = None,
    weekday: object = None,
    **_: Any,
) -> list[str]:
    name = _resolve_municipality(municipality)
    allowed_years = {
        datetime.date.today().year,
        datetime.date.today().year + 1,
    }

    links: list[tuple[int, str, str]] = []
    soup = BeautifulSoup(response.text, "html.parser")
    base = str(getattr(response, "url", "") or _INDEX_URL)
    for anchor in soup.select(".commune__schedules a[href]"):
        label = " ".join(anchor.get_text(" ", strip=True).split())
        href = str(anchor["href"])
        if "harmonogram" not in label.casefold():
            continue
        if not href.split("?", 1)[0].casefold().endswith(".pdf"):
            continue
        match = _YEAR_RE.search(label) or _YEAR_RE.search(href)
        if match is None:
            continue
        year = int(match.group(1))
        if year not in allowed_years:
            continue
        links.append((year, label, urljoin(base, href)))
    if not links:
        raise ValueError(
            f"No Eko Stela schedule links found for the current or next year on {base}"
        )
    links.sort(key=lambda item: (item[0], item[1]))

    if name == "Cieszyn":
        _resolve_choice(_CIESZYN_REJON_KEYS, area, argument="area")
        _resolve_cieszyn_weekday(weekday)
        urls: dict[str, None] = {}
        for _year, label, url in links:
            text = f"{label} {url}".casefold()
            if "segregowane" in text or "zmieszane" in text:
                urls[url] = None
        if not urls:
            raise ValueError("Cieszyn schedules are missing from the Eko Stela page")
        return list(urls)

    selected = _resolve_area(name, area)
    chosen: dict[str, None] = {}
    for _year, label, url in links:
        link_area = _link_area(name, label)
        if link_area is None:
            continue
        if name == "Istebna":
            if link_area == selected[0]:
                chosen[url] = None
        elif link_area == selected:
            chosen[url] = None
    if not chosen:
        seen = sorted(
            {
                area_name
                for _year, label, _url in links
                if (area_name := _link_area(name, label)) is not None
            }
        )
        raise SourceArgumentNotFoundWithSuggestions("area", area, seen)
    return list(chosen)


def _route_response(response: Any) -> str:
    url = str(getattr(response, "url", "") or "")
    stem = url.rsplit("/", 1)[-1].split("__", 1)[0].casefold()
    if stem.startswith("cieszyn-"):
        if "segregowane" in stem:
            return "cieszyn_seg"
        if "zmieszane" in stem:
            return "cieszyn_mix"
        raise ValueError(f"Unrecognised Cieszyn schedule document: {stem}")
    for route, tokens in _ROUTE_TOKENS.items():
        if any(token in stem for token in tokens):
            return route
    raise ValueError(f"Unrecognised Eko Stela schedule document: {stem}")


def _classify_istebna(records: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    """Split the year-round round from April-October extra collections.

    Each street colour appears on one year-round date every month and, from
    April to October, a second date.  The winter months reveal the year-round
    weekday/occurrence pattern (e.g. fourth Thursday), which lets us tell the
    two summer dates apart without hard-coding the provider's rule.
    """
    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        date = record.get("date")
        if isinstance(date, datetime.date):
            by_year[date.year].append(record)
    for year in sorted(by_year):
        year_records = by_year[year]
        per_month = Counter(record["date"].month for record in year_records)
        single = [
            record["date"]
            for record in year_records
            if per_month[record["date"].month] == 1
        ]
        if not single:
            for record in year_records:
                yield {**record, "type": "istebna_main"}
            continue
        ordinal = Counter((day.day - 1) // 7 + 1 for day in single).most_common(1)[0][0]
        weekday = Counter(day.weekday() for day in single).most_common(1)[0][0]
        by_month: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for record in year_records:
            by_month[record["date"].month].append(record)
        for month in sorted(by_month):
            month_records = by_month[month]
            if len(month_records) == 1:
                yield {**month_records[0], "type": "istebna_main"}
                continue
            ordered = sorted(
                month_records,
                key=lambda record: (
                    abs(((record["date"].day - 1) // 7 + 1) - ordinal),
                    0 if record["date"].weekday() == weekday else 1,
                    record["date"].day,
                ),
            )
            yield {**ordered[0], "type": "istebna_main"}
            for record in ordered[1:]:
                yield {**record, "type": "istebna_seasonal"}


def _preprocess(records: Any, source: BaseSource | None = None) -> Iterable[Any]:
    if source is None:
        yield from records
        return
    municipality = _resolve_municipality(source.params.get("municipality"))
    if municipality == "Cieszyn":
        active = {
            _resolve_cieszyn_rejon(source.params.get("area")),
            _resolve_cieszyn_weekday(source.params.get("weekday")),
            "seg_special",
        }
        for record in records:
            if record.get("type") in active:
                yield record
        return
    if municipality == "Istebna":
        _village, key = _resolve_istebna_area(source.params.get("area"))
        selected = [record for record in records if record.get("type") == key]
        yield from _classify_istebna(selected)
        return
    yield from records


@final
class Source(BaseSource):
    TITLE = "Eko Stela"
    DESCRIPTION = (
        "Source for Eko Stela waste collection schedules in Cieszyn, Hażlach, "
        "Wisła, Istebna and Skoczów, Poland."
    )
    URL = _INDEX_URL
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@m-przybylski"]
    RAISE_ON_EMPTY = True
    IGNORE_DUPLICATES_DEFAULT = True

    REGIONS = tuple(region(name, municipality=name) for name in sorted(_MUNICIPALITIES))

    TEST_CASES: ClassVar[dict] = {
        "Cieszyn rejon I, Monday": {
            "municipality": "Cieszyn",
            "area": "Rejon I",
            "weekday": "Poniedziałek",
        },
        "Hażlach cz. 1": {"municipality": "Hażlach", "area": "Hażlach cz. 1"},
        "Wisła Centrum": {"municipality": "Wisła", "area": "Centrum"},
        "Jaworzynka Zapasieki": {
            "municipality": "Istebna",
            "area": (
                "Jaworzynka: Zapasieki Górne i Dolne, Szkawlonka, Wielki Potok, "
                "Wyrchczadeczka"
            ),
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", "Municipality"),
            ("area", "Area / street group"),
            ("weekday", "Mixed-waste weekday group"),
        ),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.BULKY_WASTE,
        wt.HAZARDOUS,
        wt.ELECTRONICS,
        wt.TEXTILES,
        wt.OTHER,
    ]

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Open https://ekostela.pl/harmonogram-wywozu-odpadow and choose your "
            "municipality and area. For Cieszyn choose your Rejon from the street "
            "list in the 'odpady segregowane' PDF and your weekday group from the "
            "'odpady zmieszane' PDF. For Hażlach, Wisła and Skoczów choose the "
            "area whose PDF street list contains your street; for Wisła's "
            "'Centrum i Obłaziec' choose (Boczna) or (1 Maja) by the first street "
            "in the PDF link. For Istebna choose the village and street group "
            "whose list contains your street. The source reads the current and "
            "next year's schedules from the Eko Stela page. Wisła's additional "
            "summer collections for hotel/mixed-use properties are included with "
            "the mixed and segregated rounds. Cieszyn's special collection is "
            "reported as bulky, hazardous, electronics and textiles."
        ),
        "pl": (
            "Otwórz https://ekostela.pl/harmonogram-wywozu-odpadow i wybierz "
            "gminę oraz obszar. Dla Cieszyna wybierz Rejon z listy ulic w PDF "
            "'odpady segregowane' oraz grupę dni tygodnia z PDF 'odpady "
            "zmieszane'. Dla Hażlacha, Wisły i Skoczowa wybierz obszar, którego "
            "lista ulic zawiera Twoją ulicę; dla Wisły 'Centrum i Obłaziec' "
            "wybierz (Boczna) lub (1 Maja) według listy ulic w treści linku. "
            "Dla Istebnej wybierz miejscowość i grupę ulic zawierającą "
            "Twój adres. Źródło odczytuje harmonogramy z bieżącego i przyszłego "  # codespell:ignore adres
            "roku ze strony Eko Stela. Dodatkowe letnie odbiory dla "
            "nieruchomości mieszanych w Wiśle są dołączone do odpadów "
            "zmieszanych i segregowanych. Specjalny odbiór w Cieszynie jest "
            "zgłaszany jako odpady wielkogabarytowe, niebezpieczne, "
            "elektroniczne i tekstylia."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_page_url, pick=_schedule_urls),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(
            lambda target, urls, **_: target,
            timeout=120,
        ),
    )
    parse = parsers.RoutedResponses(
        route=_route_response,
        parsers=_PARSERS,
    )
    preprocess = staticmethod(_preprocess)
    transform = JsonTransformer(
        date_key="date",
        type_key="type",
        type_value_map=_TYPE_VALUE_MAP,
    )

    @classmethod
    def get_choices(
        cls, field: str, selections: dict[str, str]
    ) -> list[str] | list[tuple[str, str]]:
        if field == "municipality":
            return list(_MUNICIPALITIES)
        if field == "area":
            if not selections.get("municipality"):
                return []
            try:
                name = _resolve_municipality(selections["municipality"])
            except (
                SourceArgumentNotFoundWithSuggestions,
                SourceArgumentRequiredWithSuggestions,
            ):
                return []
            return list(_AREA_CHOICES[name])
        if field == "weekday":
            if not selections.get("municipality"):
                return []
            try:
                name = _resolve_municipality(selections["municipality"])
            except (
                SourceArgumentNotFoundWithSuggestions,
                SourceArgumentRequiredWithSuggestions,
            ):
                return []
            return list(_CIESZYN_WEEKDAYS) if name == "Cieszyn" else []
        return []
