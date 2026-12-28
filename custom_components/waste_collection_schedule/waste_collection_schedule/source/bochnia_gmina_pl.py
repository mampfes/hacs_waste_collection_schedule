import datetime
import re
import urllib.parse
from collections.abc import Iterable, Iterator
from typing import ClassVar, final

from waste_collection_schedule import config_params, lookups, recurrence
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.parsers import (
    PdfTextParser,
    PdfWordLayout,
    PdfWordLayoutParser,
)
from waste_collection_schedule.regions import region
from waste_collection_schedule.retrievers import HttpGetRetriever
from waste_collection_schedule.transformers import ICSTransformer

MIXED_WASTE = "Odpady zmieszane i segregowane"
BULKY_WASTE = "Gabaryty i niebezpieczne"
TEXTILES = "Tekstylia"

# Heading that introduces the bulky / hazardous waste dates in the old PDFs.
_BULKY_HEADING = "Odpady wielkogabarytowe"

_UPLOADS_URL = "https://bochnia-gmina.pl/wp-content/uploads/"

_NORTH_PDF = "GMINA-BOCHNIA_harmonogram_2027-1.pdf"
_TRASA_I_PDF = "TRASA-I.pdf"
_TRASA_II_PDF = "TRASA-II.pdf"

# The 2027 schedule shares one PDF per collection sector/route.
_TOWNS_PDF_MAP = {
    "Baczków": _NORTH_PDF,
    "Bessów": _NORTH_PDF,
    "Bogucice": _NORTH_PDF,
    "Brzeźnica": _TRASA_I_PDF,
    "Buczyna": _TRASA_II_PDF,
    "Cerekiew": _NORTH_PDF,
    "Chełm": _TRASA_I_PDF,
    "Cikowice": _NORTH_PDF,
    "Damienice": _NORTH_PDF,
    "Dąbrowica": _TRASA_II_PDF,
    "Gawłów": _NORTH_PDF,
    "Gierczyce": _TRASA_I_PDF,
    "Gorzków": _TRASA_I_PDF,
    "Grabina": _TRASA_II_PDF,
    "Krzyżanowice": _NORTH_PDF,
    "Łapczyca": _TRASA_I_PDF,
    "Majkowice": _NORTH_PDF,
    "Moszczenica": _TRASA_I_PDF,
    "Nieprześnia": _TRASA_II_PDF,
    "Nieszkowice Małe": _TRASA_II_PDF,
    "Nieszkowice Wielkie": _TRASA_II_PDF,
    "Ostrów Szlachecki": _NORTH_PDF,
    "Pogwizdów": _TRASA_II_PDF,
    "Proszówki": _NORTH_PDF,
    "Siedlec": _TRASA_II_PDF,
    "Słomka": _NORTH_PDF,
    "Stanisławice": _NORTH_PDF,
    "Stradomka": _TRASA_II_PDF,
    "Wola Nieszkowska": _TRASA_II_PDF,
    "Zatoka": _NORTH_PDF,
    "Zawada": _TRASA_II_PDF,
}

_TOWN_NAMES = {lookups.normalize_loose(town) for town in _TOWNS_PDF_MAP}

_WORD_LAYOUT = PdfWordLayoutParser(min_words=50)
_TEXT_PARSER = PdfTextParser(min_chars=100)


def _pdf_url(town: str, **_) -> str:
    pdf_file = lookups.resolve(
        _TOWNS_PDF_MAP, town, argument="town", normalize=lookups.normalize_loose
    )
    return _UPLOADS_URL + urllib.parse.quote(pdf_file)


def _month_days(table: str) -> list[list[int]]:
    """Day numbers per month from the "zmieszane" row.

    A month's days wrap over several extracted lines; a trailing comma means the
    month continues with the next token, anything else closes it.
    """
    row = table.split("Worek:")[0].replace("\n", " ")
    months: list[list[int]] = []
    current: list[int] = []
    for token in row.split():
        days = [
            int(n) for n in re.findall(r"\b(\d{1,2})\b", token) if 1 <= int(n) <= 31
        ]
        if not days:
            continue
        current.extend(days)
        if token.endswith(","):
            continue
        months.append(current)
        current = []
        if len(months) == 12:
            break
    if current and len(months) < 12:
        months.append(current)
    return months


def _legacy_rows(text: str) -> Iterator[tuple[datetime.date, str]]:
    year_match = re.search(r"\b(20\d{2})\b", text)
    year = int(year_match.group(1)) if year_match else datetime.date.today().year

    # Bulky / hazardous dates ("LUTY (27.02.2026)") follow the bulky heading.
    heading = text.find(_BULKY_HEADING)
    bulky_text = text[heading:] if heading != -1 else text
    for day, month, bulky_year in re.findall(
        r"(\d{1,2})\.(\d{1,2})\.(\d{4})", bulky_text
    ):
        try:
            yield datetime.date(int(bulky_year), int(month), int(day)), BULKY_WASTE
        except ValueError:
            continue

    # Monthly collection table: one run of day numbers per month.
    table = re.search(
        r"zmieszane\s+(?:20\d{2})?\s*(.*?)\s*" + re.escape(_BULKY_HEADING),
        text,
        re.DOTALL | re.IGNORECASE,
    )
    for month, days in enumerate(_month_days(table.group(1) if table else text), 1):
        for day in days:
            try:
                yield datetime.date(year, month, day), MIXED_WASTE
            except ValueError:
                continue


def _text_from_layout(layout: PdfWordLayout) -> str:
    return "\n".join(
        line.text
        for line in sorted(layout.lines, key=lambda line: (line.page, -line.y, line.x))
    )


def _parse(response, source: BaseSource | None = None):
    layout = _WORD_LAYOUT(response, source)[0]
    text = _text_from_layout(layout)
    legacy_text = (
        _TEXT_PARSER(response, source) if "wywozu" in text.casefold() else None
    )
    return legacy_text, layout


def _document_year(layout: PdfWordLayout) -> int:
    match = re.search(r"\b(20\d{2})\b", _text_from_layout(layout))
    return int(match.group(1)) if match else datetime.date.today().year


def _month_centres(found: dict[int, float]) -> list[float] | None:
    if len(found) < 8 or 1 not in found or 12 not in found:
        return None
    known = sorted(found)
    centres: list[float] = []
    for month in range(1, 13):
        if month in found:
            centres.append(found[month])
            continue
        before = max(m for m in known if m < month)
        after = min(m for m in known if m > month)
        share = (month - before) / (after - before)
        centres.append(found[before] + share * (found[after] - found[before]))
    return centres


def _day_numbers(text: str) -> list[int]:
    return [int(day) for day in re.findall(r"\b\d{1,2}\b", text) if 1 <= int(day) <= 31]


def _nearest_month(x: float, centres: list[float]) -> int:
    return min(range(len(centres)), key=lambda index: abs(centres[index] - x)) + 1


def _north_headers(
    layout: PdfWordLayout,
) -> list[tuple[int, float, list[float]]]:
    month_words: list[tuple[int, int, float, float]] = []
    for word in layout.words:
        month = recurrence.month(word.text.strip(" ,.;:"))
        if month is not None:
            month_words.append((word.page, month, word.x, word.y))

    groups: list[list[tuple[int, int, float, float]]] = []
    for item in sorted(month_words, key=lambda item: (item[0], -item[3], item[2])):
        if (
            groups
            and groups[-1][0][0] == item[0]
            and abs(groups[-1][0][3] - item[3]) <= 3.0
        ):
            groups[-1].append(item)
        else:
            groups.append([item])

    headers: list[tuple[int, float, list[float]]] = []
    for group in groups:
        found: dict[int, list[float]] = {}
        for _, month, x, _ in group:
            found.setdefault(month, []).append(x)
        averages = {month: sum(xs) / len(xs) for month, xs in found.items()}
        centres = _month_centres(averages)
        if centres is None:
            continue
        y = sum(item[3] for item in group) / len(group)
        headers.append((group[0][0], y, centres))
    return headers


def _north_category(layout: PdfWordLayout, page: int, header_y: float) -> str | None:
    text = " ".join(
        line.text
        for line in layout.lines
        if line.page == page and header_y < line.y < header_y + 45
    ).casefold()
    if "tekstyl" in text:
        return TEXTILES
    if "wielkogabary" in text:
        return BULKY_WASTE
    if "niesegregowane" in text or "zmieszane" in text:
        return MIXED_WASTE
    return None


def _line_segments(text: str) -> list[str]:
    return [lookups.normalize_loose(part) for part in text.split(",") if part.strip()]


def _is_north_row_label(line) -> bool:
    if not line.text.strip() or line.x >= 260:
        return False
    flat = lookups.normalize_loose(line.text)
    return any(town in flat for town in _TOWN_NAMES)


def _north_rows(layout: PdfWordLayout, town: str) -> list[tuple[datetime.date, str]]:
    headers = _north_headers(layout)
    if not headers:
        return []
    year = _document_year(layout)
    target_town = lookups.normalize_loose(town)
    rows: list[tuple[datetime.date, str]] = []
    seen: set[tuple[datetime.date, str]] = set()

    for index, (page, header_y, centres) in enumerate(headers):
        next_header_y = (
            headers[index + 1][1] if index + 1 < len(headers) else float("-inf")
        )
        category = _north_category(layout, page, header_y)
        if category is None:
            continue

        row_lines = sorted(
            (
                line
                for line in layout.lines
                if line.page == page
                and next_header_y < line.y < header_y
                and _is_north_row_label(line)
            ),
            key=lambda line: -line.y,
        )
        target_line = next(
            (line for line in row_lines if target_town in _line_segments(line.text)),
            None,
        )
        if target_line is None:
            continue

        left = centres[0] - 25.0
        right = centres[-1] + 25.0
        for word in layout.words:
            if word.page != page or not (left <= word.x <= right):
                continue
            if not (next_header_y < word.y < header_y - 2):
                continue
            days = _day_numbers(word.text)
            if not days:
                continue
            nearest = min(row_lines, key=lambda line: abs(line.y - word.y))
            if nearest is not target_line or abs(nearest.y - word.y) > 18:
                continue
            month = _nearest_month(word.x, centres)
            for day in days:
                try:
                    date = datetime.date(year, month, day)
                except ValueError:
                    continue
                key = (date, category)
                if key not in seen:
                    seen.add(key)
                    rows.append(key)

    return rows


def _vertical_month_centres(words: list, mixed_y: float) -> list[float] | None:
    band = [
        word
        for word in words
        if word.x > 150
        and mixed_y + 5 < word.y < mixed_y + 85
        and word.text.isalpha()
        and len(word.text) <= 3
    ]
    clusters: list[list] = []
    for word in sorted(band, key=lambda word: word.x):
        if clusters and abs(word.x - clusters[-1][-1].x) < 12:
            clusters[-1].append(word)
        else:
            clusters.append([word])

    found: dict[int, float] = {}
    for cluster in clusters:
        text = "".join(word.text for word in sorted(cluster, key=lambda word: word.y))
        month = recurrence.month(text)
        if month is not None:
            found[month] = sum(word.x for word in cluster) / len(cluster)
    return _month_centres(found)


def _route_rows(layout: PdfWordLayout) -> list[tuple[datetime.date, str]]:
    page = next(
        (
            line.page
            for line in layout.lines
            if "harmonogram odbioru" in line.text.casefold()
        ),
        None,
    )
    if page is None:
        return []
    words = [word for word in layout.words if word.page == page]

    mixed_word = next(
        (
            word
            for word in words
            if word.x < 180 and lookups.normalize_loose(word.text) == "zmieszane"
        ),
        None,
    )
    if mixed_word is None:
        return []
    centres = _vertical_month_centres(words, mixed_word.y)
    if centres is None:
        return []
    left = centres[0] - (centres[1] - centres[0]) / 2
    right = centres[-1] + (centres[-1] - centres[-2]) / 2
    year = _document_year(layout)

    data_words = [
        word
        for word in words
        if word.y < mixed_word.y + 10
        and left <= word.x <= right
        and _day_numbers(word.text)
    ]

    rows: list[tuple[datetime.date, str]] = []
    seen: set[tuple[datetime.date, str]] = set()

    def add_row(anchor_y: float, categories: list[str]) -> None:
        for word in data_words:
            if abs(word.y - anchor_y) > 15:
                continue
            month = _nearest_month(word.x, centres)
            for day in _day_numbers(word.text):
                try:
                    date = datetime.date(year, month, day)
                except ValueError:
                    continue
                for category in categories:
                    key = (date, category)
                    if key not in seen:
                        seen.add(key)
                        rows.append(key)

    add_row(mixed_word.y, [MIXED_WASTE])

    bulky_word = next(
        (
            word
            for word in words
            if word.x < 180 and "wielkogabarytowe" in lookups.normalize_loose(word.text)
        ),
        None,
    )
    if bulky_word is not None:
        categories = [BULKY_WASTE]
        has_textiles = any(
            word.x < 180
            and bulky_word.y - 25 <= word.y <= bulky_word.y + 5
            and "tekstyl" in lookups.normalize_loose(word.text)
            for word in words
        )
        if has_textiles:
            categories.append(TEXTILES)
        add_row(bulky_word.y, categories)

    return rows


def _rows(
    parsed: tuple[str | None, PdfWordLayout],
    source: BaseSource | None = None,
) -> Iterable[tuple[datetime.date, str]]:
    legacy_text, layout = parsed
    if legacy_text is not None:
        yield from _legacy_rows(legacy_text)
        return

    if _north_headers(layout):
        town = source.params.get("town", "") if source is not None else ""
        yield from sorted(_north_rows(layout, town))
        return

    yield from sorted(_route_rows(layout))


@final
class Source(BaseSource):
    TITLE = "Gmina Bochnia"
    DESCRIPTION = "Source for Gmina Bochnia waste collection schedule (Poland)"
    URL = "https://bochnia-gmina.pl"
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Sairento-92"]
    RAISE_ON_EMPTY = True

    REGIONS = tuple(region(town, town=town) for town in _TOWNS_PDF_MAP)

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.BULKY_WASTE,
        wt.TEXTILES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Cikowice": {"town": "Cikowice"},
        "Baczkow": {"town": "Baczków"},
        "Proszowki": {"town": "Proszówki"},
        "Lapczyca": {"town": "Łapczyca"},
        "Buczyna": {"town": "Buczyna"},
    }

    PARAMS = (config_params.city(field="town"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the name of the town in Gmina Bochnia "
            "(e.g. Cikowice, Baczków, Damienice, Proszówki, Łapczyca, etc.)."
        ),
    }

    retrieve = HttpGetRetriever(url=_pdf_url)
    parse = staticmethod(_parse)
    preprocess = staticmethod(_rows)
    transform = ICSTransformer(
        type_value_map={
            MIXED_WASTE: wt.GENERAL_WASTE,
            BULKY_WASTE: wt.BULKY_WASTE,
            TEXTILES: wt.TEXTILES,
        }
    )
