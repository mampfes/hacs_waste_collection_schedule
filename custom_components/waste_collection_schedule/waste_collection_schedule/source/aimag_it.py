"""Waste collection schedules of AIMAG S.p.A. (province of Modena, Italy).

AIMAG publishes one calendar PDF per municipality, zone and kind of customer,
linked from a page per municipality. The file names follow no reliable scheme,
so a zone is found by the text of its link.

The first page of each PDF prints a grid per dated material: a weekday, a
header of twelve month abbreviations and, below each month, the collection days
as numbers on coloured circles. In a grid of another colour, a yellow circle is
a public holiday, struck through with a red cross (no collection) or ticked in
green (collection takes place). Some zones also print a yellow grid for light
packaging. The other rounds are only illustrated, without dates, so they are
not part of the schedule.
"""

import re
from collections import Counter
from collections.abc import Iterable
from datetime import date
from typing import ClassVar, final

from bs4 import BeautifulSoup
from waste_collection_schedule import parsers, preprocessors, response_shape, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import boolean, dependent_select
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.regions import region
from waste_collection_schedule.transformers import ICSTransformer

_PAGES_URL = "https://www.aimag.it/rifiuti/calendari-pap/"

_MUNICIPALITY_PAGES = {
    "Campogalliano": "raccolta-porta-a-porta-e-tariffa-puntuale-nel-comune-di-campogalliano",
    "Camposanto": "raccolta-porta-a-porta-e-tariffa-puntuale-nel-comune-di-camposanto",
    "Carpi": "raccolta-porta-a-porta-nel-territorio-di-carpi",
    "Cavezzo": "raccolta-porta-a-porta-nel-comune-di-cavezzo-con-sperimentazione-della-tariffa-puntuale",
    "Concordia sulla Secchia": "raccolta-porta-a-porta-nel-comune-di-concordia-sulla-secchia-con-sperimentazione-della-tariffa-puntuale",
    "Medolla": "raccolta-porta-a-porta-a-medolla",
    "Mirandola": "raccolta-porta-a-porta-a-mirandola",
    "Novi di Modena": "raccolta-porta-a-porta-nel-comune-di-novi",
    "San Felice sul Panaro": "raccolta-porta-a-porta-e-tariffa-puntuale-nel-comune-di-san-felice-sul-panaro",
    "San Possidonio": "raccolta-porta-a-porta-nel-comune-di-san-possidonio-con-sperimentazione-della-tariffa-puntuale",
    "San Prospero": "comune-san-prospero-raccolta-porta-porta-applicazione-della-tariffa-puntuale",
    "Soliera": "raccolta-porta-a-porta-nel-comune-di-soliera",
}

# "Calendario <zone> per famiglie (PDF)", households, or "per imprese", businesses.
_LINK_RE = re.compile(
    r"Calendari[o]?\s+(?P<zone>.+?)\s+per\s+(?P<kind>famiglie|imprese)", re.IGNORECASE
)

_MONTHS = {
    name: number
    for number, name in enumerate(
        "GEN FEB MAR APR MAG GIU LUG AGO SET OTT NOV DIC".split(), start=1
    )
}
_MONTH_NAMES = {
    name: number
    for number, name in enumerate(
        (
            "GENNAIO FEBBRAIO MARZO APRILE MAGGIO GIUGNO LUGLIO AGOSTO "
            "SETTEMBRE OTTOBRE NOVEMBRE DICEMBRE"
        ).split(),
        start=1,
    )
}
_WEEKDAYS = {
    name: number
    for number, name in enumerate(
        "LUNEDÌ MARTEDÌ MERCOLEDÌ GIOVEDÌ VENERDÌ SABATO DOMENICA".split()
    )
}
_PERIOD_RE = re.compile(r"DA\s+([A-Z]+)\s+(20\d\d)\s+A\s+[A-Z]+\s+20\d\d")

_RESIDUAL = "Rifiuti non recuperabili"
_PAPER = "Carta e cartone"
_GLASS = "Vetro"
_PACKAGING = "Imballaggi leggeri"
_SANITARY = "Rifiuti sanitari"
_HOLIDAY = "holiday"


# Some PDFs embed the day-number font without a Unicode map; its digits then
# read as the glyph ids 1004 (zero) to 1013 (nine).
_GLYPH_DIGIT_RE = re.compile(r"\(cid:(10(?:0[4-9]|1[0-3]))\)")


# A day number, which an extra-collection badge runs together with its month.
_DAY_RE = re.compile(rf"(\d{{1,2}})(?:{'|'.join(_MONTH_NAMES)})?")


def _decode_digits(text: str) -> str:
    return _GLYPH_DIGIT_RE.sub(lambda match: str(int(match[1]) - 1004), text)


def _page_url(municipality: str, **_) -> str:
    slug = _MUNICIPALITY_PAGES.get(municipality)
    if slug is None:
        raise SourceArgumentNotFoundWithSuggestions(
            "municipality", municipality, list(_MUNICIPALITY_PAGES)
        )
    return f"{_PAGES_URL}{slug}/"


def _zone_links(html: str, business: bool) -> dict[str, str]:
    """Zone name -> calendar PDF URL, for households or for businesses."""
    wanted = "imprese" if business else "famiglie"
    links = {}
    for anchor in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        match = _LINK_RE.search(" ".join(anchor.get_text().split()))
        if match and match["kind"].lower() == wanted:
            links[match["zone"]] = str(anchor["href"])
    return links


def _zone_names(response, **_) -> list[str]:
    """Every zone of the page: households' names, then business-only ones."""
    names: dict[str, str] = {}
    for business in (False, True):
        for zone in _zone_links(response.text, business):
            names.setdefault(_zone_key(zone), zone)
    return list(names.values())


def _zone_key(name: str) -> str:
    """Compare zone names ignoring case, spacing and punctuation."""
    return "".join(c for c in name.casefold() if c.isalnum())


def _calendar_url(response, *_, district: str, business: bool = False, **__) -> str:
    links = _zone_links(response.text, business)
    response_shape.expect(
        bool(links),
        source_name="AIMAG",
        detail="no calendar links found on the municipality page",
        raw=response.text[:500],
    )
    for zone, url in links.items():
        if _zone_key(zone) == _zone_key(district):
            return url
    raise SourceArgumentNotFoundWithSuggestions("district", district, list(links))


def _rgb(colour: tuple[float, ...]) -> tuple[float, float, float]:
    if len(colour) == 4:
        c, m, y, k = colour
        return (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
    if len(colour) == 3:
        return colour[0], colour[1], colour[2]
    return colour[0], colour[0], colour[0]


def _circle_label(colour: tuple[float, ...]) -> str | None:
    red, green, blue = _rgb(colour)
    if max(red, green, blue) < 0.35:
        return _RESIDUAL
    if red > 0.8 and green > 0.6 and blue < 0.4:
        return _HOLIDAY
    if red > 0.8 and 0.4 < green <= 0.7 and blue > 0.4:
        return _SANITARY
    if blue > 0.6 and red < 0.4:
        return _PAPER
    if green > 0.5 and red < 0.5 and blue < 0.4:
        return _GLASS
    return None


def _is_marker(colour: tuple[float, ...], channel: int) -> bool:
    """A saturated red (channel 0) cross or green (channel 1) tick."""
    rgb = _rgb(colour)
    return rgb[channel] > 0.5 and rgb[channel] - max(rgb[1 - channel], rgb[2]) > 0.3


def _overlaps(first: parsers.PdfVector, second: parsers.PdfVector) -> bool:
    return min(first.x1, second.x1) > max(first.x0, second.x0) and min(
        first.y1, second.y1
    ) > max(first.y0, second.y0)


def _calendar_rows(
    records: list[parsers.PdfWordLayout], source: BaseSource | None = None
) -> Iterable[tuple[date, str]]:
    """Read every circled day of every material grid on the first page."""
    layout = records[0]
    words = [
        word._replace(text=_decode_digits(word.text))
        for word in layout.words
        if word.page == 0
    ]
    vectors = [v for v in layout.vectors if v.page == 0]
    discs = [
        v
        for v in vectors
        if v.fill_color and 25 < v.x1 - v.x0 < 45 and 25 < v.y1 - v.y0 < 45
    ]
    source_name = response_shape.source_name(source)
    text = " ".join(line.text for line in layout.lines if line.page == 0)

    def expect(condition: bool, detail: str) -> None:
        response_shape.expect(
            condition, source_name=source_name, detail=detail, raw=text[:500]
        )

    period = _PERIOD_RE.search(" ".join(text.upper().split()))
    expect(
        period is not None and period[1] in _MONTH_NAMES,
        "calendar period not found in the PDF",
    )
    assert period is not None
    first_month, first_year = _MONTH_NAMES[period[1]], int(period[2])

    # One header of twelve month abbreviations per material, top to bottom.
    # Some PDFs keep stale text of an earlier layout underneath: a second
    # header a few points off, or a stray month left of the grid.
    rows: list[list[parsers.PdfTextFragment]] = []
    for word in sorted(
        (word for word in words if word.text in _MONTHS), key=lambda w: -w.y
    ):
        if rows and rows[-1][0].y - word.y < 30:
            rows[-1].append(word)
        else:
            rows.append([word])
    headers = [
        (row[0].y, {w.text: w for w in sorted(row, key=lambda w: w.x)}) for row in rows
    ]
    headers = [(top, columns) for top, columns in headers if len(columns) == 12]
    expect(bool(headers), "no month grid found in the calendar PDF")

    # Grids whose days fall on the weekday printed beside them, or do not.
    as_printed: list[bool] = []
    for index, (top, columns) in enumerate(headers):
        bottom = headers[index + 1][0] if index + 1 < len(headers) else top - 130
        labels_beside = [
            word for word in words if word.text in _WEEKDAYS and -30 < word.y - top < 35
        ]
        days: list[tuple[date, str, parsers.PdfVector]] = []
        for word in words:
            match = _DAY_RE.fullmatch(word.text)
            if not (match and bottom < word.y < top - 5 and 1 <= int(match[1]) <= 31):
                continue
            abbreviation, column = min(
                columns.items(), key=lambda c: abs(c[1].x - word.x)
            )
            # The day is printed in the middle of its disc. This skips the small
            # badge that names a holiday in the corner of a moved collection.
            circles = [
                v
                for v in discs
                if abs(word.x - (v.x0 + v.x1) / 2) < 6
                and abs(word.y - (v.y0 + v.y1) / 2) < 6
            ]
            if abs(column.x - word.x) > 18 or not circles:
                continue
            # A moved collection is drawn as a ring: the outer disc has the colour.
            circle = max(circles, key=lambda v: v.x1 - v.x0)
            label = _circle_label(circle.fill_color or ())
            expect(label is not None, "collection day in an unknown colour")
            assert label is not None
            month = _MONTHS[abbreviation]
            year = first_year if month >= first_month else first_year + 1
            days.append((date(year, month, int(match[1])), label, circle))

        # A grid that is yellow throughout is the light packaging one. A moved
        # date may be ringed in another colour, so the clear majority decides.
        labels = Counter(label for _, label, _ in days if label != _HOLIDAY)
        material, count = next(iter(labels.most_common(1)), (_PACKAGING, 0))
        expect(
            bool(days) and count >= 0.8 * sum(labels.values()),
            "month grid mixes materials",
        )
        # Guards the month columns: only holidays move a collection.
        weekday, count = Counter(day.weekday() for day, _, _ in days).most_common(1)[0]
        expect(
            count >= 0.8 * len(days),
            "collection days do not share one weekday",
        )
        if labels_beside:
            printed = min(labels_beside, key=lambda w: abs(w.y - top)).text
            as_printed.append(_WEEKDAYS[printed] == weekday)

        for day, label, circle in days:
            if label == _HOLIDAY:
                marks = [
                    colour
                    for v in vectors
                    if v.x1 - v.x0 < 25
                    and v.y1 - v.y0 < 25
                    and _overlaps(v, circle)
                    and (colour := v.fill_color or v.stroke_color)
                ]
                cancelled = any(_is_marker(colour, 0) for colour in marks)
                confirmed = any(_is_marker(colour, 1) for colour in marks)
                if cancelled:
                    continue
                expect(
                    confirmed or material == _PACKAGING,
                    "holiday without a cross or tick",
                )
            yield day, material

    # Guards the year. A single grid may carry a misprinted weekday, not most.
    expect(
        bool(as_printed) and sum(as_printed) * 2 >= len(as_printed),
        "collection days do not fall on the printed weekdays",
    )


@final
class Source(BaseSource):
    TITLE = "AIMAG"
    DESCRIPTION = (
        "Source for AIMAG S.p.A. waste collection in the province of Modena, Italy."
    )
    URL = "https://www.aimag.it"
    COUNTRY = "it"
    RAISE_ON_EMPTY = True

    REGIONS = tuple(
        region(name, municipality=name) for name in sorted(_MUNICIPALITY_PAGES)
    )

    TEST_CASES: ClassVar[dict] = {
        "Concordia, Area Urbana Centro": {
            "municipality": "Concordia sulla Secchia",
            "district": "Area Urbana Centro",
        },
        "Soliera, Forese Nord": {"municipality": "Soliera", "district": "Forese Nord"},
        "Mirandola, Gavello Forese (business)": {
            "municipality": "Mirandola",
            "district": "Gavello Forese",
            "business": True,
        },
    }

    PARAMS = (
        dependent_select("municipality", "district", child_label="Zone"),
        boolean("business", label="Business customer", default=False),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.GLASS,
        wt.PLASTIC,
        wt.METAL,
        wt.OTHER,
    ]

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Choose your municipality and the zone as named on the AIMAG "
            "calendar page (https://www.aimag.it/rifiuti/calendari-pap/). Only "
            "the rounds the calendar prints dates for are provided: usually "
            "non-recyclable waste, paper and glass, in some zones also light "
            "packaging and sanitary waste. Weekly rounds such as organic and "
            "garden waste have no dates in the calendar; add them with the "
            "'static' source if you need them."
        ),
        "it": (
            "Scegli il comune e la zona come indicati nella pagina dei calendari "
            "AIMAG (https://www.aimag.it/rifiuti/calendari-pap/). Ci sono "
            "solo le raccolte con date nel calendario: di norma rifiuti non "
            "recuperabili, carta e vetro, in alcune zone anche imballaggi "
            "leggeri e rifiuti sanitari. Le raccolte settimanali come organico "
            "e sfalci non hanno date; se servono, aggiungile con la sorgente "
            "'static'."
        ),
        "de": (
            "Wähle die Gemeinde und die Zone so, wie sie auf der Kalenderseite "
            "von AIMAG heißen (https://www.aimag.it/rifiuti/calendari-pap/). Nur "
            "die Abfuhren, für die der Kalender Termine nennt, sind enthalten: "
            "meist Restmüll, Altpapier und Altglas, in manchen Zonen auch "
            "Leichtverpackungen und Hygieneabfälle. Wöchentliche Abfuhren wie "
            "Bio- und Gartenabfall haben keine Termine; ergänze sie bei Bedarf "
            "mit der Quelle 'static'."
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(_page_url, raise_for_status=True, pick=_calendar_url),
        ),
        url=lambda calendar_url, **_: calendar_url,
        raise_for_status=True,
        timeout=60,
    )
    parse = parsers.PdfWordLayoutParser(
        min_words=50,
        min_vectors=20,
        include_strokes=True,
        reading_order=False,
        visible_only=True,
        include_form_text=True,
    )
    preprocess = preprocessors.Compose(
        _calendar_rows,
        preprocessors.Deduplicate(),
        preprocessors.SortRows(),
    )
    transform = ICSTransformer(
        type_value_map={
            _RESIDUAL: wt.GENERAL_WASTE,
            _PAPER: wt.PAPER,
            _GLASS: wt.GLASS,
            _PACKAGING: [wt.PLASTIC, wt.METAL],
            _SANITARY: wt.OTHER,
        },
        carry_raw_label=True,
    )

    @classmethod
    def get_parent_choices(cls) -> list[str]:
        return list(_MUNICIPALITY_PAGES)

    @classmethod
    def get_choices(cls, parent_value: str) -> list[str]:
        zones = retrievers.Suggestions(
            _page_url, pick=_zone_names, raise_for_status=True
        )
        return zones(retrievers.detached_source({"municipality": parent_value}))
