"""Stadtwerke Bergheim, Bergheim an der Erft (NRW), Germany.

The Stadtwerke link one iCalendar file per district and year on a stable
overview page. The files move and are renamed every year
("2025/10/Thorr2026.ics", "2026/11/Thorr_Abfallkalender_2027.ics"), so each link
is identified by the text printed in front of it ("Abfallkalender Thorr 2027").
Every calendar of the district from this year on is read, so next year's dates
appear as soon as its file is linked.

One file holds both the fortnightly bin and the weekly round for 770/1,100 litre
containers; a household has one of them, which ``residual_waste`` selects. It
also lists public holidays, which are not collections.

Credits: inspired by "Mülltermine Bergheim" by up-quirk (MIT licence),
https://github.com/up-quirk/muelltermine-bergheim, a Home Assistant app for the
same calendars. From it come the ideas to find the files by the text printed
around their links instead of by file name, to accept any wording that names the
district and the year, and to keep this year's dates when next year's file
cannot be read. The implementation here is independent; no code was copied.
"""

import datetime
import re
from typing import ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, response_shape, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.field_terms import DISTRICT
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = "https://swbm.de/geschaeftsfelder/abfallentsorgung/abfallkalender/"

_DISTRICTS = (
    "Ahe",
    "Bergheim und Kenten",
    "Büsdorf",
    "Fliesteden",
    "Glesch",
    "Glessen",
    "Niederaußem",
    "Oberaußem",
    "Paffendorf",
    "Quadrath-Ichendorf",
    "Rheidt-Hüchelhoven",
    "Thorr",
    "Zieverich",
)

_YEAR = re.compile(r"\b20\d\d\b")

_BIN = "Hausmüll"
_CONTAINER = "Hausmüll 770/1.100 l"

# Combined rounds are abbreviated to fit ("Hausm./Schadst./gelbe To."), and the
# 2026 files call the container round just "C". The PDF calendars of 2027 also
# write "Restmüll" and "Bio".
_LABELS = (
    (re.compile(r"C$|Hausmüll\s+770", re.IGNORECASE), _CONTAINER),
    (re.compile(r"Hausm|Restm", re.IGNORECASE), _BIN),
    (re.compile(r"Bio", re.IGNORECASE), "Biotonne"),
    (re.compile(r"blaue\b", re.IGNORECASE), "blaue Tonne"),
    (re.compile(r"gelbe\b", re.IGNORECASE), "gelbe Tonne"),
    (re.compile(r"Grünab", re.IGNORECASE), "Grünabfuhr"),
    (re.compile(r"Schadst", re.IGNORECASE), "Schadstoffmobil"),
)

_NOT_COLLECTIONS = (
    "Neujahr",
    "Rosenmontag",
    "Karfreitag",
    "Ostersonntag",
    "Ostermontag",
    "Tag der Arbeit",
    "Maifeiertag",
    "Christi Himmelfahrt",
    "Christi Himmerlfahrt",
    "Pfingstsonntag",
    "Pfingstmontag",
    "Fronleichnam",
    "Tag der Deutschen Einheit",
    "Tag d. Dt. Einheit",
    "Allerheiligen",
    "Heiligabend",
    "1. Weihnachtstag",
    "2. Weihnachtstag",
    "Silvester",
    "Aktionstag",
    "Aktionstag saubere Stadt",
)


def _link_label(tag) -> str:
    """The text between the previous line break and the link."""
    text = ""
    for sibling in tag.previous_siblings:
        if getattr(sibling, "name", None) == "br":
            break
        text = sibling.get_text() + text
    return text


def _calendar_links(response, *_keys, district=None, **_params) -> list[str]:
    """The district's calendars from this year on, oldest first."""
    name = lookups.resolve(
        {name: name for name in _DISTRICTS},
        district,
        argument="district",
        normalize=lookups.normalize_loose,
    )
    wanted = re.compile(rf"\b{re.escape(lookups.normalize_loose(name))}\b")
    years: dict[int, str] = {}
    for tag in parsers.HtmlParser("a[href]")(response):
        href = str(tag["href"])
        label = _link_label(tag)
        year = _YEAR.search(label)
        if (
            href.lower().endswith(".ics")
            and year
            and wanted.search(lookups.normalize_loose(label))
        ):
            years.setdefault(int(year[0]), urljoin(str(response.url), href))
    response_shape.expect(
        bool(years),
        source_name="swbm_de",
        detail=f"no iCalendar link labelled {name!r} and a year on the overview page",
        raw=response.text[:2000],
    )
    this_year = datetime.date.today().year
    return [years[y] for y in sorted(years) if y >= this_year] or [years[max(years)]]


def _clean(label: str) -> str:
    label = label.strip(" ▲")
    return next((name for pattern, name in _LABELS if pattern.match(label)), label)


def _chosen_residual_waste(records, source: BaseSource):
    """Drop the residual waste round the household does not have."""
    container = source.params["residual_waste"] == "container"
    unwanted = _BIN if container else _CONTAINER
    for date, label in records:
        if _clean(label) != unwanted:
            yield date, label


@final
class Source(BaseSource):
    TITLE = "Stadtwerke Bergheim (Erft)"
    DESCRIPTION = "Source for Stadtwerke Bergheim, Bergheim an der Erft (NRW), Germany."
    URL = "https://swbm.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Bergheim und Kenten": {"district": "Bergheim und Kenten"},
        "Quadrath-Ichendorf, container": {
            "district": "Quadrath-Ichendorf",
            "residual_waste": "container",
        },
        "Rheidt-Hüchelhoven": {"district": "Rheidt-Hüchelhoven"},
    }

    PARAMS = (
        dropdown("district", list(_DISTRICTS), DISTRICT),
        dropdown(
            "residual_waste",
            [("Restmülltonne", "bin"), ("Container 770/1.100 l", "container")],
            label="Residual waste (Restmüll)",
            default="bin",
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Select your district, and whether your household has a residual waste "
            "bin or shares a large container (770 or 1,100 litres, emptied weekly). "
            "Next year's calendar is found automatically once it is published."
        ),
        "de": (
            "Wählen Sie Ihren Stadtteil und ob Sie eine Restmülltonne oder einen "
            "großen Container (770 oder 1.100 Liter, wöchentliche Leerung) haben. "
            "Der Kalender für das nächste Jahr wird nach der Veröffentlichung "
            "automatisch gefunden."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _INDEX_URL, pick=_calendar_links, raise_for_status=True
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(
            lambda url, urls, **_: url,
            optional=lambda url, urls, **_: url != urls[0],
        ),
    )
    # Next year's calendar is optional in both steps, this year's is not. The
    # split spares the slash of "770/1.100 l".
    parse = parsers.EachResponse(
        parsers.IcsParser(split_at=r"\s*/\s*(?=[^\s\d])"), skip_failures_from=1
    )
    preprocess = staticmethod(_chosen_residual_waste)
    transform = ICSTransformer(
        clean=_clean,
        type_value_map={
            _BIN: wt.GENERAL_WASTE,
            _CONTAINER: wt.GENERAL_WASTE,
            "Biotonne": wt.ORGANIC,
            "blaue Tonne": wt.PAPER,
            "gelbe Tonne": wt.RECYCLABLES,
            "Grünabfuhr": wt.GARDEN_WASTE,
            "Schadstoffmobil": wt.HAZARDOUS,
            **dict.fromkeys(_NOT_COLLECTIONS),
        },
    )
