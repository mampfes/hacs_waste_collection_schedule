"""Communauté de Communes du Kochersberg et de l'Ackerland (CoCoKo), France.

The CoCoKo links one collection calendar PDF per commune from its "Jours de
collecte" page, each link named after the commune ("Truchtersheim",
"Fessenheim-le-bas"). The files are re-issued with new names every year, and
since 2026 every half-year ("2026_2/calendrier_collecte_second_semestre_
truchtersheim.pdf"), sometimes one file for several communes ("gougenheim_rohr").
During a changeover the page lists the old and the new calendar side by side
(2025 and the first half of 2026 in January 2026), so every calendar linked for
the commune is read: the old one still holds this month's dates.

Each calendar prints month grids (a week-number column "N°", then "Lu" to "Di")
whose day cells are painted with the legend colours: grey for the black bin
(non-recyclable waste), yellow for the yellow bin (packaging and paper), red
for a public holiday. The legend itself moved between layouts (a square beside
"Poubelle noire" in 2026, the collection weekday painted after it in 2025), so
the cells are read by colour family rather than matched to it. Every painted
day is dated by its ISO week number and weekday column, which must agree with
the printed day number: a grid also shows the neighbouring month's days
(31 August in the September grid), and a changed layout fails loudly instead
of shifting dates.
"""

import calendar
import colorsys
import datetime
from collections.abc import Iterable
from typing import ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, recurrence, response_shape
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.regions import region
from waste_collection_schedule.retrievers import FanOutRetriever, Lookup, Request
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = "https://www.kochersberg.fr/Vivre/Dechets-menagers/Jours-collecte.html"

_GENERAL = "Poubelle noire"
_RECYCLING = "Poubelle jaune"

_WEEKDAYS = ("Lu", "Ma", "Me", "Je", "Ve", "Sa", "Di")
_MONTHS = recurrence.month_names("fr")

# The communes and delegated communes as the collection page names them.
_COMMUNES = (
    "Avenheim",
    "Behlenheim",
    "Berstett",
    "Dingsheim",
    "Dossenheim-Kochersberg",
    "Durningen",
    "Fessenheim-le-Bas",
    "Furdenheim",
    "Gimbrett",
    "Gougenheim",
    "Griesheim-sur-Souffel",
    "Handschuheim",
    "Hurtigheim",
    "Ittenheim",
    "Kienheim",
    "Kleinfrankenheim",
    "Kuttolsheim",
    "Neugartheim-Ittlenheim",
    "Pfettisheim",
    "Pfulgriesheim",
    "Quatzenheim",
    "Reitwiller",
    "Rohr",
    "Rumersheim",
    "Schnersheim",
    "Stutzheim-Offenheim",
    "Truchtersheim",
    "Willgottheim",
    "Wintzenheim-Kochersberg",
    "Wiwersheim",
    "Woellenheim",
)


def _calendar_links(response, *_keys, municipality=None, **_params) -> list[str]:
    """Every calendar PDF the collection page links under the commune's name."""
    links: dict[str, list[str]] = {}
    for tag in parsers.HtmlParser("a[href]")(response):
        href = str(tag["href"])
        name = tag.get_text(" ", strip=True)
        if name and "calendriers_collecte" in href and href.lower().endswith(".pdf"):
            url = urljoin(str(response.url), href)
            if url not in links.setdefault(name, []):
                links[name].append(url)
    response_shape.expect(
        bool(links),
        source_name="kochersberg_fr",
        detail="no collection calendar linked on the page",
        raw=response.text[:2000],
    )
    return lookups.resolve(
        links,
        municipality,
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _rgb(colour: tuple[float, ...] | None) -> tuple[float, float, float] | None:
    if colour is None:
        return None
    if len(colour) == 4:
        c, m, y, k = colour
        return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    if len(colour) == 3:
        return (colour[0], colour[1], colour[2])
    return None


def _bin(colour: tuple[float, ...] | None) -> str | None:
    """The bin a day cell's fill stands for: mid grey or saturated yellow.

    The pale grid backgrounds (near white), the week-number column (green) and
    public holidays (red) are none of them.
    """
    rgb = _rgb(colour)
    if rgb is None:
        return None
    hue, saturation, value = colorsys.rgb_to_hsv(*rgb)
    if saturation < 0.12 and 0.25 < value < 0.85:
        return _GENERAL
    if 35 / 360 < hue < 65 / 360 and saturation > 0.5 and value > 0.7:
        return _RECYCLING
    return None


def _cell_fill(layout: parsers.PdfWordLayout, word: parsers.PdfTextFragment):
    """The fill of the smallest painted cell under a word, or None.

    Some exports also draw every glyph as a filled outline; shapes smaller than
    a day cell are those outlines, not the cell.
    """
    under = [
        v
        for v in layout.vectors
        if v.page == word.page
        and v.fill_color is not None
        and v.x1 - v.x0 > 10
        and v.y1 - v.y0 > 8
        and v.x0 < word.x < v.x1
        and v.y0 < word.y < v.y1
    ]
    if not under:
        return None
    return min(under, key=lambda v: (v.x1 - v.x0) * (v.y1 - v.y0)).fill_color


def _calendar_rows(
    layout: parsers.PdfWordLayout, name: str
) -> Iterable[tuple[datetime.date, str]]:
    def expect(condition, detail):
        response_shape.expect(
            condition, source_name=name, detail=detail, raw=str(layout.lines[:20])
        )

    words = layout.words

    headings = []
    for word in words:
        if word.text.lower() not in _MONTHS:
            continue
        year = next(
            (
                w
                for w in words
                if w.page == word.page
                and abs(w.y - word.y) < 2
                and 0 < w.x - word.x < 60
                and w.text.isdigit()
                and len(w.text) == 4
            ),
            None,
        )
        if year is not None:
            headings.append(
                (word, _MONTHS.index(word.text.lower()) + 1, int(year.text))
            )
    expect(bool(headings), "no month heading found")

    months: set[tuple[int, int]] = set()
    printed: set[datetime.date] = set()
    for number in (w for w in words if w.text == "N°"):
        columns = sorted(
            (
                w
                for w in words
                if w.page == number.page
                and abs(w.y - number.y) < 2
                and w.x > number.x
                and w.text in _WEEKDAYS
            ),
            key=lambda w: w.x,
        )[:7]
        expect(
            tuple(w.text for w in columns) == _WEEKDAYS,
            "weekday header changed",
        )
        step = (columns[-1].x - columns[0].x) / 6
        left, right = number.x - step / 2, columns[-1].x + step / 2
        above = [
            h
            for h in headings
            if h[0].page == number.page and h[0].y > number.y and left < h[0].x < right
        ]
        expect(bool(above), "month grid without a heading")
        heading, month, year = min(above, key=lambda h: h[0].y - number.y)
        months.add((year, month))

        # Rows are anchored on consecutive week numbers in the "N°" column.
        candidates = sorted(
            (
                w
                for w in words
                if w.page == number.page
                and w.y < number.y
                and abs(w.x - number.x) < step / 2
                and w.text.isdigit()
            ),
            key=lambda w: -w.y,
        )
        rows = []
        for word in candidates:
            week = int(word.text)
            if rows:
                previous_word, previous = rows[-1]
                gap = previous_word.y - word.y
                if gap > 2 * (number.y - rows[0][0].y) or week not in (
                    previous + 1,
                    1 if previous >= 52 else -1,
                ):
                    break
            rows.append((word, week))
        expect(4 <= len(rows) <= 6, f"week rows not found in {heading.text} {year}")

        for row, week in rows:
            for word in words:
                if not (
                    word.page == row.page
                    and abs(word.y - row.y) < 2
                    and columns[0].x - step / 2 < word.x < right
                    and word.text.isdigit()
                ):
                    continue
                column = min(range(7), key=lambda i: abs(columns[i].x - word.x))
                day = int(word.text)
                when = None
                for iso_year in (year - 1, year, year + 1):
                    try:
                        candidate = datetime.date.fromisocalendar(
                            iso_year, week, column + 1
                        )
                    except ValueError:
                        continue
                    if (
                        candidate.day == day
                        and abs(
                            candidate.year * 12 + candidate.month - (year * 12 + month)
                        )
                        <= 1
                    ):
                        when = candidate
                expect(
                    when is not None,
                    f"day {day} does not fall in week {week} on {_WEEKDAYS[column]}",
                )
                printed.add(when)
                if label := _bin(_cell_fill(layout, word)):
                    yield when, label
    expect(bool(months), "no month grid found")
    # A day may be printed in the neighbouring month's grid (31 August in the
    # September grid), but every day of every month must be printed somewhere.
    for year, month in sorted(months):
        missing = [
            day
            for day in range(1, calendar.monthrange(year, month)[1] + 1)
            if datetime.date(year, month, day) not in printed
        ]
        expect(not missing, f"days {missing} missing from {month}/{year}")


def _collection_rows(
    layouts: list[parsers.PdfWordLayout], source: BaseSource
) -> Iterable[tuple[datetime.date, str]]:
    name = response_shape.source_name(source)
    rows = {row for layout in layouts for row in _calendar_rows(layout, name)}
    yield from sorted(rows)


@final
class Source(BaseSource):
    TITLE = "Communauté de Communes du Kochersberg et de l'Ackerland"
    DESCRIPTION = (
        "Source for the collection calendars of the Communauté de Communes du "
        "Kochersberg et de l'Ackerland (Bas-Rhin), France."
    )
    URL = "https://www.kochersberg.fr"
    COUNTRY = "fr"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@smuteau"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]

    TEST_CASES: ClassVar[dict] = {
        "Truchtersheim": {"municipality": "Truchtersheim"},
        "Willgottheim": {"municipality": "willgottheim"},
    }

    PARAMS = (municipality("municipality"),)

    REGIONS = tuple(region(name, municipality=name) for name in _COMMUNES)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your commune as it is listed on "
            "https://www.kochersberg.fr/Vivre/Dechets-menagers/Jours-collecte.html "
            "(for example 'Truchtersheim' or 'Fessenheim-le-Bas'; delegated "
            "communes such as 'Behlenheim' have their own calendar). Case, "
            "accents and hyphens are ignored."
        ),
        "fr": (
            "Saisissez votre commune telle qu'elle figure sur "
            "https://www.kochersberg.fr/Vivre/Dechets-menagers/Jours-collecte.html "
            "(par exemple « Truchtersheim » ou « Fessenheim-le-Bas » ; les "  # codespell:ignore exemple
            "communes déléguées comme « Behlenheim » ont leur propre "
            "calendrier). La casse, les accents et les traits d'union sont "
            "ignorés."
        ),
    }

    retrieve = FanOutRetriever(
        prepare=Lookup(_INDEX_URL, pick=_calendar_links, raise_for_status=True),
        targets=lambda source, urls: urls,
        fetch=Request(lambda url, urls, **_: url, raise_for_status=True),
    )
    parse = parsers.EachResponse(
        parsers.PdfWordLayoutParser(min_words=300, min_vectors=50)
    )
    preprocess = staticmethod(_collection_rows)
    transform = ICSTransformer(
        type_value_map={_GENERAL: wt.GENERAL_WASTE, _RECYCLING: wt.RECYCLABLES}
    )
