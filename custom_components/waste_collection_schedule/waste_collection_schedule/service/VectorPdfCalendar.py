"""Read dated month grids printed as pure vector artwork (no text layer).

Some providers generate their yearly calendar PDF with the text converted to
outlined paths (``pypdf``/pdfminer text extraction returns nothing). The layout
is still a grid of month blocks drawn with line segments, and the collection
days are still marked with coloured day cells, so the calendar can be read
without OCR:

* the month blocks are located from the drawn grid lines: the repeated
  full-width horizontal lines give the column x-ranges of the month blocks,
  and each column's horizontal lines cluster into one band per row of blocks,
* each block's vertical segments give its day columns and its horizontal
  segments give its week rows (tall months such as a six-week May have an
  extra row),
* each cell whose fill is in ``colors`` gives a ``(date, label)`` record.

The 12 blocks are numbered January..December in reading order (top-left to
bottom-right), each block's day cells laid out on 7 weekday columns
(Monday first).

The year is not printable text in such a document; the caller supplies it (an
int, a callable reading the source, or a regex matched against the response
URL, whose first group is the year).

The label each cell maps to is a plain string; the source's transformer (or
``classify``) maps those labels to canonical ``WasteType`` values, so the icon
and multilingual names come from the shared vocabulary rather than being
declared here.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Callable, Mapping, Sequence
from io import BytesIO
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from waste_collection_schedule.parsers import Parser

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LINE_TOLERANCE = 1.5
_EDGE_TOLERANCE = 2.0


def _rgb(value: Any) -> tuple[float, float, float] | None:
    if isinstance(value, (int, float)):
        return float(value), float(value), float(value)
    if not isinstance(value, (tuple, list)) or not all(
        isinstance(n, (int, float)) for n in value
    ):
        return None
    if len(value) == 1:
        return float(value[0]), float(value[0]), float(value[0])
    if len(value) == 3:
        return float(value[0]), float(value[1]), float(value[2])
    if len(value) == 4:
        c, m, y, k = value
        return (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
    return None


def _walk(item):
    yield item
    if hasattr(item, "__iter__"):
        for child in item:
            yield from _walk(child)


def _cluster(values: Sequence[float], tolerance: float) -> list[float]:
    """Merge nearby coordinates and return their means, in ascending order."""
    clusters: list[list[float]] = []
    for value in sorted(values):
        if clusters and value - clusters[-1][-1] <= tolerance:
            clusters[-1].append(value)
        else:
            clusters.append([value])
    return [sum(cluster) / len(cluster) for cluster in clusters]


def _bands(values: Sequence[float], *, drop: int) -> list[list[float]]:
    """Cluster y positions into bands, split at gaps unlike the row pitch.

    Normal month rows are evenly spaced. A gap much larger than the median
    separates stacked month blocks; a gap much smaller separates two month
    blocks printed directly against each other (e.g. a page with six columns
    and two rows, where each block's border lines are a couple of points apart).
    ``drop`` discards bands too small to be a month block (decorative rules).
    ``values`` must be unique and sorted, top of the page first.
    """
    diffs = [a - b for a, b in pairwise(values)]
    if not diffs:
        return []
    median_gap = sorted(diffs)[len(diffs) // 2]
    bands: list[list[float]] = []
    band: list[float] = []
    for index, value in enumerate(values):
        if index:
            gap = values[index - 1] - value
            if gap > median_gap * 1.4 or gap < median_gap * 0.8:
                if len(band) >= drop:
                    bands.append(band)
                band = []
        band.append(value)
    if len(band) >= drop:
        bands.append(band)
    return bands


class VectorPdfCalendarParser(Parser[list[dict[str, Any]]]):
    """Read collection dates from a vector-only month-grid calendar.

    Args:
        colors: colour -> label palette for the marked day cells, each entry a
            list of sample colours (matching ``MarkedPdfCalendarParser``).
        year: the calendar year. An int, a ``callable(source) -> int``, or a
            regex whose first group is matched against the response URL (for
            providers whose file names carry the year).
        columns: weekday columns per month block (default 7, Monday first).
        rows: allowed number of day rows per month block, inclusive
            (default ``(4, 7)``).
        pages: restrict the document to these pages (1-based).
        tolerance: colour-match tolerance, as in ``MarkedPdfCalendarParser``.
        min_grid_width: minimum length of a grid line to count as a line
            segment rather than artwork.
        max_grid_width: maximum length of a grid line, to exclude page rules.
        allow_empty: return ``[]`` instead of raising when the page has no
            month grid (e.g. a text-only instructions page).
    """

    def __init__(
        self,
        *,
        colors: Mapping[str, Sequence[tuple[float, ...]]],
        year: int | str | Callable[[BaseSource], int],
        columns: int = 7,
        rows: tuple[int, int] = (4, 7),
        pages: Sequence[int] | None = None,
        tolerance: float = 0.12,
        min_grid_width: float = 10.0,
        max_grid_width: float = 400.0,
        allow_empty: bool = False,
    ):
        self.colors = dict(colors)
        self.year = year
        self.columns = columns
        self.rows = rows
        self.pages = frozenset(pages) if pages is not None else None
        self.tolerance = tolerance
        self.min_grid_width = min_grid_width
        self.max_grid_width = max_grid_width
        self.allow_empty = allow_empty

    def _keys(self, color: Any) -> set[str]:
        rgb = _rgb(color)
        if rgb is None:
            return set()
        return {
            key
            for key, samples in self.colors.items()
            if any(
                (sample_rgb := _rgb(sample)) is not None
                and sum((a - b) ** 2 for a, b in zip(rgb, sample_rgb, strict=True))
                ** 0.5
                <= self.tolerance
                for sample in samples
            )
        }

    def _resolve_year(self, response: Any, source: BaseSource | None) -> int:
        if isinstance(self.year, int):
            return self.year
        if callable(self.year):
            if source is None:
                raise ValueError("year callable requires the source")
            return self.year(source)
        match = re.search(self.year, str(getattr(response, "url", "")) or "")
        if match is None:
            raise ValueError(
                f"calendar year not found in response URL with {self.year!r}"
            )
        return int(match.group(1))

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        from pdfminer.layout import LTCurve

        from waste_collection_schedule.service.PdfPages import extract_pages

        year = self._resolve_year(response, source)

        horizontals: list[tuple[float, float, float]] = []  # (y, x0, x1)
        verticals: list[tuple[float, float, float]] = []  # (x, y0, y1)
        shapes: list[Any] = []
        for page in extract_pages(BytesIO(response.content), page_numbers=self.pages):
            for obj in _walk(page):
                if not isinstance(obj, LTCurve) or not (obj.fill or obj.stroke):
                    continue
                shapes.append(obj)
                width = obj.x1 - obj.x0
                height = obj.y1 - obj.y0
                if (
                    self.min_grid_width <= width <= self.max_grid_width
                    and height <= _LINE_TOLERANCE
                ):
                    horizontals.append((obj.y0, obj.x0, obj.x1))
                elif (
                    self.min_grid_width <= height <= self.max_grid_width
                    and width <= _LINE_TOLERANCE
                ):
                    verticals.append((obj.x0, obj.y0, obj.y1))
        if not horizontals or not verticals:
            if self.allow_empty:
                return []
            raise ValueError("No month grid lines found in the document")

        # The calendar's day-column grid is the densest evenly spaced run of
        # vertical lines on the page: every month block repeats the same
        # ``columns + 1`` x positions once per block row. Decorative rules and
        # legend tables are sparse and far away.
        vertical_xs = _cluster([x for x, _, _ in verticals], tolerance=1.0)
        if len(vertical_xs) < self.columns + 1:
            if self.allow_empty:
                return []
            raise ValueError("No month grid columns found in the document")
        gaps = [b - a for a, b in pairwise(vertical_xs)]
        median_gap = sorted(gaps)[len(gaps) // 2]
        runs: list[list[float]] = []
        run: list[float] = [vertical_xs[0]]
        for x in vertical_xs[1:]:
            if x - run[-1] <= median_gap * 1.8:
                run.append(x)
            else:
                runs.append(run)
                run = [x]
        runs.append(run)
        calendar_xs = max(runs, key=len)
        chunk = self.columns + 1
        if len(calendar_xs) % chunk:
            if self.allow_empty:
                return []
            raise ValueError(
                f"expected a multiple of {chunk} day columns, found {len(calendar_xs)}"
            )
        grid_columns = [
            calendar_xs[index : index + chunk]
            for index in range(0, len(calendar_xs), chunk)
        ]

        # Per column of blocks, the horizontal lines cluster into one band per
        # row of blocks; each band is one month block. Tall months (six week
        # rows) keep their own extra row line.
        per_column: list[list[tuple[float, float, list[float]]]] = []
        # (x0, x1, ys) per band, in each column
        for xs in grid_columns:
            x0, x1 = xs[0], xs[-1]
            column_ys = [
                y
                for y, hx0, hx1 in horizontals
                if x0 - _EDGE_TOLERANCE <= hx0 and hx1 <= x1 + _EDGE_TOLERANCE
            ]
            merged_ys = _cluster(column_ys, tolerance=1.8)
            merged_ys.sort(reverse=True)
            column_bands = _bands(merged_ys, drop=self.rows[0] + 1)
            per_column.append([(x0, x1, band) for band in column_bands])

        if not per_column or len({len(c) for c in per_column}) != 1:
            if self.allow_empty:
                return []
            raise ValueError("Inconsistent month grid layout in the document")
        band_count = len(per_column[0])
        total_blocks = band_count * len(per_column)
        if total_blocks != 12:
            if self.allow_empty:
                return []
            raise ValueError(
                f"expected 12 month blocks in the document, found {total_blocks}"
            )

        def header_rows(x0: float, x1: float, ys: list[float]) -> int:
            """How many leading grid rows sit above the day cells.

            A plain calendar has one weekday-header row. Some generators print
            the month name in a merged title row above it; that row's interior
            cell borders are absent (only the outer border spans it), which is
            visible in the vertical line extents.
            """
            inner_tops = [
                y1
                for x, y0, y1 in verticals
                if x0 + 1 < x < x1 - 1
                and ys[-1] - 1 <= y0
                and y1 <= ys[0] + 1
                and y1 > ys[-1]
            ]
            if not inner_tops:
                return 1
            inner_top = max(inner_tops)
            above = sum(1 for y in ys if y > inner_top + 1.0)
            return max(1, above + 1)

        blocks: list[tuple[int, float, float, list[float], list[float], int]] = []
        # (month, x0, x1, xs, ys, header_rows)
        for band_index in range(band_count):
            for column_index, column_blocks in enumerate(per_column):
                x0, x1, ys = column_blocks[band_index]
                xs = grid_columns[column_index]
                month = band_index * len(per_column) + column_index + 1
                blocks.append(
                    (
                        month,
                        x0,
                        x1,
                        xs,
                        ys,
                        header_rows(x0, x1, ys),
                    )
                )

        widths = sorted(
            round(b - a, 1) for _, _, _, xs, _, _ in blocks for a, b in pairwise(xs)
        )
        cell_width = widths[len(widths) // 2]
        heights = sorted(
            round(a - b, 1) for _, _, _, _, ys, _ in blocks for a, b in pairwise(ys)
        )
        cell_height = heights[len(heights) // 2]

        # Coloured day-cell fills: match the palette and the cell size.
        fills: list[tuple[float, float, set[str]]] = []
        for shape in shapes:
            if not shape.fill:
                continue
            if not (
                cell_width * 0.5 <= shape.width <= cell_width * 1.6
                and cell_height * 0.5 <= shape.height <= cell_height * 1.6
            ):
                continue
            keys = self._keys(shape.non_stroking_color)
            if keys:
                fills.append(
                    (
                        (shape.x0 + shape.x1) / 2,
                        (shape.y0 + shape.y1) / 2,
                        keys,
                    )
                )

        results: dict[tuple[datetime.date, str], dict[str, Any]] = {}
        for month, x0, x1, xs, ys, header_count in blocks:
            first_weekday = datetime.date(year, month, 1).weekday()
            for sx, sy, keys in fills:
                if not (x0 - _EDGE_TOLERANCE <= sx <= x1 + _EDGE_TOLERANCE):
                    continue
                if not (ys[-1] - _EDGE_TOLERANCE <= sy <= ys[0] + _EDGE_TOLERANCE):
                    continue
                column = next(
                    (
                        index
                        for index in range(self.columns)
                        if xs[index] <= sx <= xs[index + 1]
                    ),
                    None,
                )
                row = next(
                    (
                        row
                        for row in range(len(ys) - header_count - 1)
                        if ys[header_count + row + 1] <= sy <= ys[header_count + row]
                    ),
                    None,
                )
                if column is None or row is None:
                    continue
                day = row * self.columns + column - first_weekday + 1
                try:
                    date = datetime.date(year, month, day)
                except ValueError:
                    continue
                for key in sorted(keys):
                    results[(date, key)] = {
                        "date": date,
                        "type": key,
                        "calendar_text": "",
                    }
        if not results:
            if self.allow_empty:
                return []
            raise ValueError("No marked collection days found in the document")
        return [results[key] for key in sorted(results)]
